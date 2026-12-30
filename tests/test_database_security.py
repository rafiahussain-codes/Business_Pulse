"""Row Level Security: one user can never reach another user's rows.

Needs a real PostgreSQL test database (see database/README.md); skipped without one.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest
from dotenv import dotenv_values

psycopg = pytest.importorskip("psycopg")

from database.setup import set_up  # noqa: E402

ENV = dotenv_values(Path(__file__).resolve().parent.parent / ".env")
ADMIN_URL, APP_URL = ENV.get("TEST_DATABASE_ADMIN_URL"), ENV.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not (ADMIN_URL and APP_URL), reason="No test database in .env")

INSERT_FILE = (
    "INSERT INTO files (name, currency, csv, check_result) VALUES ('a.csv', 'PKR', 'x', '{}') RETURNING id"
)
TABLES = ("files", "stores", "decisions")


@contextmanager
def signed_in(user_id: str | None) -> Iterator["psycopg.Connection"]:
    """One request of the app, for one user. Committed unless it fails."""
    with psycopg.connect(APP_URL) as connection:
        if user_id:
            connection.execute("SELECT set_config('app.user_id', %s, true)", (user_id,))
        yield connection


@pytest.fixture(scope="module")
def people() -> Iterator[tuple[str, str, str]]:
    """Two users; the first has a file and a decision."""
    set_up(ADMIN_URL, APP_URL)
    ids = []
    for _ in range(2):
        with signed_in(None) as db:
            email = f"{uuid.uuid4().hex}@example.test"
            ids.append(str(db.execute("SELECT register_user(%s, 'hash')", (email,)).fetchone()[0]))
    with signed_in(ids[0]) as db:
        file_id = str(db.execute(INSERT_FILE).fetchone()[0])
        db.execute("INSERT INTO decisions (id, data) VALUES ('d1', '{}')")
    yield ids[0], ids[1], file_id
    with psycopg.connect(ADMIN_URL) as db:
        db.execute("DELETE FROM users WHERE id = ANY(%s::uuid[])", (ids,))


def count(db: "psycopg.Connection", table: str, owner: str) -> int:
    return db.execute(f"SELECT count(*) FROM {table} WHERE user_id = %s", (owner,)).fetchone()[0]


def test_owner_sees_their_rows(people: tuple) -> None:
    with signed_in(people[0]) as db:
        assert [count(db, table, people[0]) for table in TABLES] == [1, 1, 1]


@pytest.mark.parametrize("who", ["other user", "nobody"])
def test_others_cannot_see_change_or_delete(people: tuple, who: str) -> None:
    owner, other, _ = people
    with signed_in(other if who == "other user" else None) as db:
        for table in TABLES:
            assert count(db, table, owner) == 0
            assert db.execute(f"UPDATE {table} SET user_id = user_id WHERE user_id = %s", (owner,)).rowcount == 0
            assert db.execute(f"DELETE FROM {table} WHERE user_id = %s", (owner,)).rowcount == 0
    with signed_in(owner) as db:
        assert [count(db, table, owner) for table in TABLES] == [1, 1, 1]


@pytest.mark.parametrize(
    "statement",
    [
        "INSERT INTO decisions (user_id, id, data) VALUES (%(owner)s, 'x', '{}')",
        "INSERT INTO files (user_id, name, currency, csv, check_result) VALUES (%(owner)s, 'b', 'PKR', 'x', '{}')",
        "UPDATE stores SET current_file = %(file)s WHERE user_id = %(other)s",
    ],
)
def test_other_user_cannot_write_into_an_account(people: tuple, statement: str) -> None:
    owner, other, file_id = people
    with pytest.raises(psycopg.errors.DatabaseError):
        with signed_in(other) as db:
            db.execute(statement, {"owner": owner, "other": other, "file": file_id})


@pytest.mark.parametrize("table", ["users", "sessions"])
def test_passwords_and_sessions_cannot_be_read(people: tuple, table: str) -> None:
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        with signed_in(people[0]) as db:
            db.execute(f"SELECT * FROM {table}")


def test_session_works_until_it_is_ended(people: tuple) -> None:
    token = uuid.uuid4().bytes
    with signed_in(None) as db:
        db.execute("SELECT start_session(%s, %s, now() + interval '1 hour')", (people[0], token))
        assert str(db.execute("SELECT session_owner(%s)", (token,)).fetchone()[0]) == people[0]
        db.execute("SELECT end_session(%s)", (token,))
        assert db.execute("SELECT session_owner(%s)", (token,)).fetchone()[0] is None
