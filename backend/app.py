"""HTTP API for the dashboard.

Usage (from the project folder):
    python -m uvicorn backend.app:app --port 8000
"""

from __future__ import annotations

import logging
import shutil
import threading
import time
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Response, UploadFile
from pydantic import BaseModel, Field

from backend import ai_agent, answers, decisions, what_if
from backend.analysis import analyse_file, load_rows
from backend.file_check import describe_file
from backend.pdf_report import build_pdf
from backend.report import build_report
from backend.storage import InvalidWorkspace, Workspace
from business_agent import calculate_kpis

logger = logging.getLogger(__name__)
app = FastAPI(title="Selnum API")

MAX_UPLOAD_BYTES = 10 * 1024 * 1024
Currency = Literal["PKR", "USD", "EUR", "GBP"]
_decision_lock = threading.Lock()
AI_QUESTIONS_PER_HOUR = 30
_ai_lock = threading.Lock()
_ai_asked: dict[str, list[float]] = {}


def get_workspace(x_workspace_id: Annotated[str, Header()]) -> Workspace:
    try:
        return Workspace(x_workspace_id)
    except InvalidWorkspace as exc:
        raise HTTPException(400, str(exc)) from exc


WorkspaceDep = Annotated[Workspace, Depends(get_workspace)]


def current_record(workspace: WorkspaceDep) -> dict[str, Any]:
    record = workspace.current()
    if record is None:
        raise HTTPException(404, "Add a sales file first.")
    return record


CurrentDep = Annotated[dict[str, Any], Depends(current_record)]


def _public(record: dict[str, Any], current_id: str | None) -> dict[str, Any]:
    return {key: record[key] for key in ("id", "name", "uploadedAt", "check")} | {
        "current": record["id"] == current_id
    }


def _analyse(
    folder: Path, name: str, uploaded_at: str, currency: str, *, exclude_faulty_rows: bool = False
) -> dict[str, Any]:
    analysis = analyse_file(
        folder / "sales.csv", folder, currency=currency, exclude_faulty_rows=exclude_faulty_rows
    )
    return {
        "id": folder.name,
        "name": name,
        "uploadedAt": uploaded_at,
        "currency": currency,
        "excludeFaultyRows": exclude_faulty_rows,
        "check": describe_file(analysis),
        "checkPath": analysis.check["artifacts"]["json_report"],
        "report": build_report(analysis) if analysis.kpis else None,
    }


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/api/files")
def upload_file(
    workspace: WorkspaceDep,
    file: Annotated[UploadFile, File()],
    currency: Annotated[Currency, Form()] = "PKR",
) -> dict[str, Any]:
    name = Path((file.filename or "").replace("\\", "/")).name
    if not name.lower().endswith(".csv"):
        raise HTTPException(400, "That is not a CSV file. Save it as CSV and choose it again.")
    content = file.file.read(MAX_UPLOAD_BYTES + 1)
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, f"The file is larger than {MAX_UPLOAD_BYTES // 1024 // 1024} MB.")

    folder = workspace.new_file_dir()
    # A fixed name on disk: the owner's file name may hold characters a path cannot.
    (folder / "sales.csv").write_bytes(content)
    try:
        record = _analyse(folder, name, datetime.now(timezone.utc).isoformat(), currency)
    except Exception as exc:
        logger.exception("The uploaded file could not be analysed")
        shutil.rmtree(folder, ignore_errors=True)
        raise HTTPException(422, "This file could not be read. Export it again as CSV and retry.") from exc

    workspace.save_record(folder, record)
    if record["report"]:
        workspace.choose(record["id"])
    current = workspace.current()
    return _public(record, current["id"] if current else None)


@app.get("/api/files")
def list_files(workspace: WorkspaceDep) -> list[dict[str, Any]]:
    current = workspace.current()
    return [_public(r, current["id"] if current else None) for r in workspace.records()]


@app.post("/api/files/{file_id}/use")
def use_file(file_id: str, workspace: WorkspaceDep) -> dict[str, Any]:
    record = workspace.record(file_id)
    if record is None or not record["report"]:
        raise HTTPException(404, "There are no results for this file.")
    workspace.choose(file_id)
    return _public(record, file_id)


@app.post("/api/files/{file_id}/skip-rows")
def skip_faulty_rows(file_id: str, workspace: WorkspaceDep) -> dict[str, Any]:
    """Calculate the results without the rows that cannot be read. The uploaded file is not changed."""
    record = workspace.record(file_id)
    if record is None or not record["check"]["skippable"]:
        raise HTTPException(404, "There are no rows to leave out of this file.")
    folder = workspace.file_dir(file_id)
    updated = _analyse(
        folder, record["name"], record["uploadedAt"], record["currency"], exclude_faulty_rows=True
    )
    workspace.save_record(folder, updated)
    if updated["report"]:
        workspace.choose(file_id)
    return _public(updated, file_id if updated["report"] else None)


