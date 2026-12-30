"""HTTP API for the dashboard.

Usage (from the project folder):
    python -m uvicorn backend.app:app --port 8000
"""

from __future__ import annotations

import logging
import threading
import time
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import BackgroundTasks, Cookie, Depends, FastAPI, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from backend import account, admin, ai_agent, answers, auth, decisions, events, what_if
from backend.analysis import analyse_file, load_rows
from backend.db import DatabaseUnavailable
from backend.file_check import describe_file
from backend.pdf_report import build_pdf
from backend.report import build_report
from backend.storage import DatabaseStore
from business_agent import calculate_kpis

logger = logging.getLogger(__name__)
app = FastAPI(title="Selnum API")
app.include_router(auth.router)
app.include_router(account.router)
app.include_router(admin.router)

MAX_UPLOAD_BYTES = 10 * 1024 * 1024
Currency = Literal["PKR", "USD", "EUR", "GBP"]
_decision_lock = threading.Lock()
AI_QUESTIONS_PER_HOUR = 30
_ai_lock = threading.Lock()
_ai_asked: dict[str, list[float]] = {}


@app.exception_handler(DatabaseUnavailable)
def database_unavailable(request: Request, exc: DatabaseUnavailable) -> JSONResponse:
    logger.error("%s", exc)
    return JSONResponse({"detail": "Sign-in is not available right now."}, status_code=503)


SessionToken = Annotated[str | None, Cookie(alias=auth.COOKIE)]


@app.exception_handler(Exception)
def unexpected_error(request: Request, exc: Exception) -> JSONResponse:
    """Notes where something broke, without the data involved."""
    logger.error("Unexpected %s at %s", type(exc).__name__, request.url.path)
    events.record(None, None, "error", f"{request.method} {request.url.path}: {type(exc).__name__}")
    return JSONResponse({"detail": "Something went wrong. Please try again."}, status_code=500)


def get_store(user_id: auth.UserDep) -> DatabaseStore:
    """The signed-in user's files. Without a session the request stops here with 401."""
    return DatabaseStore(user_id)


StoreDep = Annotated[DatabaseStore, Depends(get_store)]


def current_record(store: StoreDep) -> dict[str, Any]:
    record = store.current()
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
    store: StoreDep,
    file: Annotated[UploadFile, File()],
    background: BackgroundTasks,
    currency: Annotated[Currency, Form()] = "PKR",
    token: SessionToken = None,
) -> dict[str, Any]:
    name = Path((file.filename or "").replace("\\", "/")).name
    if not name.lower().endswith(".csv"):
        raise HTTPException(400, "That is not a CSV file. Save it as CSV and choose it again.")
    content = file.file.read(MAX_UPLOAD_BYTES + 1)
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, f"The file is larger than {MAX_UPLOAD_BYTES // 1024 // 1024} MB.")

    with store.folder() as folder:
        # A fixed name on disk: the owner's file name may hold characters a path cannot.
        (folder / "sales.csv").write_bytes(content)
        try:
            record = _analyse(folder, name, datetime.now(timezone.utc).isoformat(), currency)
        except Exception as exc:
            logger.exception("The uploaded file could not be analysed")
            raise HTTPException(422, "This file could not be read. Export it again as CSV and retry.") from exc
        store.save(folder, record)
    background.add_task(events.record, store.key, token, "upload")

    if record["report"]:
        store.choose(record["id"])
    current = store.current()
    return _public(record, current["id"] if current else None)


@app.get("/api/files")
def list_files(store: StoreDep) -> list[dict[str, Any]]:
    current = store.current()
    return [_public(r, current["id"] if current else None) for r in store.records()]


@app.post("/api/files/{file_id}/use")
def use_file(file_id: str, store: StoreDep) -> dict[str, Any]:
    record = store.record(file_id)
    if record is None or not record["report"]:
        raise HTTPException(404, "There are no results for this file.")
    store.choose(file_id)
    return _public(record, file_id)


@app.post("/api/files/{file_id}/skip-rows")
def skip_faulty_rows(file_id: str, store: StoreDep) -> dict[str, Any]:
    """Calculate the results without the rows that cannot be read. The uploaded file is not changed."""
    record = store.record(file_id)
    if record is None or not record["check"]["skippable"]:
        raise HTTPException(404, "There are no rows to leave out of this file.")
    with store.folder(file_id) as folder:
        updated = _analyse(
            folder, record["name"], record["uploadedAt"], record["currency"], exclude_faulty_rows=True
        )
        store.save(folder, updated)
    if updated["report"]:
        store.choose(file_id)
    return _public(updated, file_id if updated["report"] else None)


