"""A stand-in for the database store, so route tests run without PostgreSQL.

It keeps files in the tests' temporary folder and takes the user from a header. Never used by the app.
"""

from __future__ import annotations

import json
import shutil
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Annotated, Any

from fastapi import Header, HTTPException

from config import DEFAULT_REPORTS_DIR


class Workspace:
    def __init__(self, workspace_id: str) -> None:
        self.key = str(uuid.UUID(workspace_id))
        self.path: Path = DEFAULT_REPORTS_DIR / "workspaces" / self.key

    @property
    def decisions_path(self) -> Path:
        return self.path / "decisions.json"

    @contextmanager
    def decisions(self) -> Iterator[Path]:
        yield self.decisions_path

    @contextmanager
    def folder(self, file_id: str | None = None) -> Iterator[Path]:
        folder = self.path / "files" / (file_id or uuid.uuid4().hex)
        folder.mkdir(parents=True, exist_ok=True)
        try:
            yield folder
        except Exception:
            if not file_id:
                shutil.rmtree(folder, ignore_errors=True)
            raise

    def save(self, folder: Path, record: dict[str, Any]) -> None:
        (folder / "record.json").write_text(json.dumps(record), encoding="utf-8")

    def settings(self) -> dict[str, str]:
        saved = self.path / "store.json"
        if saved.exists():
            return json.loads(saved.read_text(encoding="utf-8"))
        return {"name": "My store", "currency": "PKR"}

    def save_settings(self, name: str, currency: str) -> None:
        self.path.mkdir(parents=True, exist_ok=True)
        (self.path / "store.json").write_text(json.dumps({"name": name, "currency": currency}), encoding="utf-8")

    def use_ai_question(self, limit: int) -> bool:
        used = self.path / "ai-asks.txt"
        count = int(used.read_text()) if used.exists() else 0
        if count >= limit:
            return False
        self.path.mkdir(parents=True, exist_ok=True)
        used.write_text(str(count + 1))
        return True

    def records(self) -> list[dict[str, Any]]:
        found = [json.loads(p.read_text(encoding="utf-8")) for p in self.path.glob("files/*/record.json")]
        return sorted(found, key=lambda record: record["uploadedAt"], reverse=True)

    def record(self, file_id: str) -> dict[str, Any] | None:
        return next((r for r in self.records() if r["id"] == file_id), None)

    def current(self) -> dict[str, Any] | None:
        usable = [r for r in self.records() if r["report"]]
        settings = self.path / "settings.json"
        chosen = json.loads(settings.read_text(encoding="utf-8"))["currentFile"] if settings.exists() else None
        return next((r for r in usable if r["id"] == chosen), usable[0] if usable else None)

    def choose(self, file_id: str) -> None:
        self.path.mkdir(parents=True, exist_ok=True)
        (self.path / "settings.json").write_text(json.dumps({"currentFile": file_id}), encoding="utf-8")


def from_header(x_workspace_id: Annotated[str, Header()]) -> Workspace:
    try:
        return Workspace(x_workspace_id)
    except ValueError as exc:
        raise HTTPException(400, "The workspace id is not valid.") from exc
