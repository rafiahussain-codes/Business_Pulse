"""Creates the app's database user and tables.

Usage (from the project folder):
    python database/setup.py

Reads DATABASE_ADMIN_URL (used here only) and DATABASE_URL (what the app uses) from .env.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import psycopg
from dotenv import load_dotenv
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict

APP_USER = "selnum_app"
SCHEMA = Path(__file__).with_name("schema.sql")


def set_up(admin_url: str, app_url: str) -> None:
    app = conninfo_to_dict(app_url)
    if app.get("user") != APP_USER or not app.get("password"):
        raise ValueError(f"DATABASE_URL must use the user {APP_USER} and have a password.")

    with psycopg.connect(admin_url) as connection:
        found = connection.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (APP_USER,)).fetchone()
        # A new role has no special rights. Naming them (NOSUPERUSER and so on) would need a
        # superuser, which hosted databases do not give.
        command = sql.SQL("{} ROLE {} LOGIN PASSWORD {}").format(
            sql.SQL("ALTER" if found else "CREATE"), sql.Identifier(APP_USER), sql.Literal(app["password"])
        )
        connection.execute(command)
        # The app user must never be able to skip Row Level Security, itself or through a group.
        powerful = connection.execute(
            "SELECT rolname FROM pg_roles WHERE pg_has_role(%s, oid, 'member') AND (rolsuper OR rolbypassrls)",
            (APP_USER,),
        ).fetchone()
        if powerful:
            raise ValueError(
                f"The user {APP_USER} can bypass Row Level Security. Delete it and run this again."
            )
        connection.execute(SCHEMA.read_text(encoding="utf-8"))


def main() -> int:
    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
    admin_url, app_url = os.environ.get("DATABASE_ADMIN_URL"), os.environ.get("DATABASE_URL")
    if not admin_url or not app_url:
        print("Add DATABASE_ADMIN_URL and DATABASE_URL to .env first. See database/README.md.")
        return 1
    try:
        set_up(admin_url, app_url)
    except (psycopg.Error, ValueError) as exc:
        # The message never holds the connection address or a password.
        print(f"Setup failed: {type(exc).__name__}: {str(exc).splitlines()[0] if isinstance(exc, ValueError) else exc.sqlstate or 'could not connect'}")
        return 1
    print("The database is ready.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