@app.get("/api/report")
def get_report(record: CurrentDep) -> dict[str, Any]:
    return record["report"] | {
        "file": {"id": record["id"], "name": record["name"], "check": record["check"]},
        "questions": answers.suggestions(record["report"]),
    }


class Store(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    currency: Currency


@app.get("/api/store")
def get_settings(store: StoreDep) -> dict[str, str]:
    return store.settings()


@app.put("/api/store")
def save_settings(body: Store, store: StoreDep) -> dict[str, str]:
    name = body.name.strip()
    if not name:
        raise HTTPException(422, "Enter a store name.")
    store.save_settings(name, body.currency)
    return store.settings()


class CurrencyChoice(BaseModel):
    currency: Currency


@app.put("/api/currency")
def change_currency(choice: CurrencyChoice, store: StoreDep, record: CurrentDep) -> dict[str, str]:
    """Write the current file's results again with another currency label. Amounts are not converted."""
    with store.folder(record["id"]) as folder:
        updated = _analyse(
            folder, record["name"], record["uploadedAt"], choice.currency,
            exclude_faulty_rows=record["excludeFaultyRows"],
        )
        store.save(folder, updated)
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
def list_decisions(store: StoreDep, record: CurrentDep) -> list[dict[str, Any]]:
    rows, metadata = load_rows(record)
    with store.decisions() as ledger:
        return decisions.show_all(
            calculate_kpis(rows, metadata), rows, metadata, ledger, record["report"]["currency"]
        )


@app.post("/api/decisions", status_code=201)
def save_decision(new: NewDecision, store: StoreDep, record: CurrentDep) -> list[dict[str, Any]]:
    if not new.title.strip():
        raise HTTPException(422, "Write what you will change.")
    rows, metadata = load_rows(record)
    try:
        with _decision_lock, store.decisions() as ledger:
            decisions.save(
                rows, metadata, record["report"]["focusMonths"], ledger,
                title=new.title, goal=new.goal, change_pct=new.change_pct,
            )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return list_decisions(store, record)


@app.get("/api/report/pdf")
def download_report(store: StoreDep, record: CurrentDep) -> Response:
    return Response(
        build_pdf(record, list_decisions(store, record), date.today()),
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="Selnum report.pdf"'},
    )


class Exchange(BaseModel):
    question: str = Field(max_length=300)
    answer: str = Field(max_length=2000)


class Question(BaseModel):
    question: str = Field(min_length=1, max_length=300)
    history: list[Exchange] = Field(default=[], max_length=4)


def _may_use_ai(user_id: str) -> bool:
    """At most AI_QUESTIONS_PER_HOUR for one user, so one user cannot use up the quota."""
    now = time.monotonic()
    with _ai_lock:
        asked = [at for at in _ai_asked.get(user_id, []) if now - at < 3600]
        allowed = len(asked) < AI_QUESTIONS_PER_HOUR
        _ai_asked[user_id] = [*asked, now] if allowed else asked
    return allowed


@app.get("/api/ask")
def ask_info() -> dict[str, bool]:
    return {"ai": ai_agent.is_on()}


@app.post("/api/ask")
def ask(
    body: Question, store: StoreDep, record: CurrentDep, background: BackgroundTasks, token: SessionToken = None
) -> dict[str, str]:
    used: dict[str, int] = {}

    def reply(text: str, source: str, how: str) -> dict[str, str]:
        background.add_task(
            events.record, store.key, token, "ask", how, used.get("input", 0), used.get("output", 0)
        )
        return {"answer": text, "source": source}

    # Simple questions have a reliable built-in answer, so they use no tokens.
    direct = answers.sure(body.question, record["report"])
    if direct:
        return reply(direct, "direct", "built-in")
    how = "built-in, AI off"
    if ai_agent.is_on():
        if _may_use_ai(store.key):
            history = [turn.model_dump() for turn in body.history]
            text = ai_agent.answer(body.question, history, record, usage=used)
            if text:
                return reply(text, "ai", "AI")
            how = "built-in, AI failed"
        else:
            how = "built-in, hourly limit"
    return reply(answers.answer(body.question, record["report"]), "built-in", how)
