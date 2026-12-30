"""Where Vercel finds the backend. On a computer or Render, run backend.app:app instead."""

import os

if os.environ.get("VERCEL"):
    # Only /tmp can be written to there. Set before anything reads these.
    os.environ.setdefault("BUSINESSPULSE_REPORTS_DIR", "/tmp/reports")
    os.environ.setdefault("MPLCONFIGDIR", "/tmp/matplotlib")

from backend.app import app  # noqa: E402

__all__ = ["app"]
