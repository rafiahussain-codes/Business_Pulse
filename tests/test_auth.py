"""Sign-up, sign-in and sign-out. The tests that need accounts use the test database."""

from __future__ import annotations

import hashlib
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from dotenv import dotenv_values
from fastapi.testclient import TestClient

from backend import auth
from backend.app import app

ENV = dotenv_values(Path(__file__).resolve().parent.parent / ".env")
ADMIN_URL, APP_URL = ENV.get("TEST_DATABASE_ADMIN_URL"), ENV.get("TEST_DATABASE_URL")
needs_database = pytest.mark.skipif(not (ADMIN_URL and APP_URL), reason="No test database in .env")
PASSWORD = "correct-Horse-7"


def browser() -> TestClient:
    # https, because the session cookie is only sent over a secure address.
    return TestClient(app, base_url="https://testserver")


@pytest.fixture(autouse=True)
def fresh_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", APP_URL or "")
    monkeypatch.setenv("BUSINESSPULSE_COOKIE_SECURE", "on")
    monkeypatch.setenv("BUSINESSPULSE_EMAIL", "")
    monkeypatch.setenv("SMTP_HOST", "")


@pytest.fixture(scope="module")
def account() -> Iterator[str]:
    """An email used by these tests; every account they make is removed afterwards."""
    psycopg = pytest.importorskip("psycopg")
    from database.setup import set_up

    set_up(ADMIN_URL, APP_URL)
    domain = f"{uuid.uuid4().hex}.test"
    yield f"owner@{domain}"
    with psycopg.connect(ADMIN_URL) as db:
        db.execute("DELETE FROM users WHERE email LIKE %s", (f"%@{domain}",))


def test_without_a_database_nothing_is_let_in(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "")
    client = browser()
    body = {"email": "a@b.test", "password": PASSWORD}
    assert client.post("/api/auth/signin", json=body).status_code == 503
    assert client.post("/api/auth/signup", json=body).status_code == 503
    assert client.get("/api/auth/me").status_code == 401


@pytest.mark.parametrize("body", [
    {"email": "not-an-email", "password": PASSWORD},
    {"email": "a@b.test", "password": "short"},
])
def test_bad_details_are_refused(body: dict) -> None:
    assert browser().post("/api/auth/signup", json=body).status_code == 422


@needs_database
def test_sign_up_sign_out_and_sign_in(account: str) -> None:
    client = browser()
    made = client.post("/api/auth/signup", json={"email": account.upper(), "password": PASSWORD})
    assert made.status_code == 201 and made.json() == {"email": account, "verify": False}
    cookie = made.headers["set-cookie"].lower()
    assert "httponly" in cookie and "secure" in cookie and "samesite=lax" in cookie
    first = client.get("/api/auth/me").json()["id"]

    token = client.cookies[auth.COOKIE]
    assert client.post("/api/auth/signout").status_code == 200
    assert client.get("/api/auth/me").status_code == 401
    # A copy of the old cookie no longer works.
    assert browser().get("/api/auth/me", headers={"Cookie": f"{auth.COOKIE}={token}"}).status_code == 401

    assert client.post("/api/auth/signin", json={"email": account, "password": PASSWORD}).status_code == 200
    assert client.get("/api/auth/me").json()["id"] == first
    again = browser().post("/api/auth/signup", json={"email": account, "password": PASSWORD})
    assert again.status_code == 409


@needs_database
def test_wrong_password_is_refused_and_then_slowed_down(account: str) -> None:
    client = browser()
    email = f"two.{account}"
    client.post("/api/auth/signup", json={"email": email, "password": PASSWORD})
    client.cookies.clear()
    for address in (email, f"nobody.{account}"):
        refused = client.post("/api/auth/signin", json={"email": address, "password": "wrong-password"})
        assert refused.status_code == 401 and refused.json()["detail"] == auth.WRONG
    for _ in range(auth.MAX_FAILURES - 1):
        client.post("/api/auth/signin", json={"email": email, "password": "wrong-password"})
    blocked = client.post("/api/auth/signin", json={"email": email, "password": PASSWORD})
    assert blocked.status_code == 429 and not client.cookies


