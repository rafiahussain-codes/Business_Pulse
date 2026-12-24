"""The figures shown on the website must match what the agents calculate."""

from __future__ import annotations

import json

from scripts.export_sample_data import OUTPUT_PATH, build_sample


def test_frontend_sample_matches_the_agents() -> None:
    saved = json.loads(OUTPUT_PATH.read_text(encoding="utf-8"))
    assert saved == build_sample(), "Run: python scripts/export_sample_data.py"
