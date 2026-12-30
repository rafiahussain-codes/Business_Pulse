"""Keeps each signed-in user's files, results and decisions in PostgreSQL.

Every query runs as that user, so Row Level Security returns only their rows. The agents work on
files, so a file is written to a temporary folder for as long as it is being read.
"""

from __future__ import annotations

import json
import tempfile
import threading
import uuid
from collections import OrderedDict
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pandas as pd
from psycopg.types.json import Jsonb

from business_agent import load_validated_inputs
from data_agent.agent import run_data_agent
from backend.db import connect

# Cleaned rows of recent files, so What if and Ask do not clean the file again each time.
_ROWS_KEPT = 8
_rows: OrderedDict[tuple[str, str, bool], tuple[pd.DataFrame, dict[str, Any]]] = OrderedDict()
_rows_lock = threading.Lock()

_COLUMNS = "id, name, uploaded_at, currency, exclude_faulty_rows, check_result, report"


def forget(user_id: str) -> None:
    """Drops the rows held in memory for a user whose data is deleted."""
    with _rows_lock:
        for key in [key for key in _rows if key[0] == user_id]:
            del _rows[key]


class DatabaseStore:
    def __init__(self, user_id: str) -> None:
        self.key = user_id

    def _record(self, row: tuple) -> dict[str, Any]:
        record = {
            "id": row[0].hex, "name": row[1], "uploadedAt": row[2].isoformat(), "currency": row[3],
            "excludeFaultyRows": row[4], "check": row[5], "report": row[6],
        }
        record["loadRows"] = lambda: self.rows(record)
        return record

    def settings(self) -> dict[str, str]:
        """The store's name and the currency label the owner chose."""
        with connect(self.key) as db:
            found = db.execute("SELECT name, currency FROM stores").fetchone()
        return {"name": found[0], "currency": found[1]} if found else {"name": "My store", "currency": "PKR"}

    def save_settings(self, name: str, currency: str) -> None:
        with connect(self.key) as db:
            db.execute("UPDATE stores SET name = %s, currency = %s", (name, currency))

    def use_ai_question(self, limit: int) -> bool:
        """Counts one AI question, unless the user has had `limit` in the last hour.

        Kept in the database: a server may restart, or run as several copies.
        """
        with connect(self.key) as db:
            db.execute("DELETE FROM ai_asks WHERE asked_at < now() - interval '1 hour'")
            if db.execute("SELECT count(*) FROM ai_asks").fetchone()[0] >= limit:
                return False
            db.execute("INSERT INTO ai_asks DEFAULT VALUES")
        return True

    def records(self) -> list[dict[str, Any]]:
        """All uploaded files, newest first."""
        with connect(self.key) as db:
            found = db.execute(f"SELECT {_COLUMNS} FROM files ORDER BY uploaded_at DESC").fetchall()
        return [self._record(row) for row in found]

    def record(self, file_id: str) -> dict[str, Any] | None:
        return next((r for r in self.records() if r["id"] == file_id), None)

    def current(self) -> dict[str, Any] | None:
        """The file the dashboard shows: the one the owner chose, or the newest usable one."""
        usable = [r for r in self.records() if r["report"]]
        with connect(self.key) as db:
            found = db.execute("SELECT current_file FROM stores").fetchone()
        chosen = found[0].hex if found and found[0] else None
        return next((r for r in usable if r["id"] == chosen), usable[0] if usable else None)

    def choose(self, file_id: str) -> None:
        with connect(self.key) as db:
            db.execute("UPDATE stores SET current_file = %s", (uuid.UUID(file_id),))

    def _csv(self, file_id: str) -> bytes:
        with connect(self.key) as db:
            return bytes(db.execute("SELECT csv FROM files WHERE id = %s", (uuid.UUID(file_id),)).fetchone()[0])

    @contextmanager
    def folder(self, file_id: str | None = None) -> Iterator[Path]:
        """A temporary folder named after the file, holding its CSV when it is already saved."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temporary:
            folder = Path(temporary) / (file_id or uuid.uuid4().hex)
            folder.mkdir()
            if file_id:
                (folder / "sales.csv").write_bytes(self._csv(file_id))
            yield folder

    def save(self, folder: Path, record: dict[str, Any]) -> None:
        report = record["report"]
        with connect(self.key) as db:
            db.execute(
                "INSERT INTO files (id, name, uploaded_at, currency, exclude_faulty_rows, csv, check_result, report)"
                " VALUES (%s, %s, %s, %s, %s, %s, %s, %s)"
                " ON CONFLICT (id) DO UPDATE SET currency = excluded.currency,"
                " exclude_faulty_rows = excluded.exclude_faulty_rows,"
                " check_result = excluded.check_result, report = excluded.report",
                (
                    uuid.UUID(record["id"]), record["name"], record["uploadedAt"], record["currency"],
                    record["excludeFaultyRows"], (folder / "sales.csv").read_bytes(),
                    Jsonb(record["check"]), Jsonb(report) if report else None,
                ),
            )

    def rows(self, record: dict[str, Any]) -> tuple[pd.DataFrame, dict[str, Any]]:
        """The cleaned rows of a saved file. The caller has already read its record as this user."""
        key = (self.key, record["id"], record["excludeFaultyRows"])
        with _rows_lock:
            kept = _rows.get(key)
        if kept is None:
            with self.folder(record["id"]) as folder:
                check = run_data_agent(
                    folder / "sales.csv", reports_dir=folder,
                    exclude_faulty_rows=record["excludeFaultyRows"],
                )
                kept = load_validated_inputs(check)
            with _rows_lock:
                _rows[key] = kept
                while len(_rows) > _ROWS_KEPT:
                    _rows.popitem(last=False)
        return kept[0].copy(), dict(kept[1])

    @contextmanager
    def decisions(self) -> Iterator[Path]:
        """The user's decisions as the ledger file the decision tracker reads and writes."""
        with connect(self.key) as db:
            saved = [row[0] for row in db.execute("SELECT data FROM decisions ORDER BY created_at, id")]
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temporary:
            ledger = Path(temporary) / "decisions.json"
            ledger.write_text(json.dumps(saved), encoding="utf-8")
            yield ledger
            after = json.loads(ledger.read_text(encoding="utf-8"))
        changed = [entry for entry in after if entry not in saved]
        if changed:
            with connect(self.key) as db:
                for entry in changed:
                    db.execute(
                        "INSERT INTO decisions (id, data) VALUES (%s, %s)"
                        " ON CONFLICT (user_id, id) DO UPDATE SET data = excluded.data",
                        (entry["decision_id"], Jsonb(entry)),
                    )
