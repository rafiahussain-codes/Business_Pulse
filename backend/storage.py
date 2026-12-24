"""Keeps each browser's files, results and decisions in its own folder until login exists."""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any

from config import DEFAULT_REPORTS_DIR


class InvalidWorkspace(ValueError):
    """The workspace id is not a UUID, so it must not be used in a path."""


class Workspace:
    def __init__(self, workspace_id: str) -> None:
        try:
            parsed = uuid.UUID(workspace_id)
        except (ValueError, AttributeError, TypeError) as exc:
            raise InvalidWorkspace("The workspace id is not valid.") from exc
        self.path: Path = DEFAULT_REPORTS_DIR / "workspaces" / str(parsed)

    @property
    def decisions_path(self) -> Path:
        return self.path / "decisions.json"

    def new_file_dir(self) -> Path:
        folder = self.path / "files" / uuid.uuid4().hex
        folder.mkdir(parents=True)
        return folder

    def file_dir(self, file_id: str) -> Path:
        return self.path / "files" / file_id

    def save_record(self, folder: Path, record: dict[str, Any]) -> None:
        target = folder / "record.json"
        draft = target.with_suffix(".tmp")
        draft.write_text(json.dumps(record), encoding="utf-8")
        draft.replace(target)

    def records(self) -> list[dict[str, Any]]:
        """All uploaded files, newest first."""
        found = [
            json.loads(path.read_text(encoding="utf-8")) for path in self.path.glob("files/*/record.json")
        ]
        return sorted(found, key=lambda record: record["uploadedAt"], reverse=True)

    def record(self, file_id: str) -> dict[str, Any] | None:
        return next((r for r in self.records() if r["id"] == file_id), None)

    def current(self) -> dict[str, Any] | None:
        """The file the dashboard shows: the one the owner chose, or the newest usable one."""
        usable = [r for r in self.records() if r["report"]]
        chosen = self._settings().get("currentFile")
        return next((r for r in usable if r["id"] == chosen), usable[0] if usable else None)

    def choose(self, file_id: str) -> None:
        self.path.mkdir(parents=True, exist_ok=True)
        self._settings_path.write_text(json.dumps({"currentFile": file_id}), encoding="utf-8")

    @property
    def _settings_path(self) -> Path:
        return self.path / "settings.json"

    def _settings(self) -> dict[str, Any]:
        if not self._settings_path.exists():
            return {}
        return json.loads(self._settings_path.read_text(encoding="utf-8"))
