"""The real routes with PostgreSQL: two signed-in users, each with only their own data."""

from __future__ import annotations

import os
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from dotenv import dotenv_values
from fastapi.testclient import TestClient

from backend.app import app, get_store
from config import TEST_DATASETS_DIR

ENV = dotenv_values(Path(__file__).resolve().parent.parent / ".env")
ADMIN_URL, APP_URL = ENV.get("TEST_DATABASE_ADMIN_URL"), ENV.get("TEST_DATABASE_URL")
needs_database = pytest.mark.skipif(not (ADMIN_URL and APP_URL), reason="No test database in .env")


@pytest.fixture(scope="module")
def real_store() -> Iterator[None]:
    """Takes the stand-in away for this file."""
    stand_in = app.dependency_overrides.pop(get_store)
    yield
    app.dependency_overrides[get_store] = stand_in


@pytest.mark.parametrize("path", ["files", "report", "report/pdf", "decisions"])
def test_data_needs_a_sign_in(real_store: None, path: str) -> None:
    client = TestClient(app, base_url="https://testserver")
    assert client.get(f"/api/{path}", headers={"X-Workspace-Id": str(uuid.uuid4())}).status_code == 401


@pytest.fixture(scope="module")
def people(real_store: None) -> Iterator[tuple[TestClient, TestClient]]:
    psycopg = pytest.importorskip("psycopg")
    from database.setup import set_up

    set_up(ADMIN_URL, APP_URL)
    before = os.environ.get("DATABASE_URL")
    os.environ["DATABASE_URL"] = APP_URL
    domain = f"{uuid.uuid4().hex}.test"
    clients = []
    for name in ("first", "second"):
        client = TestClient(app, base_url="https://testserver")
        body = {"email": f"{name}@{domain}", "password": "correct-Horse-7"}
        assert client.post("/api/auth/signup", json=body).status_code == 201
        clients.append(client)
    yield clients[0], clients[1]
    with psycopg.connect(ADMIN_URL) as db:
        db.execute("DELETE FROM users WHERE email LIKE %s", (f"%@{domain}",))
    if before is None:
        os.environ.pop("DATABASE_URL")
    else:
        os.environ["DATABASE_URL"] = before


@needs_database
def test_upload_results_and_decisions_stay_with_their_owner(people: tuple) -> None:
    first, second = people
    content = (TEST_DATASETS_DIR / "noor_threads_sales.csv").read_bytes()
    uploaded = first.post("/api/files", files={"file": ("noor.csv", content)})
    assert uploaded.status_code == 200 and uploaded.json()["current"], uploaded.text
    file_id = uploaded.json()["id"]

    report = first.get("/api/report").json()
    assert report["file"]["name"] == "noor.csv"
    # These read the cleaned rows, rebuilt from the CSV in the database.
    assert first.post("/api/what-if", json={"price": 5}).json()["difference"] > 0
    saved = first.post("/api/decisions", json={"title": "Raise prices", "goal": "profit", "changePct": 5})
    assert saved.status_code == 201 and saved.json()[0]["title"] == "Raise prices"
    assert [d["title"] for d in first.get("/api/decisions").json()] == ["Raise prices"]
    assert first.get("/api/report/pdf").content.startswith(b"%PDF")
    assert first.put("/api/currency", json={"currency": "USD"}).status_code == 200
    assert first.get("/api/report").json()["currency"] == "USD"

    assert second.get("/api/files").json() == []
    assert second.get("/api/report").status_code == 404
    assert second.get("/api/decisions").status_code == 404
    assert second.post(f"/api/files/{file_id}/use").status_code == 404
    assert second.post(f"/api/files/{file_id}/skip-rows").status_code == 404
    assert [f["id"] for f in first.get("/api/files").json()] == [file_id]


@needs_database
def test_a_reused_connection_forgets_the_user(people: tuple) -> None:
    from backend.db import connect

    user = people[0].get("/api/auth/me").json()["id"]
    with connect(user) as db:
        first = db.execute("SELECT pg_backend_pid(), app_user_id()::text").fetchone()
    with connect() as db:
        second = db.execute("SELECT pg_backend_pid(), app_user_id()").fetchone()
    assert first[0] == second[0] and first[1] == user
    assert second[1] is None


@needs_database
def test_store_name_and_currency_stay_with_the_account(people: tuple) -> None:
    first, second = people
    assert first.get("/api/store").json() == {"name": "My store", "currency": "PKR"}
    assert first.put("/api/store", json={"name": " Noor Threads ", "currency": "USD"}).status_code == 200
    assert first.get("/api/store").json() == {"name": "Noor Threads", "currency": "USD"}
    assert second.get("/api/store").json() == {"name": "My store", "currency": "PKR"}
    assert first.put("/api/store", json={"name": "  ", "currency": "USD"}).status_code == 422


@needs_database
def test_ai_questions_are_counted_per_user_in_the_database(people: tuple) -> None:
    from backend.storage import DatabaseStore

    ids = [client.get("/api/auth/me").json()["id"] for client in people]
    first, second = DatabaseStore(ids[0]), DatabaseStore(ids[1])
    assert [first.use_ai_question(2) for _ in range(3)] == [True, True, False]
    # A new copy of the server sees the same count, and another user has their own.
    assert DatabaseStore(ids[0]).use_ai_question(2) is False
    assert second.use_ai_question(2) is True
