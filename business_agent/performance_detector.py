"""Module 2: finds performance problems and good news in calculated KPIs.

Each area has its own detector in business_agent/detection. This module runs them,
adds the recent-months comparison, and ranks the result.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import pandas as pd

from business_agent.detection.categories import detect_category_performance
from business_agent.detection.channels import detect_channel_performance
from business_agent.detection.charts import generate_performance_charts
from business_agent.detection.common import (
    SEVERITY_ORDER,
    compute_store_baselines,
    merge_thresholds,
    record_skipped_check,
    resolve_currency,
    select_complete_months,
)
from business_agent.detection.issues import IssueBuilder, filter_conflicting_good_news
from business_agent.detection.monthly import detect_monthly_performance
from business_agent.detection.overall import detect_overall_performance
from business_agent.detection.products import detect_product_performance
from business_agent.kpi_calculator import calculate_line_metrics, filter_included_rows
from business_agent.recent_performance import (
    add_recent_issues,
    analyze_recent_performance,
    focus_on_current_problems,
)
from config import DEFAULT_VISUALIZATIONS_DIR

logger = logging.getLogger(__name__)


def detect_performance_issues(
    kpi_result: dict[str, Any],
    *,
    validated_df: pd.DataFrame | None = None,
    thresholds: dict[str, Any] | None = None,
    currency: str | None = None,
    generate_charts: bool = False,
    charts_dir: str | Path = DEFAULT_VISUALIZATIONS_DIR,
) -> dict[str, Any]:
    """Run store-agnostic Module 2 Performance Detection on verified Module 1 KPIs."""
    cfg = merge_thresholds(thresholds)
    cur = resolve_currency(kpi_result if isinstance(kpi_result, dict) else {}, currency)

    if not isinstance(kpi_result, dict) or kpi_result.get("status") != "success":
        err_msg = "Cannot run performance detection: Module 1 KPI result is missing or failed."
        return {
            "status": "error",
            "errors": [err_msg] + list(kpi_result.get("errors", []) if isinstance(kpi_result, dict) else []),
            "warnings": [],
            "metadata": {"thresholds_used": cfg, "skipped_checks": [], "currency": cur},
            "skipped_checks": [],
            "store_averages": {},
            "total_issues_detected": 0,
            "issues": [],
            "issues_by_severity": {"Critical": [], "Warning": [], "Informational": []},
            "good_news": [],
            "healthy_indicators": [],
            "overall_performance_summary": {
                "health_status": "Unavailable",
                "summary": err_msg,
            },
            "charts": {},
        }

    meta = kpi_result.get("metadata", {})
    monthly = kpi_result.get("monthly_kpis", [])
    overall = kpi_result.get("overall_kpis", {})
    total_net_rev = float(overall.get("net_revenue", 0.0) or 0.0)
    total_gross_profit = overall.get("gross_profit")
    row_summary = meta.get("row_summary", {})
    included_rows = int(row_summary.get("included_rows", 0))

    warnings: list[str] = []
    skipped_keys: list[str] = []
    skipped_details: list[dict[str, str]] = []

    if included_rows == 0:
        record_skipped_check(
            skipped_keys,
            skipped_details,
            warnings,
            check_key="all_performance_checks",
            missing_input="delivered_orders",
            reason="No delivered orders were found in the file, so performance checks were skipped.",
        )
        return {
            "status": "success",
            "errors": [],
            "warnings": warnings,
            "metadata": {
                "file_name": meta.get("file_name"),
                "reporting_period": meta.get("reporting_period"),
                "months_analyzed": 0,
                "currency": cur,
                "thresholds_used": cfg,
                "skipped_checks": skipped_keys + ["overall_trends", "monthly_trends", "product_checks", "category_checks", "channel_checks"],
            },
            "skipped_checks": skipped_details,
            "store_averages": {},
            "total_issues_detected": 0,
            "issues": [],
            "issues_by_severity": {"Critical": [], "Warning": [], "Informational": []},
            "good_news": [],
            "healthy_indicators": [],
            "overall_performance_summary": {
                "health_status": "Insufficient Data",
                "summary": "No delivered orders were available for performance detection.",
            },
            "charts": {},
        }

    cost_available = bool(meta.get("cost_available", True))
    if not cost_available:
        record_skipped_check(
            skipped_keys,
            skipped_details,
            warnings,
            check_key="profit_and_margin_checks",
            missing_input="unit_cost",
            reason=(
                "The product cost column is missing, so profit and profit margin checks were skipped "
                "without assuming zero cost."
            ),
        )

    order_status_available = not any(
        "order_status column was missing" in str(w).lower()
        for w in kpi_result.get("warnings", [])
    )
    if validated_df is not None and "order_status" not in validated_df.columns:
        order_status_available = False
    if not order_status_available:
        record_skipped_check(
            skipped_keys,
            skipped_details,
            warnings,
            check_key="return_rate_checks",
            missing_input="order_status",
            reason=(
                "The order status column was missing, so return rate checks were skipped "
                "without assuming zero returns."
            ),
        )

    # Line-level enrichment reusing Module 1's calculate_line_metrics
    enriched_all_df: pd.DataFrame | None = None
    enriched_included_df: pd.DataFrame | None = None
    discount_unit = meta.get("discount_unit")
    if validated_df is not None and discount_unit in ("percentage", "fixed_amount"):
        req_line_cols = {"order_id", "order_date", "product_id", "product_name", "category", "quantity", "unit_price", "discount"}
        missing_line_cols = sorted(req_line_cols - set(validated_df.columns))
        if missing_line_cols:
            record_skipped_check(
                skipped_keys,
                skipped_details,
                warnings,
                check_key="product_monthly_trends",
                missing_input=", ".join(missing_line_cols),
                reason=f"Missing column(s) {', '.join(missing_line_cols)}, so product monthly trends and channel discounts were skipped.",
            )
            record_skipped_check(
                skipped_keys,
                skipped_details,
                warnings,
                check_key="category_monthly_trends",
                missing_input=", ".join(missing_line_cols),
                reason=f"Missing column(s) {', '.join(missing_line_cols)}, so category monthly trends were skipped.",
                add_warning=False,
            )
        else:
            enriched_all_df = calculate_line_metrics(
                validated_df, discount_unit=discount_unit, cost_available=cost_available
            )
            included_statuses = row_summary.get("included_statuses", ["Delivered"])
            enriched_included_df = filter_included_rows(enriched_all_df, included_statuses)
    else:
        record_skipped_check(
            skipped_keys,
            skipped_details,
            warnings,
            check_key="product_monthly_trends",
            missing_input="validated_df",
            reason="Line-level order rows were not provided, so per-product month-over-month declines were skipped.",
            add_warning=False,
        )
        record_skipped_check(
            skipped_keys,
            skipped_details,
            warnings,
            check_key="category_monthly_trends",
            missing_input="validated_df",
            reason="Line-level order rows were not provided, so per-category month-over-month declines were skipped.",
            add_warning=False,
        )

    complete_months = select_complete_months(
        monthly, enriched_included_df, cfg, skipped_keys, skipped_details, warnings
    )

    if len(complete_months) < int(cfg["min_months_for_trend"]):
        msg = (
            f"Only {len(complete_months)} complete month(s) of data were found (need at least "
            f"{cfg['min_months_for_trend']} months), so month-to-month trend checks were skipped."
        )
        for ck in ("overall_trends", "monthly_trends"):
            record_skipped_check(
                skipped_keys,
                skipped_details,
                warnings,
                check_key=ck,
                missing_input="multi_month_history",
                reason=msg,
            )

    if len(complete_months) < int(cfg["min_months_for_slow_trend"]):
        record_skipped_check(
            skipped_keys,
            skipped_details,
            warnings,
            check_key="gradual_margin_trend",
            missing_input="three_months_history",
            reason=(
                f"Only {len(complete_months)} complete month(s) available (need {cfg['min_months_for_slow_trend']}+), "
                "so multi-month gradual margin drift checks were skipped."
            ),
            add_warning=False,
        )

    if len(complete_months) < int(cfg["min_months_for_anomaly"]):
        record_skipped_check(
            skipped_keys,
            skipped_details,
            warnings,
            check_key="monthly_anomaly_detection",
            missing_input="four_months_history",
            reason=(
                f"Only {len(complete_months)} complete month(s) available (need {cfg['min_months_for_anomaly']}+), "
                "so unusual monthly swing checks were skipped."
            ),
            add_warning=False,
        )

    store_baselines = compute_store_baselines(
        kpi_result, enriched_all_df, order_status_available=order_status_available
    )

    builder = IssueBuilder(
        total_net_revenue=total_net_rev,
        total_gross_profit=total_gross_profit,
        currency=cur,
    )
    good_news_candidates: list[dict[str, Any]] = []

    detect_overall_performance(
        kpi_result, cfg, builder, good_news_candidates, complete_months=complete_months, currency=cur
    )
    detect_product_performance(
        kpi_result,
        cfg,
        builder,
        good_news_candidates,
        store_baselines=store_baselines,
        complete_months=complete_months,
        enriched_all_df=enriched_all_df,
        enriched_included_df=enriched_included_df,
        order_status_available=order_status_available,
        skipped_keys=skipped_keys,
        skipped_details=skipped_details,
        warnings=warnings,
    )
    detect_category_performance(
        kpi_result,
        cfg,
        builder,
        good_news_candidates,
        store_baselines=store_baselines,
        complete_months=complete_months,
        enriched_included_df=enriched_included_df,
    )
    detect_channel_performance(
        kpi_result,
        cfg,
        builder,
        good_news_candidates,
        store_baselines=store_baselines,
        enriched_all_df=enriched_all_df,
        enriched_included_df=enriched_included_df,
        order_status_available=order_status_available,
        skipped_keys=skipped_keys,
        skipped_details=skipped_details,
        warnings=warnings,
    )
    detect_monthly_performance(
        kpi_result, cfg, builder, good_news_candidates, complete_months=complete_months
    )

    recent = analyze_recent_performance(
        enriched_included_df, [m["month"] for m in complete_months], cost_available=cost_available
    )
    if recent is not None:
        margin_reported = add_recent_issues(recent, builder, cfg)
        focus_on_current_problems(builder, recent["recent_months"], margin_reported)

    # Express every amount per month so problems can be compared with each other.
    for issue in builder.issues:
        impact = issue["money_impact"]
        entity = str(issue["affected_entity"] or "")
        already_monthly = (
            entity.startswith("Last ") or "->" in entity or issue["business_area"] == "monthly"
        ) and issue["issue_name"] != "Gradual Profit Margin Decline"
        issue["money_impact_per_month"] = (
            None if impact is None else round(impact if already_monthly else impact / max(1, len(monthly)), 2)
        )
        issue.setdefault("is_past", False)

    # Sort issues by severity (Critical -> Warning -> Informational), then money at risk descending.
    paired = sorted(
        zip(builder.issues, builder.issue_tags),
        key=lambda pair: (
            SEVERITY_ORDER.get(pair[0]["severity"], 99),
            -(float(pair[0]["money_impact"]) if pair[0].get("money_impact") is not None else 0.0),
            pair[0]["issue_id"],
        ),
    )
    sorted_issues = [p[0] for p in paired]
    sorted_tags = [p[1] for p in paired]

    # Requirement 7: Filter out any Good News that conflicts with detected issues
    good_news = filter_conflicting_good_news(good_news_candidates, sorted_tags)

    issues_by_severity: dict[str, list[dict[str, Any]]] = {
        "Critical": [i for i in sorted_issues if i["severity"] == "Critical"],
        "Warning": [i for i in sorted_issues if i["severity"] == "Warning"],
        "Informational": [i for i in sorted_issues if i["severity"] == "Informational"],
    }

    crit_n = len(issues_by_severity["Critical"])
    warn_n = len(issues_by_severity["Warning"])
    info_n = len(issues_by_severity["Informational"])

    if crit_n > 0:
        health_status = "Critical"
        summary_text = (
            f"Found {crit_n} critical issue(s), {warn_n} warning(s), and "
            f"{info_n} small informational note(s) ({len(good_news)} good news item(s))."
        )
    elif warn_n > 0:
        health_status = "Needs Attention"
        summary_text = (
            f"No critical issues found. There are {warn_n} warning(s) and "
            f"{info_n} informational note(s) ({len(good_news)} good news item(s))."
        )
    else:
        health_status = "Healthy"
        summary_text = (
            f"Store performance is healthy with zero critical or warning issues "
            f"({len(good_news)} good news item(s))."
        )

    report: dict[str, Any] = {
        "status": "success",
        "errors": [],
        "warnings": warnings,
        "metadata": {
            "file_name": meta.get("file_name"),
            "reporting_period": meta.get("reporting_period"),
            "months_analyzed": len(complete_months),
            "total_months_in_file": len(monthly),
            "cost_available": cost_available,
            "order_status_available": order_status_available,
            "currency": cur,
            "thresholds_used": cfg,
            "skipped_checks": skipped_keys,
        },
        "skipped_checks": skipped_details,
        "store_averages": store_baselines,
        "recent_performance": recent,
        "total_issues_detected": len(sorted_issues),
        "issues": sorted_issues,
        "issues_by_severity": issues_by_severity,
        "good_news": good_news,
        "healthy_indicators": good_news,
        "overall_performance_summary": {
            "health_status": health_status,
            "critical_count": crit_n,
            "warning_count": warn_n,
            "informational_count": info_n,
            "good_news_count": len(good_news),
            "summary": summary_text,
        },
        "charts": {},
    }

    if generate_charts:
        stem = Path(meta.get("file_name") or "dataset").stem
        report["charts"] = generate_performance_charts(
            kpi_result, report, output_dir=charts_dir, file_prefix=stem
        )

    logger.info(
        "Performance detection completed for '%s': status=%s (%d critical, %d warning, %d info, %d good_news).",
        meta.get("file_name"),
        health_status,
        crit_n,
        warn_n,
        info_n,
        len(good_news),
    )
    return report
