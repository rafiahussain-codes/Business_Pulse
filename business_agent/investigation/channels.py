"""Investigates issues that belong to one sales channel."""

from __future__ import annotations

from typing import Any

import pandas as pd

from business_agent.investigation.issue import investigate_single_issue
from business_agent.investigation.sql_metrics import build_sql_connection
from business_agent.kpi_calculator import (
    CHANNEL_COLUMN_CANDIDATES,
)


def investigate_channel_issue(
    issue: dict[str, Any],
    included_df: pd.DataFrame,
    available_months: list[str],
    store_metrics: dict[str, Any],
) -> dict[str, Any]:
    """Investigate a channel problem using only that channel's orders."""
    column = next((c for c in CHANNEL_COLUMN_CANDIDATES if c in included_df.columns), None)
    name = str(issue.get("affected_entity") or "").strip().lower()
    rows = included_df[included_df[column].astype(str).str.strip().str.lower() == name] if column else included_df
    channel_conn = build_sql_connection(rows if not rows.empty else included_df)
    try:
        return investigate_single_issue(issue, channel_conn, available_months, store_metrics)
    finally:
        channel_conn.close()
