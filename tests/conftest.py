"""Make tests that return a (name, ok, ...) result actually fail under pytest."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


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
