"""Shared test setup: isolated reports folder, and tests that return a result tuple really fail."""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

# Keep test output out of the project. Must be set before config is imported.
_REPORTS_DIR = tempfile.TemporaryDirectory(prefix="businesspulse_tests_", ignore_cleanup_errors=True)
os.environ["BUSINESSPULSE_REPORTS_DIR"] = _REPORTS_DIR.name
# Tests never call the live model, even when .env holds a key.
os.environ["BUSINESSPULSE_ASK_AI"] = "off"
# Nor do they send real email.
os.environ["BUSINESSPULSE_EMAIL"] = ""
os.environ["SMTP_HOST"] = ""
# No test touches the real database. The database tests name the test one themselves.
os.environ["DATABASE_URL"] = ""

# Route tests keep files in that folder, not in PostgreSQL, and need no sign-in.
# tests/test_database_storage.py takes this away to test the real thing.
from backend.app import app, get_store  # noqa: E402
from tests.folder_store import from_header  # noqa: E402

app.dependency_overrides[get_store] = from_header


@pytest.hookimpl(tryfirst=True)
def pytest_pyfunc_call(pyfuncitem: pytest.Function) -> bool:
    args = {name: pyfuncitem.funcargs[name] for name in pyfuncitem._fixtureinfo.argnames}
    result = pyfuncitem.obj(**args)
    if isinstance(result, tuple):
        flags = [value for value in result if isinstance(value, bool)]
        assert flags and all(flags), f"Test reported failure: {result}"
    elif isinstance(result, bool):
        assert result
    return True


@pytest.fixture(scope="session", autouse=True)
def agent1_reports() -> None:
    """Create the Agent 1 reports that integration tests read from the reports folder."""
    from config import TEST_DATASETS_DIR
    from data_agent.agent import run_data_agent

    for name in ("noor_threads_sales", "agent_perfect_valid", "agent_aliases_valid"):
        run_data_agent(TEST_DATASETS_DIR / f"{name}.csv")
