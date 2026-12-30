"""Sign-up, sign-in, sign-out, email checking and password reset.

Passwords are stored only as Argon2 hashes. A sign-in gives the browser a random token in a cookie
that scripts cannot read; the database keeps only the token's hash.
"""

from __future__ import annotations

import hashlib
import os
import re
import secrets
from datetime import datetime, timedelta, timezone
from typing import Annotated

import psycopg
from argon2 import PasswordHasher
from argon2.exceptions import Argon2Error, InvalidHashError
from fastapi import APIRouter, BackgroundTasks, Cookie, Depends, Header, HTTPException, Response
from pydantic import BaseModel, Field

from backend import events, mailer
from backend.db import connect

COOKIE = "selnum_session"
SESSION_DAYS = 7
MIN_PASSWORD = 8
MAX_FAILURES = 5
VERIFY_HOURS = 24
RESET_HOURS = 1
BAD_LINK = "This link has been used or is out of date. Ask for a new one."
WRONG = "The email or password is wrong."
_EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")

router = APIRouter(prefix="/api/auth")
_hasher = PasswordHasher()
# Checked when no account has the email, so both cases take the same time.
_NOBODY = _hasher.hash(secrets.token_urlsafe(16))


class Credentials(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=128)


def _hashed(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


def _check_password(password: str) -> None:
    if len(password) < MIN_PASSWORD:
        raise HTTPException(422, f"Use a password of at least {MIN_PASSWORD} characters.")


def _new_link(connection: psycopg.Connection, user_id: str, kind: str, hours: int) -> str | None:
    """A one-time token, or None when one was made moments ago."""
    token = secrets.token_urlsafe(32)
    until = datetime.now(timezone.utc) + timedelta(hours=hours)
    made = connection.execute(
        "SELECT create_email_token(%s, %s, %s, %s)", (user_id, kind, _hashed(token), until)
    ).fetchone()[0]
    return token if made else None


def _send_verification(background: BackgroundTasks, email: str, token: str | None) -> None:
    if token:
        background.add_task(
            mailer.send, email, "Confirm your Selnum email",
            f"Open this link to confirm your email. It works once, for {VERIFY_HOURS} hours.\n\n"
            f"{mailer.link('verify', token)}",
        )


def _start_session(connection: psycopg.Connection, user_id: str, response: Response) -> str:
    token = secrets.token_urlsafe(32)
    until = datetime.now(timezone.utc) + timedelta(days=SESSION_DAYS)
    connection.execute("SELECT start_session(%s, %s, %s)", (user_id, _hashed(token), until))
    response.set_cookie(
        COOKIE, token, max_age=SESSION_DAYS * 24 * 3600, httponly=True, samesite="lax",
        secure=os.environ.get("BUSINESSPULSE_COOKIE_SECURE", "on").lower() != "off",
    )
    return token


def _browser(agent: str | None) -> str:
    """A short name for the sign-in history; the full browser text is not kept."""
    agent = agent or ""
    for sign, name in (("Edg", "Edge"), ("OPR", "Opera"), ("Firefox", "Firefox"),
                       ("Chrome", "Chrome"), ("Safari", "Safari")):
        if sign in agent:
            return f"{name}, phone" if "Mobile" in agent else name
    return "Other"


def current_user(token: Annotated[str | None, Cookie(alias=COOKIE)] = None) -> str:
    """The signed-in user's id, or 401."""
    if token:
        with connect() as connection:
            found = connection.execute("SELECT session_owner(%s)", (_hashed(token),)).fetchone()[0]
        if found:
            return str(found)
    raise HTTPException(401, "Sign in first.")


UserDep = Annotated[str, Depends(current_user)]


@router.post("/signup", status_code=201)
def sign_up(body: Credentials, response: Response, background: BackgroundTasks) -> dict[str, str | bool]:
    email = body.email.strip().lower()
    if not _EMAIL.fullmatch(email):
        raise HTTPException(422, "Enter a real email address.")
    _check_password(body.password)
    password_hash = _hasher.hash(body.password)
    must_verify = mailer.mode() is not None
    try:
        with connect() as connection:
            user_id = str(connection.execute("SELECT register_user(%s, %s)", (email, password_hash)).fetchone()[0])
            if must_verify:
                _send_verification(background, email, _new_link(connection, user_id, "verify", VERIFY_HOURS))
                events.write(connection, user_id, None, "sign_up")
            else:
                token = _start_session(connection, user_id, response)
                events.write(connection, user_id, token, "sign_up")
                events.write(connection, user_id, token, "sign_in", "new account")
    except psycopg.errors.UniqueViolation as exc:
        raise HTTPException(409, "An account with this email already exists. Sign in instead.") from exc
    return {"email": email, "verify": must_verify}


@router.post("/signin")
def sign_in(
    body: Credentials, response: Response, background: BackgroundTasks,
    user_agent: Annotated[str | None, Header()] = None,
) -> dict[str, str]:
    email = body.email.strip().lower()
    must_verify = mailer.mode() is not None
    refused: tuple[int, str] | None = None
    with connect() as connection:
        blocked = connection.execute("SELECT recent_failures(%s)", (email,)).fetchone()[0] >= MAX_FAILURES
        found = connection.execute("SELECT id, password_hash FROM find_login(%s)", (email,)).fetchone()
        user_id = str(found[0]) if found else None
        if blocked:
            refused = (429, "Too many wrong passwords. Try again in 15 minutes.")
            events.write(connection, user_id, None, "sign_in_failed", "blocked after wrong passwords")
        else:
            try:
                _hasher.verify(found[1] if found else _NOBODY, body.password)
                right = found is not None
            except (Argon2Error, InvalidHashError):
                right = False
            if not right:
                refused = (401, WRONG)
                connection.execute("SELECT record_failure(%s)", (email,))
                # The typed email is not kept for unknown accounts: people mistype passwords into it.
                events.write(connection, user_id, None, "sign_in_failed",
                             "wrong password" if found else "no such account")
            else:
                connection.execute("SELECT clear_failures(%s)", (email,))
                if must_verify and not connection.execute("SELECT is_verified(%s)", (user_id,)).fetchone()[0]:
                    refused = (403, "Confirm your email first. Open the link we sent you.")
                    _send_verification(background, email, _new_link(connection, user_id, "verify", VERIFY_HOURS))
                    events.write(connection, user_id, None, "sign_in_failed", "email not confirmed")
                else:
                    token = _start_session(connection, user_id, response)
                    events.write(connection, user_id, token, "sign_in", _browser(user_agent))
    # Raised after the block, so that what was counted and written above is saved.
    if refused:
        raise HTTPException(*refused)
    return {"email": email}


class Token(BaseModel):
    token: str = Field(max_length=200)


class NewPassword(Token):
    password: str = Field(max_length=128)


class Email(BaseModel):
    email: str = Field(max_length=254)


@router.post("/verify")
def verify_email(body: Token, response: Response) -> dict[str, bool]:
    with connect() as connection:
        user_id = connection.execute("SELECT use_verify_token(%s)", (_hashed(body.token),)).fetchone()[0]
        if user_id:
            token = _start_session(connection, str(user_id), response)
            events.write(connection, str(user_id), token, "sign_in", "email confirmed")
    if not user_id:
        raise HTTPException(400, BAD_LINK)
    return {"verified": True}


@router.post("/forgot")
def forgot_password(body: Email, background: BackgroundTasks) -> dict[str, str]:
    if mailer.mode() is None:
        raise HTTPException(503, "Password reset is not set up yet.")
    email = body.email.strip().lower()
    with connect() as connection:
        found = connection.execute("SELECT id FROM find_login(%s)", (email,)).fetchone()
        token = _new_link(connection, str(found[0]), "reset", RESET_HOURS) if found else None
    if token:
        background.add_task(
            mailer.send, email, "Choose a new Selnum password",
            f"Open this link to choose a new password. It works once, for {RESET_HOURS} hour.\n\n"
            f"{mailer.link('reset', token)}\n\nIf you did not ask for this, ignore this message.",
        )
    # The same words whether or not the account exists.
    return {"message": "If an account uses this email, a link is on its way."}


@router.post("/reset")
def reset_password(body: NewPassword, response: Response) -> dict[str, bool]:
    _check_password(body.password)
    with connect() as connection:
        user_id = connection.execute(
            "SELECT use_reset_token(%s, %s)", (_hashed(body.token), _hasher.hash(body.password))
        ).fetchone()[0]
    if not user_id:
        raise HTTPException(400, BAD_LINK)
    events.record(str(user_id), None, "password_reset")
    response.delete_cookie(COOKIE)
    return {"reset": True}


@router.post("/signout")
def sign_out(response: Response, token: Annotated[str | None, Cookie(alias=COOKIE)] = None) -> dict[str, bool]:
    if token:
        with connect() as connection:
            user_id = connection.execute("SELECT session_owner(%s)", (_hashed(token),)).fetchone()[0]
            if user_id:
                events.write(connection, str(user_id), token, "sign_out")
            connection.execute("SELECT end_session(%s)", (_hashed(token),))
    response.delete_cookie(COOKIE)
    return {"signedOut": True}


@router.get("/me")
def me(user_id: UserDep) -> dict[str, str]:
    return {"id": user_id}
