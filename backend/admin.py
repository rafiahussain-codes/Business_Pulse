"""The administrator's panel: accounts, sign-ins, AI tokens and the activity log.

The database decides who is an administrator and what one may see (database/schema.sql). All
figures are worked out here; the page only shows them.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, HTTPException

from backend import auth
from backend.db import connect

router = APIRouter(prefix="/api/admin")

SHOWN = 200
_EVENTS = "SELECT at, email, kind, detail, input_tokens, output_tokens, login_tokens FROM admin_events(%s, %s)"


@router.get("/me")
def am_i_admin(user_id: auth.UserDep) -> dict[str, bool]:
    with connect(user_id) as db:
        return {"admin": db.execute("SELECT is_admin()").fetchone()[0]}


def _event(row: tuple) -> dict[str, Any]:
    at, email, kind, detail, tokens_in, tokens_out, login_tokens = row
    return {
        "at": at.isoformat(), "email": email, "kind": kind, "detail": detail,
        "inputTokens": tokens_in, "outputTokens": tokens_out, "loginTokens": login_tokens,
    }


@router.get("/overview")
def overview(user_id: auth.UserDep) -> dict[str, Any]:
    with connect(user_id) as db:
        if not db.execute("SELECT is_admin()").fetchone()[0]:
            raise HTTPException(403, "This page is for administrators.")
        users = db.execute("SELECT id, email, joined, confirmed, decisions FROM admin_users()").fetchall()
        files = db.execute("SELECT user_id, name, uploaded_at FROM admin_files()").fetchall()
        usage = {row[0]: row[1:] for row in db.execute(
            "SELECT user_id, sign_ins, last_sign_in, questions, input_tokens, output_tokens FROM admin_usage()"
        )}
        sign_ins = db.execute(_EVENTS, (["sign_in", "sign_in_failed", "sign_out"], SHOWN)).fetchall()
        questions = db.execute(_EVENTS, (["ask"], SHOWN)).fetchall()
        activity = db.execute(_EVENTS, (None, SHOWN)).fetchall()
        failed = db.execute("SELECT admin_failed_sign_ins(7)").fetchone()[0]

    owned: dict[Any, list[dict[str, str]]] = {}
    for owner, name, uploaded_at in files:
        owned.setdefault(owner, []).append({"name": name, "uploadedAt": uploaded_at.isoformat()})

    accounts = []
    for found, email, joined, confirmed, decisions in users:
        count, last, asked, tokens_in, tokens_out = usage.get(found, (0, None, 0, 0, 0))
        accounts.append({
            "email": email, "joined": joined.isoformat(), "confirmed": confirmed, "decisions": decisions,
            "files": owned.get(found, []), "signIns": count, "lastSignIn": last.isoformat() if last else None,
            "questions": asked, "inputTokens": tokens_in, "outputTokens": tokens_out,
        })

    week = datetime.now(timezone.utc) - timedelta(days=7)
    return {
        "totals": {
            "users": len(users),
            "confirmed": sum(1 for u in users if u[3]),
            "newThisWeek": sum(1 for u in users if u[2] > week),
            "activeThisWeek": sum(1 for u in usage.values() if u[1] and u[1] > week),
            "failedSignInsThisWeek": failed,
            "files": len(files),
            "decisions": sum(u[4] for u in users),
            "questions": sum(a["questions"] for a in accounts),
            "inputTokens": sum(a["inputTokens"] for a in accounts),
            "outputTokens": sum(a["outputTokens"] for a in accounts),
        },
        "users": accounts,
        "signIns": [_event(row) for row in sign_ins],
        "questions": [_event(row) for row in questions],
        "activity": [_event(row) for row in activity],
    }
