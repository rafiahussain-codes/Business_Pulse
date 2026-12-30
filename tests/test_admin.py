"""The admin page: only administrators see other accounts, and never passwords or sales figures."""

from __future__ import annotations

import os
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from dotenv import dotenv_values
from fastapi.testclient import TestClient

from backend.app import app

ENV = dotenv_values(Path(__file__).resolve().parent.parent / ".env")
ADMIN_URL, APP_URL = ENV.get("TEST_DATABASE_ADMIN_URL"), ENV.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not (ADMIN_URL and APP_URL), reason="No test database in .env")


@pytest.fixture(scope="module")
def people() -> Iterator[tuple[TestClient, TestClient, str]]:
    """An administrator and an ordinary user who has a file."""
    import psycopg

    from database.setup import set_up

    set_up(ADMIN_URL, APP_URL)
    before = os.environ.get("DATABASE_URL")
    os.environ["DATABASE_URL"] = APP_URL
    domain = f"{uuid.uuid4().hex}.test"
    clients = []
    for name in ("boss", "seller"):
        client = TestClient(app, base_url="https://testserver")
        body = {"email": f"{name}@{domain}", "password": "correct-Horse-7"}
        assert client.post("/api/auth/signup", json=body).status_code == 201
        clients.append(client)
    with psycopg.connect(ADMIN_URL) as db:
        db.execute("UPDATE users SET is_admin = true WHERE email = %s", (f"boss@{domain}",))
        db.execute(
            "INSERT INTO files (user_id, name, currency, csv, check_result, report)"
            " SELECT id, 'march.csv', 'PKR', 'secret-rows', '{}', '{\"sales\": 987654}'"
            " FROM users WHERE email = %s", (f"seller@{domain}",),
        )
    yield clients[0], clients[1], domain
    with psycopg.connect(ADMIN_URL) as db:
        db.execute("DELETE FROM users WHERE email LIKE %s", (f"%@{domain}",))
    if before is None:
        os.environ.pop("DATABASE_URL")
    else:
        os.environ["DATABASE_URL"] = before


def test_administrator_sees_accounts_and_file_names_only(people: tuple) -> None:
    boss, _, domain = people
    assert boss.get("/api/admin/me").json() == {"admin": True}
    response = boss.get("/api/admin/overview")
    assert response.status_code == 200, response.text
    seller = next(u for u in response.json()["users"] if u["email"] == f"seller@{domain}")
    assert [f["name"] for f in seller["files"]] == ["march.csv"]
    assert set(seller) == {
        "email", "joined", "confirmed", "decisions", "files", "signIns", "lastSignIn",
        "questions", "inputTokens", "outputTokens",
    }
    for secret in ("secret-rows", "987654", "argon2"):
        assert secret not in response.text


def test_others_are_refused(people: tuple) -> None:
    seller = people[1]
    assert seller.get("/api/admin/me").json() == {"admin": False}
    assert seller.get("/api/admin/overview").status_code == 403
    assert TestClient(app, base_url="https://testserver").get("/api/admin/overview").status_code == 401


def test_the_app_cannot_make_anyone_administrator(people: tuple) -> None:
    import psycopg

    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        with psycopg.connect(APP_URL) as db:
            db.execute("UPDATE users SET is_admin = true")


def test_sign_ins_tokens_and_actions_are_recorded(people: tuple) -> None:
    from backend import events

    boss, seller, domain = people
    email = f"seller@{domain}"
    wrong = {"email": email, "password": "wrong-password"}
    assert seller.post("/api/auth/signin", json=wrong).status_code == 401
    unknown = {"email": f"typo@{domain}", "password": "wrong-password"}
    assert seller.post("/api/auth/signin", json=unknown).status_code == 401
    right = {"email": email, "password": "correct-Horse-7"}
    assert seller.post("/api/auth/signin", json=right).status_code == 200
    user = seller.get("/api/auth/me").json()["id"]
    token = seller.cookies["selnum_session"]
    events.record(user, token, "ask", "AI", 1200, 80)
    events.record(user, token, "ask", "built-in")

    data = boss.get("/api/admin/overview").json()
    mine = next(u for u in data["users"] if u["email"] == email)
    assert (mine["questions"], mine["inputTokens"], mine["outputTokens"]) == (2, 1200, 80)
    assert mine["signIns"] == 2 and mine["lastSignIn"]
    asked = next(e for e in data["questions"] if e["email"] == email and e["detail"] == "AI")
    assert (asked["inputTokens"], asked["outputTokens"], asked["loginTokens"]) == (1200, 80, 1280)
    signed = [e for e in data["signIns"] if e["email"] == email]
    assert signed[0]["kind"] == "sign_in" and signed[0]["loginTokens"] == 1280
    assert any(e["detail"] == "wrong password" for e in signed)
    assert any(e["detail"] == "no such account" and e["email"] is None for e in data["signIns"])
    assert f"typo@{domain}" not in str(data) and token not in str(data)
