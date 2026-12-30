"""The file Vercel starts from: it must offer the app and write only to /tmp there."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def test_entry_point_writes_to_tmp_on_vercel() -> None:
    code = (
        "import json, os, app, config\n"
        "print(json.dumps([app.app.title, config.DEFAULT_REPORTS_DIR.as_posix(), os.environ['MPLCONFIGDIR']]))"
    )
    env = {k: v for k, v in os.environ.items() if k not in ("BUSINESSPULSE_REPORTS_DIR", "MPLCONFIGDIR")}
    env["VERCEL"] = "1"
    done = subprocess.run(
        [sys.executable, "-c", code], cwd=PROJECT_ROOT, env=env, capture_output=True, text=True, check=True
    )
    title, reports, plots = json.loads(done.stdout.strip().splitlines()[-1])
    assert title == "Selnum API"
    assert reports.endswith("/tmp/reports") and plots == "/tmp/matplotlib"