@app.get("/api/report")
def get_report(record: CurrentDep) -> dict[str, Any]:
    return record["report"] | {
        "file": {"id": record["id"], "name": record["name"], "check": record["check"]},
        "questions": answers.suggestions(record["report"]),
    }


class CurrencyChoice(BaseModel):
    currency: Currency


@app.put("/api/currency")
def change_currency(choice: CurrencyChoice, workspace: WorkspaceDep, record: CurrentDep) -> dict[str, str]:
    """Write the current file's results again with another currency label. Amounts are not converted."""
    folder = workspace.file_dir(record["id"])
    updated = _analyse(
        folder, record["name"], record["uploadedAt"], choice.currency,
        exclude_faulty_rows=record["excludeFaultyRows"],
    )
    workspace.save_record(folder, updated)
    return {"currency": choice.currency}


class Change(BaseModel):
    product_id: str | None = Field(default=None, alias="productId")
    price: float = Field(default=0, ge=what_if.LIMITS["price"][0], le=what_if.LIMITS["price"][1])
    discount: float = Field(default=0, ge=what_if.LIMITS["discount"][0], le=what_if.LIMITS["discount"][1])
    quantity: float = Field(default=0, ge=what_if.LIMITS["quantity"][0], le=what_if.LIMITS["quantity"][1])
    cost: float = Field(default=0, ge=what_if.LIMITS["cost"][0], le=what_if.LIMITS["cost"][1])


@app.post("/api/what-if")
def try_change(change: Change, record: CurrentDep) -> dict[str, Any]:
    report = record["report"]
    if not report["hasCost"]:
        raise HTTPException(409, "Your file has no product cost, so profit cannot be calculated.")
    rows, metadata = load_rows(record)
    try:
        return what_if.try_change(
            rows, metadata, report["focusMonths"], change.model_dump(exclude={"product_id"}),
            currency=report["currency"], product_id=change.product_id,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


class NewDecision(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    goal: Literal["profit", "sales", "kept"]
    change_pct: float = Field(alias="changePct", ge=1, le=50)


@app.get("/api/decisions")
def list_decisions(workspace: WorkspaceDep, record: CurrentDep) -> list[dict[str, Any]]:
    rows, metadata = load_rows(record)
    return decisions.show_all(
        calculate_kpis(rows, metadata), rows, metadata, workspace.decisions_path, record["report"]["currency"]
    )


@app.post("/api/decisions", status_code=201)
def save_decision(new: NewDecision, workspace: WorkspaceDep, record: CurrentDep) -> list[dict[str, Any]]:
    if not new.title.strip():
        raise HTTPException(422, "Write what you will change.")
    rows, metadata = load_rows(record)
    try:
        with _decision_lock:
            decisions.save(
                rows, metadata, record["report"]["focusMonths"], workspace.decisions_path,
                title=new.title, goal=new.goal, change_pct=new.change_pct,
            )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return list_decisions(workspace, record)


@app.get("/api/report/pdf")
def download_report(workspace: WorkspaceDep, record: CurrentDep) -> Response:
    return Response(
        build_pdf(record, list_decisions(workspace, record), date.today()),
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="Selnum report.pdf"'},
    )


class Exchange(BaseModel):
    question: str = Field(max_length=300)
    answer: str = Field(max_length=2000)


class Question(BaseModel):
    question: str = Field(min_length=1, max_length=300)
    history: list[Exchange] = Field(default=[], max_length=4)


def _may_use_ai(workspace_id: str) -> bool:
    """At most AI_QUESTIONS_PER_HOUR for one browser, so one visitor cannot use up the quota."""
    now = time.monotonic()
    with _ai_lock:
        asked = [at for at in _ai_asked.get(workspace_id, []) if now - at < 3600]
        allowed = len(asked) < AI_QUESTIONS_PER_HOUR
        _ai_asked[workspace_id] = [*asked, now] if allowed else asked
    return allowed


@app.get("/api/ask")
def ask_info() -> dict[str, bool]:
    return {"ai": ai_agent.is_on()}


@app.post("/api/ask")
def ask(body: Question, workspace: WorkspaceDep, record: CurrentDep) -> dict[str, str]:
    if ai_agent.is_on() and _may_use_ai(workspace.path.name):
        history = [turn.model_dump() for turn in body.history]
        text = ai_agent.answer(body.question, history, record)
        if text:
            return {"answer": text, "source": "ai"}
    return {"answer": answers.answer(body.question, record["report"]), "source": "built-in"}
