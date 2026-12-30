"""Runs both agents on one uploaded file."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pandas as pd

from business_agent import calculate_kpis, load_validated_inputs
from business_agent.agent import analyze_dataset
from data_agent.agent import run_data_agent

logger = logging.getLogger(__name__)


@dataclass
class Analysis:
    """What the agents found. `kpis` is None when the file could not be analysed."""

    check: dict[str, Any]
    currency: str
    rows: pd.DataFrame | None = None
    kpis: dict[str, Any] | None = None
    detection: dict[str, Any] = field(default_factory=dict)
    investigation: dict[str, Any] = field(default_factory=dict)
    recommendations: dict[str, Any] = field(default_factory=dict)
    no_delivered_orders: bool = False

    @property
    def has_cost(self) -> bool:
        return bool(self.kpis and self.kpis["metadata"]["cost_available"])

    @property
    def recent(self) -> dict[str, Any] | None:
        return self.detection.get("recent_performance")


def _can_analyse(check: dict[str, Any]) -> bool:
    readiness = check["analysis_readiness"]
    if readiness == "ready":
        return check["final_quality_check_passed"] is True
    return readiness == "partial" and "revenue_analysis" in check["allowed_analyses"]


def analyse_file(
    csv_path: Path, folder: Path, *, currency: str, exclude_faulty_rows: bool = False
) -> Analysis:
    check = run_data_agent(csv_path, reports_dir=folder, exclude_faulty_rows=exclude_faulty_rows)
    result = Analysis(check=check, currency=currency)
    if not _can_analyse(check):
        return result

    rows, metadata = load_validated_inputs(check)
    kpis = calculate_kpis(rows, metadata)
    if kpis["status"] != "success":
        logger.warning("Results could not be calculated: %s", kpis.get("errors"))
        return result
    if kpis["overall_kpis"]["total_orders"] == 0:
        result.no_delivered_orders = True
        return result

    # Decisions belong to the workspace and are checked separately, so none are read here.
    found = analyze_dataset(
        rows, metadata, kpis, currency=currency, decisions_store_path=folder / "no-decisions.json"
    )
    result.rows, result.kpis = rows, kpis
    result.detection = found["detection_report"]
    result.investigation = found["investigation_report"]
    result.recommendations = found["recommendation_report"]
    return result


def focus_months(analysis: Analysis) -> list[str]:
    """The months that stand for 'today': the recent ones, or all complete ones in a small file."""
    if analysis.recent:
        return analysis.recent["recent_months"]
    complete = analysis.detection["metadata"]["months_analyzed"]
    return [row["month"] for row in analysis.kpis["monthly_kpis"][:complete]]


def load_rows(record: dict[str, Any]) -> tuple[pd.DataFrame, dict[str, Any]]:
    """The cleaned rows of an earlier upload, for new calculations."""
    if "loadRows" in record:
        return record["loadRows"]()
    return load_validated_inputs(record["checkPath"])


def month_rows(rows: pd.DataFrame, months: list[str]) -> pd.DataFrame:
    return rows[rows["order_date"].astype(str).str[:7].isin(months)].copy()

