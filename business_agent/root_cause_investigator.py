"""Module 3: investigates the causes of problems found by Module 2.

Only detected problems are investigated. Results separate confirmed facts from possible
causes, and say so when the data is not enough. The steps are in business_agent/investigation.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import pandas as pd

from business_agent.investigation.channels import investigate_channel_issue
from business_agent.investigation.charts import generate_investigation_charts
from business_agent.investigation.issue import investigate_single_issue
from business_agent.investigation.recent_change import investigate_recent_change
from business_agent.investigation.sql_metrics import (
    build_sql_connection,
    sql_period_metrics,
)
from business_agent.kpi_calculator import (
    calculate_line_metrics,
    filter_included_rows,
    validate_kpi_inputs,
)
from config import DEFAULT_VISUALIZATIONS_DIR

logger = logging.getLogger(__name__)


def investigate_root_causes(
    validated_df: pd.DataFrame,
    kpi_result: dict[str, Any],
    detection_report: dict[str, Any],
    *,
    include_informational: bool = False,
    generate_charts: bool = False,
    charts_dir: str | Path = DEFAULT_VISUALIZATIONS_DIR,
) -> dict[str, Any]:
    """Investigate performance problems detected by Module 2 using SQL and Pandas.

    Only investigates issues actually detected by Module 2 (never invents new
    problems). Returns structured evidence, segment contributions, factor
    changes, confidence levels, and limitations.
    """
    errors: list[str] = []

    if not isinstance(kpi_result, dict) or kpi_result.get("status") != "success":
        errors.append("Module 1 KPI result is missing or failed.")
    if not isinstance(detection_report, dict) or detection_report.get("status") != "success":
        errors.append("Module 2 detection report is missing or failed.")

    meta_dict = kpi_result.get("metadata", {}) if isinstance(kpi_result, dict) else {}
    discount_unit = meta_dict.get("discount_unit")
    # Validate the DataFrame strictly using Module 1's validator (never invent missing/invalid values).
    if isinstance(validated_df, pd.DataFrame) and not errors:
        val_errors, _, _, _ = validate_kpi_inputs(
            validated_df,
            {
                "analysis_readiness": "ready",
                "discount_unit": discount_unit,
            },
        )
        errors.extend(val_errors)
    elif not isinstance(validated_df, pd.DataFrame):
        errors.append("validated_df must be a pandas DataFrame.")

    if errors:
        logger.error("Root-cause investigation blocked: %s", errors)
        return {
            "status": "error",
            "errors": errors,
            "warnings": [],
            "metadata": {
                "file_name": meta_dict.get("file_name"),
                "issues_received": 0,
                "issues_investigated": 0,
            },
            "investigations": [],
            "overall_investigation_summary": {
                "total_investigated": 0,
                "by_confidence": {},
                "summary": "Root-cause investigation could not run due to invalid or missing inputs.",
            },
            "charts": {},
        }

    all_issues = detection_report.get("issues", [])
    target_severities = {"Critical", "Warning", "Informational"} if include_informational else {"Critical", "Warning"}
    issues_to_investigate = [i for i in all_issues if i.get("severity") in target_severities]

    if not issues_to_investigate:
        return {
            "status": "success",
            "errors": [],
            "warnings": [],
            "metadata": {
                "file_name": meta_dict.get("file_name"),
                "discount_unit": discount_unit,
                "reporting_period": meta_dict.get("reporting_period"),
                "issues_received": len(all_issues),
                "issues_investigated": 0,
            },
            "investigations": [],
            "overall_investigation_summary": {
                "total_investigated": 0,
                "by_confidence": {"High": 0, "Medium": 0, "Low": 0, "Insufficient": 0},
                "summary": "No actionable performance problems were detected by Module 2; no root-cause investigation required.",
            },
            "charts": {},
        }

    cost_available = meta_dict.get("cost_available", "unit_cost" in validated_df.columns)
    enriched = calculate_line_metrics(validated_df, discount_unit=discount_unit, cost_available=cost_available)
    included_statuses = meta_dict.get("row_summary", {}).get("included_statuses", ["Delivered"])
    included_df = filter_included_rows(enriched, included_statuses)
    available_months = sorted(included_df["order_month"].unique().tolist())

    recent = detection_report.get("recent_performance")
    conn = build_sql_connection(included_df)
    store_metrics = sql_period_metrics(conn)
    try:
        investigations = [
            investigate_channel_issue(issue, included_df, available_months, store_metrics)
            if str(issue.get("business_area")).lower() == "channel"
            else investigate_recent_change(issue, recent, included_df)
            if recent and str(issue.get("affected_entity") or "").startswith("Last ")
            else investigate_single_issue(issue, conn, available_months, store_metrics)
            for issue in issues_to_investigate
        ]

        charts: dict[str, str] = {}
        if generate_charts:
            stem = Path(meta_dict.get("file_name") or "dataset").stem
            charts = generate_investigation_charts(
                conn,
                investigations,
                available_months,
                output_dir=charts_dir,
                file_prefix=stem,
            )
    finally:
        conn.close()

    by_confidence = {
        lvl: sum(1 for inv in investigations if inv["confidence_level"] == lvl)
        for lvl in ("High", "Medium", "Low", "Insufficient")
    }

    summary_text = (
        f"Investigated {len(investigations)} detected problem(s): "
        f"{by_confidence['High']} High confidence, {by_confidence['Medium']} Medium, "
        f"{by_confidence['Low']} Low, {by_confidence['Insufficient']} Insufficient data."
    )

    logger.info(
        "Root-cause investigation completed for '%s': %s",
        meta_dict.get("file_name"),
        summary_text,
    )

    return {
        "status": "success",
        "errors": [],
        "warnings": list(detection_report.get("warnings", [])),
        "metadata": {
            "file_name": meta_dict.get("file_name"),
            "discount_unit": discount_unit,
            "reporting_period": meta_dict.get("reporting_period"),
            "issues_received": len(all_issues),
            "issues_investigated": len(investigations),
        },
        "investigations": investigations,
        "overall_investigation_summary": {
            "total_investigated": len(investigations),
            "by_confidence": by_confidence,
            "summary": summary_text,
        },
        "charts": charts,
    }
