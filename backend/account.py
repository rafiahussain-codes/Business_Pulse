"""Lets a signed-in user delete their data, or their whole account. The password is asked again."""

from __future__ import annotations

from argon2.exceptions import Argon2Error, InvalidHashError
from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, Field

from backend import auth, events, storage
from backend.db import connect

router = APIRouter(prefix="/api/account")


class Confirmation(BaseModel):
    password: str = Field(max_length=128)


def _confirm(user_id: str, password: str) -> None:
    """Wrong passwords are counted here too, so an open computer cannot be used to guess."""
    with connect(user_id) as db:
        if db.execute("SELECT recent_failures(%s)", (user_id,)).fetchone()[0] >= auth.MAX_FAILURES:
            raise HTTPException(429, "Too many wrong passwords. Try again in 15 minutes.")
        saved = db.execute("SELECT own_password_hash()").fetchone()[0]
        try:
            auth._hasher.verify(saved, password)
            right = True
        except (Argon2Error, InvalidHashError):
            right = False
            db.execute("SELECT record_failure(%s)", (user_id,))
    if not right:
        raise HTTPException(403, "That password is wrong.")


@router.post("/delete-data")
def delete_data(body: Confirmation, user_id: auth.UserDep) -> dict[str, bool]:
    _confirm(user_id, body.password)
    with connect(user_id) as db:
        db.execute("DELETE FROM decisions")
        db.execute("DELETE FROM files")
        db.execute("UPDATE stores SET name = 'My store', currency = 'PKR'")
    storage.forget(user_id)
    events.record(user_id, None, "data_deleted")
    return {"deleted": True}


@router.post("/delete")
def delete_account(body: Confirmation, user_id: auth.UserDep, response: Response) -> dict[str, bool]:
    _confirm(user_id, body.password)
    with connect(user_id) as db:
        db.execute("SELECT delete_own_account()")
    storage.forget(user_id)
    # The account's own lines went with it; this one names nobody.
    events.record(None, None, "account_deleted")
    response.delete_cookie(auth.COOKIE)
    return {"deleted": True}
