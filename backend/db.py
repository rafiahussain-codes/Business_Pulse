"""Connections to PostgreSQL as the limited app user, so Row Level Security applies."""

from __future__ import annotations

import os
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager

import psycopg
from dotenv import load_dotenv

from config import BASE_DIR

# Opening a connection to a far-away database takes most of a second, so finished ones are used
# again. They are dropped after a minute: a hosted database closes quiet connections itself.
_IDLE_SECONDS = 60
_KEPT = 5
_idle: dict[str, list[tuple[float, psycopg.Connection]]] = {}
_lock = threading.Lock()


class DatabaseUnavailable(RuntimeError):
    """The database is not set up or cannot be reached."""


def _alive(connection: psycopg.Connection) -> bool:
    """On Vercel a paused copy can wake with a connection the database has closed."""
    if not os.environ.get("VERCEL"):
        return True
    try:
        connection.execute("SELECT 1")
        connection.rollback()
        return True
    except psycopg.OperationalError:
        return False


def _take(url: str) -> psycopg.Connection:
    while True:
        with _lock:
            waiting = _idle.get(url)
            if not waiting:
                break
            since, connection = waiting.pop()
        if time.monotonic() - since < _IDLE_SECONDS and not connection.closed and _alive(connection):
            return connection
        connection.close()
    return psycopg.connect(url, connect_timeout=15)


def _give_back(url: str, connection: psycopg.Connection) -> None:
    if not connection.closed and not connection.broken:
        with _lock:
            waiting = _idle.setdefault(url, [])
            if len(waiting) < _KEPT:
                waiting.append((time.monotonic(), connection))
                return
    connection.close()


@contextmanager
def connect(user_id: str | None = None) -> Iterator[psycopg.Connection]:
    """One transaction, for one signed-in user or nobody. Saved unless an error leaves the block.

    DATABASE_ADMIN_URL is never read here: it can skip the security rules.
    """
    load_dotenv(BASE_DIR / ".env", override=False)
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise DatabaseUnavailable("DATABASE_URL is not set.")
    try:
        connection = _take(url)
        try:
            if user_id:
                # true: forgotten when the transaction ends, so the next user of this
                # connection does not get it.
                connection.execute("SELECT set_config('app.user_id', %s, true)", (user_id,))
            yield connection
            connection.commit()
        except BaseException:
            if not connection.closed:
                connection.rollback()
            raise
        finally:
            _give_back(url, connection)
    except psycopg.OperationalError as exc:
        # The driver's message can hold the server address, so it is not passed on.
        raise DatabaseUnavailable("The database cannot be reached.") from exc