@needs_database
def test_expired_and_made_up_sessions_are_refused(account: str) -> None:
    from backend.db import connect

    client = browser()
    client.post("/api/auth/signup", json={"email": f"three.{account}", "password": PASSWORD})
    user = client.get("/api/auth/me").json()["id"]
    with connect() as db:
        db.execute(
            "SELECT start_session(%s, %s, now() - interval '1 minute')",
            (user, hashlib.sha256(b"old-token").digest()),
        )
    for token in ("old-token", "made-up-token"):
        headers = {"Cookie": f"{auth.COOKIE}={token}"}
        assert browser().get("/api/auth/me", headers=headers).status_code == 401


@pytest.fixture
def sent(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, str]]:
    """Turns email on and keeps what would be sent."""
    messages: list[tuple[str, str]] = []
    monkeypatch.setenv("BUSINESSPULSE_EMAIL", "console")
    monkeypatch.setattr(auth.mailer, "send", lambda to, subject, text: messages.append((to, text)))
    return messages


def token_in(message: tuple[str, str]) -> str:
    return message[1].split("#")[1].split()[0]


@needs_database
def test_email_must_be_confirmed_once(account: str, sent: list) -> None:
    client, email = browser(), f"four.{account}"
    body = {"email": email, "password": PASSWORD}
    assert client.post("/api/auth/signup", json=body).json()["verify"] is True
    assert not client.cookies and sent[0][0] == email
    assert client.post("/api/auth/signin", json=body).status_code == 403

    link = token_in(sent[0])
    assert client.post("/api/auth/verify", json={"token": link}).status_code == 200
    assert client.get("/api/auth/me").status_code == 200
    assert browser().post("/api/auth/verify", json={"token": link}).status_code == 400
    assert browser().post("/api/auth/signin", json=body).status_code == 200


@needs_database
def test_forgotten_password_is_replaced_and_old_sessions_end(account: str, sent: list) -> None:
    signed_in, email = browser(), f"five.{account}"
    signed_in.post("/api/auth/signup", json={"email": email, "password": PASSWORD})
    signed_in.post("/api/auth/verify", json={"token": token_in(sent[0])})

    visitor = browser()
    known = visitor.post("/api/auth/forgot", json={"email": email})
    unknown = visitor.post("/api/auth/forgot", json={"email": f"nobody.{account}"})
    assert known.json() == unknown.json() and len(sent) == 2
    link = token_in(sent[1])
    new = {"token": link, "password": "another-Horse-9"}
    assert visitor.post("/api/auth/reset", json=new).status_code == 200
    assert visitor.post("/api/auth/reset", json=new).status_code == 400
    assert signed_in.get("/api/auth/me").status_code == 401
    assert visitor.post("/api/auth/signin", json={"email": email, "password": PASSWORD}).status_code == 401
    assert visitor.post("/api/auth/signin", json={"email": email, "password": "another-Horse-9"}).status_code == 200


def test_password_reset_says_when_email_is_not_set_up() -> None:
    assert browser().post("/api/auth/forgot", json={"email": "a@b.test"}).status_code == 503


@needs_database
def test_unused_session_ends_after_a_day(account: str) -> None:
    import psycopg

    client = browser()
    client.post("/api/auth/signup", json={"email": f"six.{account}", "password": PASSWORD})
    user = client.get("/api/auth/me").json()["id"]
    with psycopg.connect(ADMIN_URL) as db:
        db.execute("UPDATE sessions SET last_seen = now() - interval '25 hours' WHERE user_id = %s", (user,))
    assert client.get("/api/auth/me").status_code == 401


@needs_database
def test_delete_data_then_account(account: str) -> None:
    client, email = browser(), f"seven.{account}"
    client.post("/api/auth/signup", json={"email": email, "password": PASSWORD})
    user = client.get("/api/auth/me").json()["id"]
    from backend.db import connect

    with connect(user) as db:
        db.execute("INSERT INTO decisions (id, data) VALUES ('d1', '{}')")
    wrong = client.post("/api/account/delete-data", json={"password": "wrong-password"})
    assert wrong.status_code == 403
    assert client.post("/api/account/delete-data", json={"password": PASSWORD}).status_code == 200
    with connect(user) as db:
        assert db.execute("SELECT count(*) FROM decisions").fetchone()[0] == 0
    assert client.get("/api/auth/me").status_code == 200

    assert client.post("/api/account/delete", json={"password": PASSWORD}).status_code == 200
    again = browser().post("/api/auth/signin", json={"email": email, "password": PASSWORD})
    assert again.status_code == 401


def test_delete_needs_a_sign_in() -> None:
    for path in ("delete-data", "delete"):
        assert browser().post(f"/api/account/{path}", json={"password": PASSWORD}).status_code == 401
