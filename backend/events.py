"""The activity log an administrator reads. Never holds passwords, question text or file contents."""

from __future__ import annotations

import hashlib
import logging

import psycopg

from backend.db import DatabaseUnavailable, connect

logger = logging.getLogger(__name__)


def write(
    db: psycopg.Connection, user_id: str | None, token: str | None, kind: str, detail: str = "",
    tokens_in: int = 0, tokens_out: int = 0,
) -> None:
    """One line on an open connection."""
    hashed = hashlib.sha256(token.encode()).digest() if token else None
    db.execute(
        "SELECT log_event(%s, %s, %s, %s, %s, %s)", (user_id, hashed, kind, detail, tokens_in, tokens_out)
    )


def record(
    user_id: str | None, token: str | None, kind: str, detail: str = "",
    tokens_in: int = 0, tokens_out: int = 0,
) -> None:
    """One line on its own connection. A log problem never breaks what the user was doing."""
    try:
        with connect() as db:
            write(db, user_id, token, kind, detail, tokens_in, tokens_out)
    except (DatabaseUnavailable, psycopg.Error) as exc:
        logger.warning("Could not write the activity log: %s", type(exc).__name__)
