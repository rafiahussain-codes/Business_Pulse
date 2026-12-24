"""Module 2: Performance Detection Module for BusinessPulse Analytics (Agent 2).

Store-agnostic performance detection for any small or medium e-commerce sales
dataset. Uses editable default limits from config.py, compares products and
channels against the store's own averages, evaluates severity from money at
risk relative to store revenue or profit, guards against small sample sizes and
incomplete trailing months, skips checks cleanly when columns or history are
missing, filters out conflicting positive notes, and formats explanations in
plain business English with the selected currency.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from business_agent.kpi_calculator import calculate_line_metrics, filter_included_rows
from business_agent.recent_performance import (
    add_recent_issues,
    analyze_recent_performance,
    focus_on_current_problems,
)
from config import (
    DEFAULT_CURRENCY,
    DEFAULT_REPORTS_DIR,
    PERFORMANCE_DETECTION_SETTINGS,
)

logger = logging.getLogger(__name__)

DEFAULT_VISUALIZATIONS_DIR: Path = DEFAULT_REPORTS_DIR / "visualizations"

# Backwards-compatible alias referencing the single editable settings dict in config.py
DEFAULT_DETECTION_THRESHOLDS: dict[str, Any] = PERFORMANCE_DETECTION_SETTINGS

CHANNEL_COLUMN_CANDIDATES: tuple[str, ...] = ("sales_channel", "channel", "platform")

SEVERITY_ORDER: dict[str, int] = {
    "Critical": 0,
    "Warning": 1,
    "Informational": 2,
}


# ---------------------------------------------------------------------------
# Safe Numeric, Formatting & Threshold Helpers
# ---------------------------------------------------------------------------
def _safe_pct_change(current: float | None, previous: float | None) -> float | None:
    """Compute percentage change ((current - previous) / abs(previous)) * 100 safely."""
    if current is None or previous is None:
        return None
    if previous == 0 or not np.isfinite(current) or not np.isfinite(previous):
        return None
    return round(float(((current - previous) / abs(previous)) * 100.0), 2)


def _safe_rate_pct(part: float | None, whole: float | None) -> float | None:
    """Compute (part / whole) * 100 safely."""
    if part is None or whole is None or whole == 0:
        return None
    if not np.isfinite(part) or not np.isfinite(whole):
        return None
    return round(float((part / whole) * 100.0), 2)


def _fmt_money(amount: float | None, currency: str) -> str:
    if amount is None or not np.isfinite(amount):
        return "Not available"
    return f"{amount:,.2f} {currency}"


def _merge_thresholds(custom: dict[str, Any] | None) -> dict[str, Any]:
    merged = dict(PERFORMANCE_DETECTION_SETTINGS)
    if custom:
        merged.update(custom)
    return merged


def _resolve_currency(kpi_result: dict[str, Any], currency: str | None) -> str:
    if currency and str(currency).strip():
        return str(currency).strip()
    meta_cur = kpi_result.get("metadata", {}).get("currency")
    if meta_cur and str(meta_cur).strip():
        return str(meta_cur).strip()
    return DEFAULT_CURRENCY


def _robust_zscores(values: list[float]) -> list[float]:
    """Compute robust modified z-scores using median and MAD."""
    arr = np.asarray(values, dtype=np.float64)
    if arr.size == 0:
        return []
    median = float(np.median(arr))
    abs_dev = np.abs(arr - median)
    mad = float(np.median(abs_dev))
    if mad == 0.0:
        std = float(np.std(arr))
        if std == 0.0:
            return [0.0] * len(values)
        return [float((v - median) / std) for v in arr]
    return [float(0.6745 * (v - median) / mad) for v in arr]


def _record_skipped_check(
    skipped_keys: list[str],
    skipped_details: list[dict[str, str]],
    warnings: list[str],
    *,
    check_key: str,
    missing_input: str,
    reason: str,
    add_warning: bool = True,
) -> None:
    if check_key not in skipped_keys:
        skipped_keys.append(check_key)
    entry = {"check": check_key, "missing_input": missing_input, "reason": reason}
    if entry not in skipped_details:
        skipped_details.append(entry)
    if add_warning and reason not in warnings:
        warnings.append(reason)


def _select_complete_months(
    monthly: list[dict[str, Any]],
    enriched_included_df: pd.DataFrame | None,
    thresholds: dict[str, Any],
    skipped_keys: list[str],
    skipped_details: list[dict[str, str]],
    warnings: list[str],
) -> list[dict[str, Any]]:
    """Exclude an incomplete trailing month when >= 3 months exist and earlier months ran full."""
    if len(monthly) < 3 or enriched_included_df is None or enriched_included_df.empty:
        return monthly
    if "order_date_dt" not in enriched_included_df.columns or "order_month" not in enriched_included_df.columns:
        return monthly

    max_days = (
        enriched_included_df.groupby("order_month")["order_date_dt"]
        .apply(lambda s: int(s.dt.day.max()))
        .to_dict()
    )
    prior_days = [max_days[m["month"]] for m in monthly[:-1] if m["month"] in max_days]
    last_month = monthly[-1]["month"]
    last_day = max_days.get(last_month)

    if (
        prior_days
        and last_day is not None
        and float(np.median(prior_days)) >= float(thresholds["min_prior_month_max_day"])
        and last_day <= int(thresholds["incomplete_month_max_day"])
    ):
        _record_skipped_check(
            skipped_keys,
            skipped_details,
            warnings,
            check_key="incomplete_latest_month",
            missing_input="full_month_data",
            reason=(
                f"Month {last_month} only has orders up to day {last_day}, so it was excluded "
                f"from period trend checks and compared using the latest complete month ({monthly[-2]['month']})."
            ),
        )
        return monthly[:-1]
    return monthly


# ---------------------------------------------------------------------------
# Severity & Conflict-Free Collectors
# ---------------------------------------------------------------------------
def _assign_severity_by_impact(
    candidate_severity: str,
    *,
    money_impact: float | None,
    total_net_revenue: float,
    total_gross_profit: float | None,
    thresholds: dict[str, Any],
    entity_revenue_share_pct: float | None = None,
) -> tuple[str, str | None]:
    """Assign Critical/Warning/Informational based on money at risk vs store revenue/profit."""
    if (
        entity_revenue_share_pct is not None
        and entity_revenue_share_pct < float(thresholds["very_small_item_revenue_share_pct"])
    ):
        return (
            "Informational",
            f"Marked Informational because this item is only {entity_revenue_share_pct:.2f}% of store sales.",
        )

    impact_abs = abs(float(money_impact)) if money_impact is not None and np.isfinite(money_impact) else 0.0
    if total_net_revenue <= 0:
        return ("Informational", "Marked Informational because store net revenue is zero.")

    rev_risk_pct = _safe_rate_pct(impact_abs, total_net_revenue) or 0.0
    profit_abs = (
        abs(float(total_gross_profit))
        if total_gross_profit is not None and float(total_gross_profit) != 0.0
        else None
    )
    profit_risk_pct = _safe_rate_pct(impact_abs, profit_abs) if profit_abs is not None else None

    is_small_item = (
        entity_revenue_share_pct is not None
        and entity_revenue_share_pct < float(thresholds["product_critical_min_revenue_share_pct"])
    )

    crit_hit = (
        rev_risk_pct >= float(thresholds["critical_risk_share_of_revenue_pct"])
        or (
            profit_risk_pct is not None
            and profit_risk_pct >= float(thresholds["critical_risk_share_of_profit_pct"])
        )
    )
    warn_hit = (
        rev_risk_pct >= float(thresholds["warning_risk_share_of_revenue_pct"])
        or (
            profit_risk_pct is not None
            and profit_risk_pct >= float(thresholds["warning_risk_share_of_profit_pct"])
        )
    )

    if candidate_severity == "Informational":
        return "Informational", None

    if not warn_hit:
        return (
            "Informational",
            f"Marked Informational because money at risk ({rev_risk_pct:.2f}% of revenue) is very small.",
        )

    if candidate_severity == "Critical" and crit_hit and not is_small_item:
        return "Critical", None

    if is_small_item and candidate_severity == "Critical":
        return (
            "Warning",
            f"Not marked Critical because this item is {entity_revenue_share_pct:.2f}% (< {thresholds['product_critical_min_revenue_share_pct']:.0f}%) of store sales.",
        )

    return "Warning", None


class _IssueBuilder:
    """Sequential issue ID generator and collector with conflict tags."""

    def __init__(
        self,
        *,
        total_net_revenue: float = 0.0,
        total_gross_profit: float | None = None,
        currency: str = DEFAULT_CURRENCY,
    ) -> None:
        self.total_net_revenue = float(total_net_revenue)
        self.total_gross_profit = total_gross_profit
        self.currency = currency
        self.issues: list[dict[str, Any]] = []
        self.issue_tags: list[set[str]] = []

    def add_impact_issue(
        self,
        *,
        issue_name: str,
        business_area: str,
        affected_entity: str | None,
        current_value: float | int | None,
        previous_value: float | int | None,
        percentage_change: float | None,
        detection_rule: str,
        candidate_severity: str,
        explanation: str,
        money_impact: float | None,
        thresholds: dict[str, Any],
        entity_revenue_share_pct: float | None = None,
        conflict_tags: set[str] | None = None,
        severity_base: tuple[float, float | None] | None = None,
    ) -> None:
        final_sev, note = _assign_severity_by_impact(
            candidate_severity,
            money_impact=money_impact,
            total_net_revenue=severity_base[0] if severity_base else self.total_net_revenue,
            total_gross_profit=severity_base[1] if severity_base else self.total_gross_profit,
            thresholds=thresholds,
            entity_revenue_share_pct=entity_revenue_share_pct,
        )
        full_explanation = f"{explanation} ({note})" if note else explanation
        impact_val = (
            round(abs(float(money_impact)), 2)
            if money_impact is not None and np.isfinite(money_impact)
            else None
        )
        impact_rev_pct = (
            _safe_rate_pct(impact_val, self.total_net_revenue)
            if impact_val is not None and self.total_net_revenue > 0
            else None
        )
        profit_abs = (
            abs(float(self.total_gross_profit))
            if self.total_gross_profit is not None and float(self.total_gross_profit) != 0.0
            else None
        )
        impact_prof_pct = (
            _safe_rate_pct(impact_val, profit_abs)
            if impact_val is not None and profit_abs is not None
            else None
        )
        issue_id = f"PERF-{len(self.issues) + 1:03d}"
        self.issues.append(
            {
                "issue_id": issue_id,
                "issue_name": issue_name,
                "business_area": business_area,
                "affected_entity": affected_entity,
                "current_value": current_value,
                "previous_value": previous_value,
                "percentage_change": percentage_change,
                "money_impact": impact_val,
                "money_impact_pct_of_revenue": impact_rev_pct,
                "money_impact_pct_of_profit": impact_prof_pct,
                "currency": self.currency,
                "detection_rule": detection_rule,
                "severity": final_sev,
                "explanation": full_explanation,
            }
        )
        self.issue_tags.append(set(conflict_tags or set()))


def _add_good_news_candidate(
    candidates: list[dict[str, Any]],
    *,
    business_area: str,
    indicator: str,
    value: float | int | None,
    detail: str,
    conflict_tags: set[str],
) -> None:
    candidates.append(
        {
            "business_area": business_area,
            "indicator": indicator,
            "value": value,
            "detail": detail,
            "_conflict_tags": set(conflict_tags),
        }
    )


def _filter_conflicting_good_news(
    candidates: list[dict[str, Any]],
    issue_tags_list: list[set[str]],
) -> list[dict[str, Any]]:
    """Drop any positive note that conflicts with a detected issue in the same scope."""
    active_tags: set[str] = set()
    for tags in issue_tags_list:
        active_tags.update(tags)

    cleaned: list[dict[str, Any]] = []
    for item in candidates:
        c_tags = item.get("_conflict_tags", set())
        if c_tags & active_tags:
            continue
        cleaned.append(
            {
                "business_area": item["business_area"],
                "indicator": item["indicator"],
                "value": item["value"],
                "detail": item["detail"],
            }
        )
    return cleaned


# ---------------------------------------------------------------------------
# Store Baseline Averages
# ---------------------------------------------------------------------------
def _compute_store_baselines(
    kpi_result: dict[str, Any],
    enriched_all_df: pd.DataFrame | None,
    *,
    order_status_available: bool,
) -> dict[str, float | None]:
    """Calculate the store's own average margin, discount rate, and return rate."""
    overall = kpi_result.get("overall_kpis", {})
    gross_sales = float(overall.get("gross_sales", 0.0) or 0.0)
    total_discounts = float(overall.get("total_discounts", 0.0) or 0.0)
    store_margin_pct = overall.get("profit_margin_pct")
    store_discount_rate_pct = _safe_rate_pct(total_discounts, gross_sales)

    store_return_rate_pct: float | None = None
    if order_status_available:
        if enriched_all_df is not None and not enriched_all_df.empty:
            total_orders = int(enriched_all_df["order_id"].nunique())
            ret_orders = int(
                enriched_all_df.loc[enriched_all_df["order_status_norm"] == "Returned", "order_id"].nunique()
            )
            store_return_rate_pct = _safe_rate_pct(float(ret_orders), float(total_orders))
        else:
            sb = kpi_result.get("status_breakdown", [])
            if sb:
                total_orders = sum(int(r.get("orders", 0) or 0) for r in sb)
                ret_orders = sum(int(r.get("orders", 0) or 0) for r in sb if r.get("status") == "Returned")
                store_return_rate_pct = _safe_rate_pct(float(ret_orders), float(total_orders))

    return {
        "store_margin_pct": float(store_margin_pct) if store_margin_pct is not None else None,
        "store_discount_rate_pct": store_discount_rate_pct,
        "store_return_rate_pct": store_return_rate_pct,
    }


# ---------------------------------------------------------------------------
# Area A: Overall Business Performance Detection
# ---------------------------------------------------------------------------
def detect_overall_performance(
    kpi_result: dict[str, Any],
    thresholds: dict[str, Any],
    builder: _IssueBuilder,
    good_news_candidates: list[dict[str, Any]],
    *,
    complete_months: list[dict[str, Any]] | None = None,
    currency: str | None = None,
) -> None:
    """Detect overall revenue, profit, sudden & slow margin falls, discount rate, and AOV."""
    overall = kpi_result.get("overall_kpis", {})
    months = complete_months if complete_months is not None else kpi_result.get("monthly_kpis", [])
    cur = _resolve_currency(kpi_result, currency or builder.currency)

    net_revenue = float(overall.get("net_revenue", 0.0) or 0.0)
    gross_sales = float(overall.get("gross_sales", 0.0) or 0.0)
    total_discounts = float(overall.get("total_discounts", 0.0) or 0.0)
    gross_profit = overall.get("gross_profit")
    margin = overall.get("profit_margin_pct")
    aov = overall.get("average_order_value")

    # 1. Store-wide negative profit or very low overall profit margin
    if gross_profit is not None and gross_profit < 0:
        builder.add_impact_issue(
            issue_name="Overall Negative Profit",
            business_area="overall",
            affected_entity="overall_business",
            current_value=round(float(gross_profit), 2),
            previous_value=0.0,
            percentage_change=None,
            detection_rule="Overall store profit is below zero",
            candidate_severity="Critical",
            explanation=(
                f"The store lost money overall: gross profit was {_fmt_money(float(gross_profit), cur)} "
                f"on net revenue of {_fmt_money(net_revenue, cur)}."
            ),
            money_impact=abs(float(gross_profit)),
            thresholds=thresholds,
            conflict_tags={"overall_profit", "overall_margin"},
        )
    elif margin is not None:
        if margin < float(thresholds["low_overall_margin_pct"]):
            gap_money = ((float(thresholds["low_overall_margin_pct"]) - margin) / 100.0) * net_revenue
            builder.add_impact_issue(
                issue_name="Low Overall Profit Margin",
                business_area="overall",
                affected_entity="overall_business",
                current_value=margin,
                previous_value=None,
                percentage_change=None,
                detection_rule=f"Store profit margin below {thresholds['low_overall_margin_pct']:.1f}%",
                candidate_severity="Warning",
                explanation=(
                    f"Overall store profit margin is {margin:.2f}%, below the "
                    f"{thresholds['low_overall_margin_pct']:.1f}% minimum target "
                    f"(profit gap: {_fmt_money(gap_money, cur)})."
                ),
                money_impact=gap_money,
                thresholds=thresholds,
                conflict_tags={"overall_margin", "overall_profit"},
            )
        else:
            _add_good_news_candidate(
                good_news_candidates,
                business_area="overall",
                indicator="Healthy Overall Profit Margin",
                value=margin,
                detail=(
                    f"Overall store profit margin is {margin:.2f}% "
                    f"(above {thresholds['low_overall_margin_pct']:.1f}%)."
                ),
                conflict_tags={"overall_margin", "overall_profit"},
            )

    # 2. Optional absolute AOV floor
    low_aov_abs = thresholds.get("low_aov_absolute")
    if low_aov_abs is not None and aov is not None and aov < float(low_aov_abs):
        orders = int(overall.get("total_orders", 0) or 0)
        builder.add_impact_issue(
            issue_name="Low Average Order Value",
            business_area="overall",
            affected_entity="overall_business",
            current_value=aov,
            previous_value=float(low_aov_abs),
            percentage_change=None,
            detection_rule=f"Average order value below {_fmt_money(float(low_aov_abs), cur)}",
            candidate_severity="Warning",
            explanation=(
                f"Average order value is {_fmt_money(aov, cur)}, below the target floor of "
                f"{_fmt_money(float(low_aov_abs), cur)}."
            ),
            money_impact=(float(low_aov_abs) - aov) * orders,
            thresholds=thresholds,
            conflict_tags={"overall_revenue"},
        )

    # 3. Latest complete period vs earlier periods (revenue, profit, sudden & slow margin falls)
    profit_declining = False
    if len(months) >= int(thresholds["min_months_for_trend"]):
        prev_m = months[-2]
        curr_m = months[-1]
        period_label = f"{prev_m['month']} -> {curr_m['month']}"

        # Revenue change (latest complete vs previous complete)
        rev_change = _safe_pct_change(curr_m["net_revenue"], prev_m["net_revenue"])
        rev_diff = abs(float(curr_m["net_revenue"]) - float(prev_m["net_revenue"]))
        if rev_change is not None and rev_diff >= float(thresholds["min_material_amount"]):
            if rev_change < -float(thresholds["revenue_decline_critical_pct"]):
                builder.add_impact_issue(
                    issue_name="Overall Revenue Declining",
                    business_area="overall",
                    affected_entity=period_label,
                    current_value=curr_m["net_revenue"],
                    previous_value=prev_m["net_revenue"],
                    percentage_change=rev_change,
                    detection_rule=f"Latest complete period revenue dropped more than {thresholds['revenue_decline_critical_pct']:.0f}%",
                    candidate_severity="Critical",
                    explanation=(
                        f"Revenue dropped {abs(rev_change):.2f}% in the latest complete month ({period_label}): "
                        f"from {_fmt_money(prev_m['net_revenue'], cur)} to {_fmt_money(curr_m['net_revenue'], cur)}."
                    ),
                    money_impact=rev_diff,
                    thresholds=thresholds,
                    conflict_tags={"overall_revenue", f"month:{curr_m['month']}"},
                )
            elif rev_change < -float(thresholds["revenue_decline_warning_pct"]):
                builder.add_impact_issue(
                    issue_name="Overall Revenue Declining",
                    business_area="overall",
                    affected_entity=period_label,
                    current_value=curr_m["net_revenue"],
                    previous_value=prev_m["net_revenue"],
                    percentage_change=rev_change,
                    detection_rule=f"Latest complete period revenue dropped more than {thresholds['revenue_decline_warning_pct']:.0f}%",
                    candidate_severity="Warning",
                    explanation=(
                        f"Revenue fell {abs(rev_change):.2f}% in the latest complete month ({period_label}): "
                        f"from {_fmt_money(prev_m['net_revenue'], cur)} to {_fmt_money(curr_m['net_revenue'], cur)}."
                    ),
                    money_impact=rev_diff,
                    thresholds=thresholds,
                    conflict_tags={"overall_revenue", f"month:{curr_m['month']}"},
                )
            else:
                _add_good_news_candidate(
                    good_news_candidates,
                    business_area="overall",
                    indicator="Steady or Growing Store Revenue",
                    value=rev_change,
                    detail=(
                        f"Latest complete month revenue changed {rev_change:+.2f}% ({period_label}) "
                        f"to {_fmt_money(curr_m['net_revenue'], cur)}."
                    ),
                    conflict_tags={"overall_revenue", f"month:{curr_m['month']}"},
                )

        # Profit change (latest complete vs previous complete)
        if curr_m.get("gross_profit") is not None and prev_m.get("gross_profit") is not None:
            prof_change = _safe_pct_change(curr_m["gross_profit"], prev_m["gross_profit"])
            prof_diff = abs(float(curr_m["gross_profit"]) - float(prev_m["gross_profit"]))
        else:
            prof_change = None
            prof_diff = 0.0
        if prof_change is not None and prof_diff >= float(thresholds["min_material_amount"]):
            if prof_change < -float(thresholds["profit_decline_warning_pct"]):
                profit_declining = True
                cand_sev = (
                    "Critical"
                    if prof_change < -float(thresholds["profit_decline_critical_pct"])
                    else "Warning"
                )
                builder.add_impact_issue(
                    issue_name="Overall Profit Declining",
                    business_area="overall",
                    affected_entity=period_label,
                    current_value=curr_m["gross_profit"],
                    previous_value=prev_m["gross_profit"],
                    percentage_change=prof_change,
                    detection_rule=f"Latest complete period profit dropped more than {thresholds['profit_decline_warning_pct']:.0f}%",
                    candidate_severity=cand_sev,
                    explanation=(
                        f"Gross profit fell {abs(prof_change):.2f}% in the latest complete month ({period_label}): "
                        f"from {_fmt_money(prev_m['gross_profit'], cur)} to {_fmt_money(curr_m['gross_profit'], cur)}."
                    ),
                    money_impact=prof_diff,
                    thresholds=thresholds,
                    conflict_tags={"overall_profit", f"month:{curr_m['month']}"},
                )

        # Sudden profit margin fall: compare latest complete month against previous complete month
        # AND against the store's own earlier periods baseline
        valid_profit_months = [
            m for m in months
            if m.get("gross_profit") is not None and m.get("profit_margin_pct") is not None and float(m.get("net_revenue", 0.0)) > 0
        ]
        curr_margin = curr_m.get("profit_margin_pct")
        prev_margin = prev_m.get("profit_margin_pct")
        sudden_flagged = False
        if curr_margin is not None and prev_margin is not None:
            margin_delta = round(float(curr_margin) - float(prev_margin), 2)
            margin_money_risk = (abs(margin_delta) / 100.0) * float(curr_m["net_revenue"])
            if margin_delta < -float(thresholds["margin_decline_warning_pts"]):
                sudden_flagged = True
                cand_sev = (
                    "Critical"
                    if margin_delta < -float(thresholds["margin_decline_critical_pts"])
                    else "Warning"
                )
                builder.add_impact_issue(
                    issue_name="Profit Margin Declining",
                    business_area="overall",
                    affected_entity=period_label,
                    current_value=curr_margin,
                    previous_value=prev_margin,
                    percentage_change=margin_delta,
                    detection_rule=f"Latest complete period margin dropped more than {thresholds['margin_decline_warning_pts']:.1f} points",
                    candidate_severity=cand_sev,
                    explanation=(
                        f"Store profit margin dropped {abs(margin_delta):.2f} percentage points in {curr_m['month']} "
                        f"compared with {prev_m['month']} ({prev_margin:.2f}% to {curr_margin:.2f}%), "
                        f"putting {_fmt_money(margin_money_risk, cur)} of monthly profit at risk."
                    ),
                    money_impact=margin_money_risk,
                    thresholds=thresholds,
                    conflict_tags={"overall_margin", f"month:{curr_m['month']}"},
                )

        # Also check latest complete month against ALL earlier periods weighted baseline
        earlier_valid = [m for m in valid_profit_months if m["month"] != curr_m["month"]]
        if not sudden_flagged and earlier_valid and curr_margin is not None:
            early_rev = sum(float(m["net_revenue"]) for m in earlier_valid)
            early_prof = sum(float(m["gross_profit"]) for m in earlier_valid)
            early_baseline_margin = _safe_rate_pct(early_prof, early_rev)
            if early_baseline_margin is not None:
                vs_early_delta = round(float(curr_margin) - early_baseline_margin, 2)
                margin_money_risk = (abs(vs_early_delta) / 100.0) * float(curr_m["net_revenue"])
                if vs_early_delta < -float(thresholds["margin_decline_warning_pts"]):
                    cand_sev = (
                        "Critical"
                        if vs_early_delta < -float(thresholds["margin_decline_critical_pts"])
                        else "Warning"
                    )
                    builder.add_impact_issue(
                        issue_name="Profit Margin Declining vs Earlier Periods",
                        business_area="overall",
                        affected_entity=f"{earlier_valid[0]['month']}..{earlier_valid[-1]['month']} vs {curr_m['month']}",
                        current_value=curr_margin,
                        previous_value=early_baseline_margin,
                        percentage_change=vs_early_delta,
                        detection_rule=f"Latest complete period margin fell more than {thresholds['margin_decline_warning_pts']:.1f} points below store's earlier average",
                        candidate_severity=cand_sev,
                        explanation=(
                            f"Latest complete month ({curr_m['month']}) margin of {curr_margin:.2f}% is "
                            f"{abs(vs_early_delta):.2f} percentage points below the store's earlier average of "
                            f"{early_baseline_margin:.2f}% (profit at risk: {_fmt_money(margin_money_risk, cur)})."
                        ),
                        money_impact=margin_money_risk,
                        thresholds=thresholds,
                        conflict_tags={"overall_margin", f"month:{curr_m['month']}"},
                    )

        # Slow multi-period margin fall (>= 3 complete months): catches gradual drift
        if len(valid_profit_months) >= int(thresholds["min_months_for_slow_trend"]):
            mid = len(valid_profit_months) // 2
            early_half = valid_profit_months[:mid]
            recent_half = valid_profit_months[mid:]
            e_rev = sum(float(m["net_revenue"]) for m in early_half)
            e_prof = sum(float(m["gross_profit"]) for m in early_half)
            r_rev = sum(float(m["net_revenue"]) for m in recent_half)
            r_prof = sum(float(m["gross_profit"]) for m in recent_half)
            e_margin = _safe_rate_pct(e_prof, e_rev)
            r_margin = _safe_rate_pct(r_prof, r_rev)

            series = [float(m["profit_margin_pct"]) for m in valid_profit_months]
            slope = float(np.polyfit(np.arange(len(series), dtype=np.float64), series, 1)[0])
            cum_delta = round(series[-1] - series[0], 2)
            half_delta = round(r_margin - e_margin, 2) if (e_margin is not None and r_margin is not None) else None

            slow_by_half = half_delta is not None and half_delta <= -float(thresholds["margin_slow_decline_pts"])
            slow_by_slope = (
                slope <= -float(thresholds["margin_slow_slope_pts_per_month"])
                and cum_delta <= -float(thresholds["margin_slow_decline_pts"])
            )
            if slow_by_half or slow_by_slope:
                drop_pts = half_delta if slow_by_half and half_delta is not None else cum_delta
                from_val = e_margin if slow_by_half and e_margin is not None else series[0]
                to_val = r_margin if slow_by_half and r_margin is not None else series[-1]
                risk_rev = r_rev if slow_by_half else net_revenue
                slow_risk = (abs(drop_pts) / 100.0) * risk_rev
                span = f"{valid_profit_months[0]['month']} -> {valid_profit_months[-1]['month']}"
                cand_sev = (
                    "Critical"
                    if abs(drop_pts) >= float(thresholds["margin_decline_critical_pts"])
                    else "Warning"
                )
                builder.add_impact_issue(
                    issue_name="Gradual Profit Margin Decline",
                    business_area="overall",
                    affected_entity=span,
                    current_value=round(float(to_val), 2),
                    previous_value=round(float(from_val), 2),
                    percentage_change=round(float(drop_pts), 2),
                    detection_rule="Recent periods profit margin fell steadily compared with earlier periods",
                    candidate_severity=cand_sev,
                    explanation=(
                        f"Profit margin slipped by {abs(drop_pts):.2f} percentage points over {len(valid_profit_months)} "
                        f"complete months ({from_val:.2f}% down to {to_val:.2f}%), putting "
                        f"{_fmt_money(slow_risk, cur)} at risk."
                    ),
                    money_impact=slow_risk,
                    thresholds=thresholds,
                    conflict_tags={"overall_margin"},
                )
            elif half_delta is not None and half_delta >= float(thresholds["margin_slow_decline_pts"]):
                _add_good_news_candidate(
                    good_news_candidates,
                    business_area="overall",
                    indicator="Improving Profit Margin Over Time",
                    value=r_margin,
                    detail=(
                        f"Store profit margin improved +{half_delta:.2f} percentage points "
                        f"from earlier months ({e_margin:.2f}%) to recent months ({r_margin:.2f}%)."
                    ),
                    conflict_tags={"overall_margin"},
                )

        # Average Order Value decline
        aov_change = _safe_pct_change(
            curr_m.get("average_order_value"),
            prev_m.get("average_order_value"),
        )
        if aov_change is not None:
            aov_risk = abs(float(curr_m["average_order_value"]) - float(prev_m["average_order_value"])) * int(curr_m.get("orders", 0) or 0)
            if aov_change < -float(thresholds["aov_decline_warning_pct"]):
                cand_sev = (
                    "Critical"
                    if aov_change < -float(thresholds["aov_decline_critical_pct"])
                    else "Warning"
                )
                builder.add_impact_issue(
                    issue_name="Average Order Value Declining",
                    business_area="overall",
                    affected_entity=period_label,
                    current_value=curr_m.get("average_order_value"),
                    previous_value=prev_m.get("average_order_value"),
                    percentage_change=aov_change,
                    detection_rule=f"Average order value fell more than {thresholds['aov_decline_warning_pct']:.0f}%",
                    candidate_severity=cand_sev,
                    explanation=(
                        f"Average order value fell {abs(aov_change):.2f}% ({period_label}): "
                        f"from {_fmt_money(prev_m['average_order_value'], cur)} to {_fmt_money(curr_m['average_order_value'], cur)}."
                    ),
                    money_impact=aov_risk,
                    thresholds=thresholds,
                    conflict_tags={"overall_revenue", f"month:{curr_m['month']}"},
                )

    # 4. Overall discounts as % of gross sales
    overall_disc_rate = _safe_rate_pct(total_discounts, gross_sales)
    if overall_disc_rate is not None and overall_disc_rate >= float(thresholds["high_overall_discount_rate_pct"]):
        low_margin_flag = margin is not None and margin < float(thresholds["low_overall_margin_pct"]) * 2.0
        if profit_declining or low_margin_flag or (gross_profit is not None and gross_profit < 0):
            builder.add_impact_issue(
                issue_name="High Discounts Affecting Profitability",
                business_area="overall",
                affected_entity="overall_business",
                current_value=overall_disc_rate,
                previous_value=None,
                percentage_change=None,
                detection_rule=f"Store discount rate is at or above {thresholds['high_overall_discount_rate_pct']:.0f}% of gross sales with weak profit",
                candidate_severity="Critical" if (gross_profit is not None and gross_profit < 0) else "Warning",
                explanation=(
                    f"Discounts take up {overall_disc_rate:.2f}% of gross sales ({_fmt_money(total_discounts, cur)}) "
                    f"while store profit is weak or falling."
                ),
                money_impact=total_discounts,
                thresholds=thresholds,
                conflict_tags={"overall_discount", "overall_profit"},
            )
        else:
            builder.add_impact_issue(
                issue_name="High Overall Discount Rate",
                business_area="overall",
                affected_entity="overall_business",
                current_value=overall_disc_rate,
                previous_value=None,
                percentage_change=None,
                detection_rule=f"Store discount rate is at or above {thresholds['high_overall_discount_rate_pct']:.0f}% of gross sales",
                candidate_severity="Warning",
                explanation=(
                    f"Discounts equal {overall_disc_rate:.2f}% of gross sales "
                    f"({_fmt_money(total_discounts, cur)} out of {_fmt_money(gross_sales, cur)})."
                ),
                money_impact=total_discounts,
                thresholds=thresholds,
                conflict_tags={"overall_discount"},
            )

    # 5. Unusual monthly changes across complete months (drops -> issues; spikes -> Good News)
    if len(months) >= int(thresholds["min_months_for_anomaly"]):
        revs = [float(m["net_revenue"]) for m in months]
        z_scores = _robust_zscores(revs)
        median_rev = float(np.median(revs))
        for m_row, z in zip(months, z_scores):
            if abs(z) >= float(thresholds["anomaly_zscore_threshold"]):
                pct_vs_med = _safe_pct_change(m_row["net_revenue"], median_rev)
                rev_gap = abs(float(m_row["net_revenue"]) - median_rev)
                if z < 0:
                    builder.add_impact_issue(
                        issue_name="Unusual Monthly Performance Drop",
                        business_area="overall",
                        affected_entity=m_row["month"],
                        current_value=m_row["net_revenue"],
                        previous_value=round(median_rev, 2),
                        percentage_change=pct_vs_med,
                        detection_rule="Monthly revenue dropped sharply below typical monthly level",
                        candidate_severity="Warning",
                        explanation=(
                            f"Revenue in {m_row['month']} ({_fmt_money(m_row['net_revenue'], cur)}) was "
                            f"{abs(pct_vs_med or 0.0):.1f}% below the store's typical month ({_fmt_money(median_rev, cur)})."
                        ),
                        money_impact=rev_gap,
                        thresholds=thresholds,
                        conflict_tags={"overall_revenue", f"month:{m_row['month']}"},
                    )
                else:
                    _add_good_news_candidate(
                        good_news_candidates,
                        business_area="overall",
                        indicator="Standout High-Revenue Month",
                        value=m_row["net_revenue"],
                        detail=(
                            f"{m_row['month']} reached {_fmt_money(m_row['net_revenue'], cur)} in revenue "
                            f"({pct_vs_med:+.1f}% above the typical month of {_fmt_money(median_rev, cur)})."
                        ),
                        conflict_tags={f"month:{m_row['month']}"},
                    )


# ---------------------------------------------------------------------------
# Area B: Product Performance Detection (Store-Relative + Small Sample Gate)
# ---------------------------------------------------------------------------
def detect_product_performance(
    kpi_result: dict[str, Any],
    thresholds: dict[str, Any],
    builder: _IssueBuilder,
    good_news_candidates: list[dict[str, Any]],
    *,
    store_baselines: dict[str, float | None],
    complete_months: list[dict[str, Any]],
    enriched_all_df: pd.DataFrame | None = None,
    enriched_included_df: pd.DataFrame | None = None,
    order_status_available: bool = True,
    skipped_keys: list[str] | None = None,
    skipped_details: list[dict[str, str]] | None = None,
    warnings: list[str] | None = None,
) -> None:
    """Compare each sufficiently sampled product against the store's own averages."""
    products = kpi_result.get("product_kpis", {}).get("by_product", [])
    if not products:
        return

    cur = builder.currency
    total_net_rev = float(kpi_result.get("overall_kpis", {}).get("net_revenue", 0.0) or 0.0)
    cost_available = bool(kpi_result.get("metadata", {}).get("cost_available", True))
    store_margin = store_baselines.get("store_margin_pct")
    store_disc_rate = store_baselines.get("store_discount_rate_pct")
    store_ret_rate = store_baselines.get("store_return_rate_pct")
    min_orders = int(thresholds["min_orders_for_product_check"])

    # Per-product order & return stats across all statuses when line-level DF exists
    prod_order_stats: dict[str, dict[str, float | int]] = {}
    if enriched_all_df is not None and not enriched_all_df.empty:
        for pid, grp in enriched_all_df.groupby("product_id"):
            tot_orders = int(grp["order_id"].nunique())
            ret_grp = grp[grp["order_status_norm"] == "Returned"]
            ret_orders = int(ret_grp["order_id"].nunique())
            ret_value = float(np.sum(ret_grp["net_revenue"].to_numpy(dtype=np.float64))) if not ret_grp.empty else 0.0
            prod_order_stats[str(pid)] = {
                "total_orders": tot_orders,
                "returned_orders": ret_orders,
                "returned_value": ret_value,
            }

    small_sample_products: list[str] = []
    eligible_product_ids: set[str] = set()
    negative_profit_count = 0

    for prod in products:
        pid = str(prod["product_id"])
        label = f"{pid} ({prod['product_name']})"
        stats = prod_order_stats.get(pid)
        prod_orders = int(stats["total_orders"]) if stats is not None else int(prod.get("orders", 0) or 0)

        # Requirement 4: Small samples — do not judge a product with very few orders
        if prod_orders < min_orders:
            small_sample_products.append(label)
            continue

        eligible_product_ids.add(pid)
        net_rev = float(prod["net_revenue"])
        gross_sales = float(prod["gross_sales"])
        discounts = float(prod["total_discounts"])
        profit_raw = prod.get("gross_profit")
        profit = float(profit_raw) if profit_raw is not None else None
        margin = prod.get("profit_margin_pct")
        rev_share = _safe_rate_pct(net_rev, total_net_rev)
        disc_rate = _safe_rate_pct(discounts, gross_sales)

        # 1. Negative profit
        if profit is not None and profit < 0:
            negative_profit_count += 1
            builder.add_impact_issue(
                issue_name="Negative Product Profit",
                business_area="product",
                affected_entity=label,
                current_value=profit,
                previous_value=0.0,
                percentage_change=None,
                detection_rule="Product lost money (gross profit below zero)",
                candidate_severity="Critical",
                explanation=(
                    f"{label} lost {_fmt_money(abs(profit), cur)} across {prod_orders} orders "
                    f"({rev_share if rev_share is not None else 0.0:.2f}% of store sales)."
                ),
                money_impact=abs(profit),
                thresholds=thresholds,
                entity_revenue_share_pct=rev_share,
                conflict_tags={"overall_profit", f"product:{pid}"},
            )

        # 2. Margin vs store's own average margin (skip if unit_cost missing)
        if cost_available and profit is not None and profit >= 0 and margin is not None and store_margin is not None:
            margin_gap_pts = round(store_margin - float(margin), 2)
            warn_pts = float(thresholds["product_margin_below_store_warning_pts"])
            crit_pts = float(thresholds["product_margin_below_store_critical_pts"])
            if margin_gap_pts >= warn_pts:
                money_gap = (margin_gap_pts / 100.0) * net_rev
                cand_sev = "Critical" if margin_gap_pts >= crit_pts else "Warning"
                builder.add_impact_issue(
                    issue_name="Low Product Profit Margin",
                    business_area="product",
                    affected_entity=label,
                    current_value=margin,
                    previous_value=store_margin,
                    percentage_change=-margin_gap_pts,
                    detection_rule=f"Product margin is {warn_pts:.0f}+ points below store average",
                    candidate_severity=cand_sev,
                    explanation=(
                        f"{label} has a {margin:.2f}% profit margin, which is {margin_gap_pts:.2f} points "
                        f"below the store average of {store_margin:.2f}% "
                        f"(profit gap: {_fmt_money(money_gap, cur)})."
                    ),
                    money_impact=money_gap,
                    thresholds=thresholds,
                    entity_revenue_share_pct=rev_share,
                    conflict_tags={f"product:{pid}"},
                )

        # 3. Discount rate (% of gross sales) vs store's own average discount rate
        if disc_rate is not None and store_disc_rate is not None:
            disc_excess_pts = round(disc_rate - store_disc_rate, 2)
            warn_pts = float(thresholds["product_discount_above_store_warning_pts"])
            crit_pts = float(thresholds["product_discount_above_store_critical_pts"])
            if disc_excess_pts >= warn_pts:
                excess_money = (disc_excess_pts / 100.0) * gross_sales
                cand_sev = "Critical" if disc_excess_pts >= crit_pts else "Warning"
                builder.add_impact_issue(
                    issue_name="High Product Discounts vs Store Average",
                    business_area="product",
                    affected_entity=label,
                    current_value=disc_rate,
                    previous_value=store_disc_rate,
                    percentage_change=disc_excess_pts,
                    detection_rule=f"Product discount rate (% of gross sales) is {warn_pts:.0f}+ points above store average",
                    candidate_severity=cand_sev,
                    explanation=(
                        f"{label} gave {disc_rate:.2f}% of gross sales in discounts, which is "
                        f"{disc_excess_pts:.2f} points above the store average of {store_disc_rate:.2f}% "
                        f"(extra discount cost: {_fmt_money(excess_money, cur)})."
                    ),
                    money_impact=excess_money,
                    thresholds=thresholds,
                    entity_revenue_share_pct=rev_share,
                    conflict_tags={f"product:{pid}"},
                )

        # 4. Return rate vs store's own average return rate
        if order_status_available and stats is not None and store_ret_rate is not None:
            prod_ret_rate = _safe_rate_pct(float(stats["returned_orders"]), float(prod_orders))
            if prod_ret_rate is not None:
                ret_excess_pts = round(prod_ret_rate - store_ret_rate, 2)
                warn_pts = float(thresholds["product_return_above_store_warning_pts"])
                crit_pts = float(thresholds["product_return_above_store_critical_pts"])
                if ret_excess_pts >= warn_pts:
                    ret_money = float(stats["returned_value"])
                    cand_sev = "Critical" if ret_excess_pts >= crit_pts else "Warning"
                    builder.add_impact_issue(
                        issue_name="High Product Return Rate vs Store Average",
                        business_area="product",
                        affected_entity=label,
                        current_value=prod_ret_rate,
                        previous_value=store_ret_rate,
                        percentage_change=ret_excess_pts,
                        detection_rule=f"Product return rate is {warn_pts:.0f}+ points above store average",
                        candidate_severity=cand_sev,
                        explanation=(
                            f"{label} had a {prod_ret_rate:.2f}% return rate ({int(stats['returned_orders'])} "
                            f"of {prod_orders} orders), compared with the store average of {store_ret_rate:.2f}% "
                            f"(returned value: {_fmt_money(ret_money, cur)})."
                        ),
                        money_impact=ret_money,
                        thresholds=thresholds,
                        entity_revenue_share_pct=rev_share,
                        conflict_tags={f"product:{pid}"},
                    )

        # 5. Very low sales (very small items are always Informational)
        if (
            len(products) >= int(thresholds["min_products_for_low_sales_check"])
            and rev_share is not None
            and rev_share < float(thresholds["very_low_sales_revenue_share_pct"])
        ):
            builder.add_impact_issue(
                issue_name="Very Low Product Sales",
                business_area="product",
                affected_entity=label,
                current_value=net_rev,
                previous_value=None,
                percentage_change=rev_share,
                detection_rule=f"Product makes up less than {thresholds['very_low_sales_revenue_share_pct']:.0f}% of store revenue",
                candidate_severity="Informational",
                explanation=(
                    f"{label} brought in only {_fmt_money(net_rev, cur)} "
                    f"({rev_share:.2f}% of store sales across {prod_orders} orders)."
                ),
                money_impact=net_rev,
                thresholds=thresholds,
                entity_revenue_share_pct=rev_share,
                conflict_tags={f"product:{pid}"},
            )

    if small_sample_products and skipped_keys is not None and skipped_details is not None and warnings is not None:
        _record_skipped_check(
            skipped_keys,
            skipped_details,
            warnings,
            check_key="small_sample_products",
            missing_input=f"at_least_{min_orders}_orders",
            reason=(
                f"Skipped {len(small_sample_products)} product(s) with fewer than {min_orders} orders "
                f"so tiny samples are not misjudged."
            ),
            add_warning=False,
        )

    if cost_available and eligible_product_ids and negative_profit_count == 0:
        _add_good_news_candidate(
            good_news_candidates,
            business_area="product",
            indicator="No Loss-Making Products",
            value=0,
            detail=f"All {len(eligible_product_ids)} active product(s) with {min_orders}+ orders made a positive profit.",
            conflict_tags={"overall_profit"},
        )

    if products:
        top_prod = products[0]
        top_pid = str(top_prod["product_id"])
        if top_pid in eligible_product_ids:
            top_share = _safe_rate_pct(float(top_prod["net_revenue"]), total_net_rev)
            top_margin = top_prod.get("profit_margin_pct")
            _add_good_news_candidate(
                good_news_candidates,
                business_area="product",
                indicator="Strong Top Product Performance",
                value=float(top_prod["net_revenue"]),
                detail=(
                    f"{top_pid} ({top_prod['product_name']}) led sales with "
                    f"{_fmt_money(float(top_prod['net_revenue']), cur)} ({top_share or 0.0:.1f}% of store sales)"
                    + (f" and {top_margin:.2f}% margin." if top_margin is not None else ".")
                ),
                conflict_tags={f"product:{top_pid}"},
            )

    # 6. Product period-over-period declines across complete months
    if enriched_included_df is not None and not enriched_included_df.empty and eligible_product_ids:
        eligible_df = enriched_included_df[enriched_included_df["product_id"].astype(str).isin(eligible_product_ids)]
        _detect_entity_monthly_declines(
            enriched_included_df=eligible_df,
            group_cols=["product_id", "product_name"],
            business_area="product",
            complete_month_names=[m["month"] for m in complete_months],
            total_net_revenue=total_net_rev,
            product_shares={
                str(p["product_id"]): _safe_rate_pct(float(p["net_revenue"]), total_net_rev)
                for p in products
            },
            thresholds=thresholds,
            builder=builder,
        )


# ---------------------------------------------------------------------------
# Area C: Category Performance Detection
# ---------------------------------------------------------------------------
def detect_category_performance(
    kpi_result: dict[str, Any],
    thresholds: dict[str, Any],
    builder: _IssueBuilder,
    good_news_candidates: list[dict[str, Any]],
    *,
    store_baselines: dict[str, float | None],
    complete_months: list[dict[str, Any]],
    enriched_included_df: pd.DataFrame | None = None,
) -> None:
    """Detect loss-making categories, weak category margins vs store average, and category drops."""
    categories = kpi_result.get("category_kpis", [])
    if not categories:
        return

    cur = builder.currency
    total_net_rev = float(kpi_result.get("overall_kpis", {}).get("net_revenue", 0.0) or 0.0)
    total_profit = kpi_result.get("overall_kpis", {}).get("gross_profit")
    cost_available = bool(kpi_result.get("metadata", {}).get("cost_available", True))
    store_margin = store_baselines.get("store_margin_pct")

    for cat in categories:
        cat_name = str(cat["category"])
        net_rev = float(cat["net_revenue"])
        profit = float(cat["gross_profit"]) if cat.get("gross_profit") is not None else None
        margin = cat.get("profit_margin_pct")
        rev_share = _safe_rate_pct(net_rev, total_net_rev)

        if cost_available and profit is not None and profit < 0:
            builder.add_impact_issue(
                issue_name="Negative Category Profit",
                business_area="category",
                affected_entity=cat_name,
                current_value=profit,
                previous_value=0.0,
                percentage_change=None,
                detection_rule="Category gross profit is below zero",
                candidate_severity="Critical",
                explanation=f"Category '{cat_name}' lost {_fmt_money(abs(profit), cur)} overall.",
                money_impact=abs(profit),
                thresholds=thresholds,
                entity_revenue_share_pct=rev_share,
                conflict_tags={"overall_profit", f"category:{cat_name}"},
            )
        elif cost_available and margin is not None and store_margin is not None:
            gap_pts = round(store_margin - float(margin), 2)
            warn_pts = float(thresholds["product_margin_below_store_warning_pts"])
            crit_pts = float(thresholds["product_margin_below_store_critical_pts"])
            if gap_pts >= warn_pts:
                money_gap = (gap_pts / 100.0) * net_rev
                cand_sev = "Critical" if gap_pts >= crit_pts else "Warning"
                builder.add_impact_issue(
                    issue_name="Weak Category Profit Margin",
                    business_area="category",
                    affected_entity=cat_name,
                    current_value=margin,
                    previous_value=store_margin,
                    percentage_change=-gap_pts,
                    detection_rule=f"Category margin is {warn_pts:.0f}+ points below store average",
                    candidate_severity=cand_sev,
                    explanation=(
                        f"Category '{cat_name}' has a {margin:.2f}% margin, which is {gap_pts:.2f} points below "
                        f"the store average of {store_margin:.2f}% (profit gap: {_fmt_money(money_gap, cur)})."
                    ),
                    money_impact=money_gap,
                    thresholds=thresholds,
                    entity_revenue_share_pct=rev_share,
                    conflict_tags={f"category:{cat_name}"},
                )

    top_cat = categories[0]
    top_cat_name = str(top_cat["category"])
    rev_share = _safe_rate_pct(top_cat["net_revenue"], total_net_rev)
    prof_share = (
        _safe_rate_pct(top_cat["gross_profit"], float(total_profit))
        if total_profit is not None and float(total_profit) > 0 and top_cat.get("gross_profit") is not None
        else None
    )
    if rev_share is not None and rev_share >= float(thresholds["top_category_share_pct"]):
        _add_good_news_candidate(
            good_news_candidates,
            business_area="category",
            indicator="Leading Category Contribution",
            value=rev_share,
            detail=(
                f"Category '{top_cat_name}' leads store revenue with {_fmt_money(top_cat['net_revenue'], cur)} "
                f"({rev_share:.1f}% of sales"
                + (f", {prof_share:.1f}% of profit)" if prof_share is not None else ")")
                + (f" at {top_cat.get('profit_margin_pct')}% margin." if top_cat.get("profit_margin_pct") is not None else ".")
            ),
            conflict_tags={f"category:{top_cat_name}"},
        )

    if enriched_included_df is not None and not enriched_included_df.empty:
        _detect_entity_monthly_declines(
            enriched_included_df=enriched_included_df,
            group_cols=["category"],
            business_area="category",
            complete_month_names=[m["month"] for m in complete_months],
            total_net_revenue=total_net_rev,
            product_shares=None,
            thresholds=thresholds,
            builder=builder,
        )


def _detect_entity_monthly_declines(
    *,
    enriched_included_df: pd.DataFrame,
    group_cols: list[str],
    business_area: str,
    complete_month_names: list[str],
    total_net_revenue: float,
    product_shares: dict[str, float | None] | None,
    thresholds: dict[str, Any],
    builder: _IssueBuilder,
) -> None:
    """Detect latest complete month vs previous complete month revenue & profit drops."""
    if len(complete_month_names) < int(thresholds["min_months_for_trend"]):
        return

    cur = builder.currency
    prev_month, curr_month = complete_month_names[-2], complete_month_names[-1]
    period_subset = enriched_included_df[
        enriched_included_df["order_month"].isin([prev_month, curr_month])
    ]
    if period_subset.empty:
        return

    grouped = (
        period_subset.groupby(group_cols + ["order_month"], as_index=False)
        .agg(net_revenue=("net_revenue", "sum"), gross_profit=("gross_profit", "sum"))
    )

    for entity_key, grp in grouped.groupby(group_cols):
        by_month = {row.order_month: row for row in grp.itertuples(index=False)}
        if prev_month not in by_month or curr_month not in by_month:
            continue

        if isinstance(entity_key, tuple):
            raw_id = str(entity_key[0])
            label = f"{raw_id} ({entity_key[1]})" if len(entity_key) >= 2 else raw_id
            share = product_shares.get(raw_id) if product_shares else None
            tag = f"{business_area}:{raw_id}"
        else:
            raw_id = str(entity_key)
            label = raw_id
            share = product_shares.get(raw_id) if product_shares else None
            tag = f"{business_area}:{raw_id}"

        prev_rev = float(by_month[prev_month].net_revenue)
        curr_rev = float(by_month[curr_month].net_revenue)
        rev_chg = _safe_pct_change(curr_rev, prev_rev)
        rev_diff = abs(curr_rev - prev_rev)
        if rev_chg is not None and rev_diff >= float(thresholds["min_material_amount"]):
            if rev_chg < -float(thresholds["revenue_decline_warning_pct"]):
                cand_sev = (
                    "Critical"
                    if rev_chg < -float(thresholds["revenue_decline_critical_pct"])
                    else "Warning"
                )
                builder.add_impact_issue(
                    issue_name=f"{business_area.title()} Revenue Declining",
                    business_area=business_area,
                    affected_entity=f"{label} ({prev_month} -> {curr_month})",
                    current_value=round(curr_rev, 2),
                    previous_value=round(prev_rev, 2),
                    percentage_change=rev_chg,
                    detection_rule=f"{business_area.title()} revenue fell more than {thresholds['revenue_decline_warning_pct']:.0f}%",
                    candidate_severity=cand_sev,
                    explanation=(
                        f"{business_area.title()} {label} revenue dropped {abs(rev_chg):.2f}% "
                        f"from {_fmt_money(prev_rev, cur)} to {_fmt_money(curr_rev, cur)}."
                    ),
                    money_impact=rev_diff,
                    thresholds=thresholds,
                    entity_revenue_share_pct=share,
                    conflict_tags={tag, f"month:{curr_month}"},
                )

        if not pd.isna(by_month[prev_month].gross_profit) and not pd.isna(by_month[curr_month].gross_profit):
            prev_prof = float(by_month[prev_month].gross_profit)
            curr_prof = float(by_month[curr_month].gross_profit)
            prof_chg = _safe_pct_change(curr_prof, prev_prof)
            prof_diff = abs(curr_prof - prev_prof)
            if prof_chg is not None and prof_diff >= float(thresholds["min_material_amount"]):
                if prof_chg < -float(thresholds["profit_decline_warning_pct"]):
                    cand_sev = (
                        "Critical"
                        if prof_chg < -float(thresholds["profit_decline_critical_pct"])
                        else "Warning"
                    )
                    builder.add_impact_issue(
                        issue_name=f"{business_area.title()} Profit Declining",
                        business_area=business_area,
                        affected_entity=f"{label} ({prev_month} -> {curr_month})",
                        current_value=round(curr_prof, 2),
                        previous_value=round(prev_prof, 2),
                        percentage_change=prof_chg,
                        detection_rule=f"{business_area.title()} profit fell more than {thresholds['profit_decline_warning_pct']:.0f}%",
                        candidate_severity=cand_sev,
                        explanation=(
                            f"{business_area.title()} {label} profit dropped {abs(prof_chg):.2f}% "
                            f"from {_fmt_money(prev_prof, cur)} to {_fmt_money(curr_prof, cur)}."
                        ),
                        money_impact=prof_diff,
                        thresholds=thresholds,
                        entity_revenue_share_pct=share,
                        conflict_tags={tag, f"month:{curr_month}"},
                    )


# ---------------------------------------------------------------------------
# Area E: Channel Performance Detection (Relative to Store Average)
# ---------------------------------------------------------------------------
def detect_channel_performance(
    kpi_result: dict[str, Any],
    thresholds: dict[str, Any],
    builder: _IssueBuilder,
    good_news_candidates: list[dict[str, Any]],
    *,
    store_baselines: dict[str, float | None],
    enriched_all_df: pd.DataFrame | None = None,
    enriched_included_df: pd.DataFrame | None = None,
    order_status_available: bool = True,
    skipped_keys: list[str] | None = None,
    skipped_details: list[dict[str, str]] | None = None,
    warnings: list[str] | None = None,
) -> None:
    """Compare each channel's margin, discount rate, and return rate against the store's average."""
    channel_kpis = kpi_result.get("channel_kpis", [])
    cur = builder.currency
    total_net_rev = float(kpi_result.get("overall_kpis", {}).get("net_revenue", 0.0) or 0.0)
    cost_available = bool(kpi_result.get("metadata", {}).get("cost_available", True))
    store_margin = store_baselines.get("store_margin_pct")
    store_disc_rate = store_baselines.get("store_discount_rate_pct")
    store_ret_rate = store_baselines.get("store_return_rate_pct")
    min_orders = int(thresholds["min_orders_for_channel_check"])

    if not channel_kpis:
        if skipped_keys is not None and skipped_details is not None and warnings is not None:
            _record_skipped_check(
                skipped_keys,
                skipped_details,
                warnings,
                check_key="channel_performance",
                missing_input="sales_channel",
                reason=(
                    "No sales channel column was found, so channel margin, discount, and return checks were skipped."
                ),
            )
        return

    channel_col: str | None = None
    disc_by_channel: dict[str, dict[str, float]] = {}
    returned_value_by_channel: dict[str, float] = {}

    if enriched_included_df is not None:
        channel_col = next((c for c in CHANNEL_COLUMN_CANDIDATES if c in enriched_included_df.columns), None)
        if channel_col is not None and not enriched_included_df.empty:
            for ch_val, grp in enriched_included_df.groupby(channel_col):
                ch_name = str(ch_val).strip() or "Unspecified"
                gs = float(np.sum(grp["gross_sales"].to_numpy(dtype=np.float64)))
                da = float(np.sum(grp["discount_amount"].to_numpy(dtype=np.float64)))
                disc_by_channel[ch_name] = {"gross_sales": gs, "discount_amount": da}
        elif channel_col is None and skipped_keys is not None and skipped_details is not None and warnings is not None:
            _record_skipped_check(
                skipped_keys,
                skipped_details,
                warnings,
                check_key="channel_discounts",
                missing_input="sales_channel",
                reason="No sales channel column was available in line-level rows; channel discount rate check was skipped.",
            )
    elif skipped_keys is not None and skipped_details is not None and warnings is not None:
        _record_skipped_check(
            skipped_keys,
            skipped_details,
            warnings,
            check_key="channel_discounts",
            missing_input="line_level_rows",
            reason="Detailed order rows were not passed, so channel discount rates could not be calculated.",
            add_warning=False,
        )

    if enriched_all_df is not None and channel_col is not None and not enriched_all_df.empty:
        ret_df = enriched_all_df[enriched_all_df["order_status_norm"] == "Returned"]
        if not ret_df.empty:
            for ch_val, grp in ret_df.groupby(channel_col):
                ch_name = str(ch_val).strip() or "Unspecified"
                returned_value_by_channel[ch_name] = float(
                    np.sum(grp["net_revenue"].to_numpy(dtype=np.float64))
                )

    small_channels: list[str] = []

    for ch in channel_kpis:
        ch_name = str(ch["channel"])
        total_orders = int(ch.get("total_orders", 0) or 0)
        deliv_orders = int(ch.get("delivered_orders", 0) or 0)
        returned_orders = int(ch.get("returned_orders", 0) or 0)
        ch_rev = float(ch.get("net_revenue", 0.0) or 0.0)
        ch_share = _safe_rate_pct(ch_rev, total_net_rev)
        ch_profit = ch.get("gross_profit")
        ch_margin = ch.get("profit_margin_pct")
        ch_ret_rate = ch.get("return_rate_pct")

        # Requirement 4: Small samples — do not judge a channel with very few orders
        if total_orders < min_orders:
            small_channels.append(f"{ch_name} ({total_orders} orders)")
            continue

        # 1. Channel margin vs store's own average margin
        if cost_available and ch_profit is not None:
            if float(ch_profit) < 0:
                builder.add_impact_issue(
                    issue_name="Negative Channel Profit",
                    business_area="channel",
                    affected_entity=ch_name,
                    current_value=float(ch_profit),
                    previous_value=0.0,
                    percentage_change=None,
                    detection_rule="Channel gross profit is below zero",
                    candidate_severity="Critical",
                    explanation=f"Sales channel '{ch_name}' lost {_fmt_money(abs(float(ch_profit)), cur)} overall.",
                    money_impact=abs(float(ch_profit)),
                    thresholds=thresholds,
                    entity_revenue_share_pct=ch_share,
                    conflict_tags={"overall_profit", f"channel:{ch_name}"},
                )
            elif ch_margin is not None and store_margin is not None:
                gap_pts = round(store_margin - float(ch_margin), 2)
                warn_pts = float(thresholds["channel_margin_below_store_warning_pts"])
                crit_pts = float(thresholds["channel_margin_below_store_critical_pts"])
                if gap_pts >= warn_pts:
                    money_gap = (gap_pts / 100.0) * ch_rev
                    cand_sev = "Critical" if gap_pts >= crit_pts else "Warning"
                    builder.add_impact_issue(
                        issue_name="Low Channel Profit Margin",
                        business_area="channel",
                        affected_entity=ch_name,
                        current_value=ch_margin,
                        previous_value=store_margin,
                        percentage_change=-gap_pts,
                        detection_rule=f"Channel margin is {warn_pts:.0f}+ points below store average",
                        candidate_severity=cand_sev,
                        explanation=(
                            f"Channel '{ch_name}' has a {ch_margin:.2f}% margin, which is {gap_pts:.2f} points "
                            f"below the store average of {store_margin:.2f}% "
                            f"(profit gap: {_fmt_money(money_gap, cur)})."
                        ),
                        money_impact=money_gap,
                        thresholds=thresholds,
                        entity_revenue_share_pct=ch_share,
                        conflict_tags={f"channel:{ch_name}"},
                    )

        # 2. Channel discounts (% of gross sales) vs store's own average discount rate
        if ch_name in disc_by_channel and store_disc_rate is not None:
            ch_gs = disc_by_channel[ch_name]["gross_sales"]
            ch_da = disc_by_channel[ch_name]["discount_amount"]
            ch_disc_rate = _safe_rate_pct(ch_da, ch_gs)
            if ch_disc_rate is not None:
                excess_pts = round(ch_disc_rate - store_disc_rate, 2)
                warn_pts = float(thresholds["channel_discount_above_store_warning_pts"])
                crit_pts = float(thresholds["channel_discount_above_store_critical_pts"])
                if excess_pts >= warn_pts:
                    excess_money = (excess_pts / 100.0) * ch_gs
                    cand_sev = "Critical" if excess_pts >= crit_pts else "Warning"
                    builder.add_impact_issue(
                        issue_name="High Channel Discounts",
                        business_area="channel",
                        affected_entity=ch_name,
                        current_value=ch_disc_rate,
                        previous_value=store_disc_rate,
                        percentage_change=excess_pts,
                        detection_rule=f"Channel discount rate (% of gross sales) is {warn_pts:.0f}+ points above store average",
                        candidate_severity=cand_sev,
                        explanation=(
                            f"Channel '{ch_name}' gave {ch_disc_rate:.2f}% of gross sales in discounts, "
                            f"{excess_pts:.2f} points above the store average of {store_disc_rate:.2f}% "
                            f"(extra discount cost: {_fmt_money(excess_money, cur)})."
                        ),
                        money_impact=excess_money,
                        thresholds=thresholds,
                        entity_revenue_share_pct=ch_share,
                        conflict_tags={f"channel:{ch_name}"},
                    )

        # 3. Channel return rate vs store's own average return rate
        if order_status_available and ch_ret_rate is not None and store_ret_rate is not None:
            ret_excess_pts = round(float(ch_ret_rate) - store_ret_rate, 2)
            warn_pts = float(thresholds["channel_return_above_store_warning_pts"])
            crit_pts = float(thresholds["channel_return_above_store_critical_pts"])
            if ret_excess_pts >= warn_pts:
                ret_val = returned_value_by_channel.get(ch_name)
                if ret_val is None and deliv_orders > 0:
                    ret_val = (ch_rev / deliv_orders) * returned_orders
                cand_sev = "Critical" if ret_excess_pts >= crit_pts else "Warning"
                builder.add_impact_issue(
                    issue_name="High Channel Return Rate",
                    business_area="channel",
                    affected_entity=ch_name,
                    current_value=ch_ret_rate,
                    previous_value=store_ret_rate,
                    percentage_change=ret_excess_pts,
                    detection_rule=f"Channel return rate is {warn_pts:.0f}+ points above store average",
                    candidate_severity=cand_sev,
                    explanation=(
                        f"Channel '{ch_name}' has a {ch_ret_rate:.2f}% return rate ({returned_orders} "
                        f"returned of {total_orders} orders), which is {ret_excess_pts:.2f} points above "
                        f"the store average of {store_ret_rate:.2f}% (returned value: {_fmt_money(ret_val, cur)})."
                    ),
                    money_impact=ret_val,
                    thresholds=thresholds,
                    entity_revenue_share_pct=ch_share,
                    conflict_tags={f"channel:{ch_name}"},
                )

        if ch_rev > 0:
            _add_good_news_candidate(
                good_news_candidates,
                business_area="channel",
                indicator=f"Healthy Channel Performance ({ch_name})",
                value=ch_margin if ch_margin is not None else ch_rev,
                detail=(
                    f"Channel '{ch_name}' delivered {_fmt_money(ch_rev, cur)} in revenue across {deliv_orders} orders"
                    + (f" at {ch_margin:.2f}% margin" if ch_margin is not None else "")
                    + (f" with a {ch_ret_rate:.2f}% return rate." if order_status_available and ch_ret_rate is not None else ".")
                ),
                conflict_tags={f"channel:{ch_name}"},
            )

    if small_channels and skipped_keys is not None and skipped_details is not None and warnings is not None:
        _record_skipped_check(
            skipped_keys,
            skipped_details,
            warnings,
            check_key="small_sample_channels",
            missing_input=f"at_least_{min_orders}_orders",
            reason=(
                f"Skipped {len(small_channels)} channel(s) with fewer than {min_orders} orders "
                f"({', '.join(small_channels)}) because small samples are unreliable to judge."
            ),
            add_warning=False,
        )


# ---------------------------------------------------------------------------
# Area D: Monthly Performance Detection
# ---------------------------------------------------------------------------
def detect_monthly_performance(
    kpi_result: dict[str, Any],
    thresholds: dict[str, Any],
    builder: _IssueBuilder,
    good_news_candidates: list[dict[str, Any]],
    *,
    complete_months: list[dict[str, Any]] | None = None,
) -> None:
    """Detect month-over-month revenue, profit, margin, discount-rate (% gross), and volume shifts."""
    months = complete_months if complete_months is not None else kpi_result.get("monthly_kpis", [])
    if len(months) < int(thresholds["min_months_for_trend"]):
        return

    cur = builder.currency
    mom_rev_drops = 0
    mom_margin_drops = 0

    for idx in range(len(months)):
        curr_m = months[idx]
        curr_disc_rate = _safe_rate_pct(curr_m["discount_amount"], curr_m["gross_sales"])

        # Absolute high monthly discount rate (% of gross sales)
        if curr_disc_rate is not None and curr_disc_rate >= float(thresholds["high_overall_discount_rate_pct"]):
            builder.add_impact_issue(
                issue_name="High Monthly Discount Rate",
                business_area="monthly",
                affected_entity=curr_m["month"],
                current_value=curr_disc_rate,
                previous_value=None,
                percentage_change=None,
                detection_rule=f"Monthly discounts reached {thresholds['high_overall_discount_rate_pct']:.0f}%+ of gross sales",
                candidate_severity="Warning",
                explanation=(
                    f"In {curr_m['month']}, discounts took up {curr_disc_rate:.2f}% of gross sales "
                    f"({_fmt_money(curr_m['discount_amount'], cur)})."
                ),
                money_impact=curr_m["discount_amount"],
                thresholds=thresholds,
                conflict_tags={"overall_discount", f"month:{curr_m['month']}"},
            )

        if idx == 0:
            continue

        prev_m = months[idx - 1]
        pair = f"{prev_m['month']} -> {curr_m['month']}"
        rev_diff = abs(float(curr_m["net_revenue"]) - float(prev_m["net_revenue"]))

        # 1. Month-over-month revenue drop
        rev_chg = _safe_pct_change(curr_m["net_revenue"], prev_m["net_revenue"])
        if rev_chg is not None and rev_diff >= float(thresholds["min_material_amount"]):
            if rev_chg < -float(thresholds["revenue_decline_warning_pct"]):
                mom_rev_drops += 1
                cand_sev = (
                    "Critical"
                    if rev_chg < -float(thresholds["revenue_decline_critical_pct"])
                    else "Warning"
                )
                builder.add_impact_issue(
                    issue_name="Month-over-Month Revenue Decline",
                    business_area="monthly",
                    affected_entity=pair,
                    current_value=curr_m["net_revenue"],
                    previous_value=prev_m["net_revenue"],
                    percentage_change=rev_chg,
                    detection_rule=f"Monthly revenue dropped more than {thresholds['revenue_decline_warning_pct']:.0f}% vs prior month",
                    candidate_severity=cand_sev,
                    explanation=(
                        f"Net revenue dropped {abs(rev_chg):.2f}% in {curr_m['month']} "
                        f"({_fmt_money(prev_m['net_revenue'], cur)} -> {_fmt_money(curr_m['net_revenue'], cur)})."
                    ),
                    money_impact=rev_diff,
                    thresholds=thresholds,
                    conflict_tags={"overall_revenue", f"month:{curr_m['month']}"},
                )

        # 2. Month-over-month profit drop
        if curr_m.get("gross_profit") is not None and prev_m.get("gross_profit") is not None:
            prof_chg = _safe_pct_change(curr_m["gross_profit"], prev_m["gross_profit"])
            prof_diff = abs(float(curr_m["gross_profit"]) - float(prev_m["gross_profit"]))
            if prof_chg is not None and prof_diff >= float(thresholds["min_material_amount"]):
                if prof_chg < -float(thresholds["profit_decline_warning_pct"]):
                    cand_sev = (
                        "Critical"
                        if prof_chg < -float(thresholds["profit_decline_critical_pct"])
                        else "Warning"
                    )
                    builder.add_impact_issue(
                        issue_name="Month-over-Month Profit Decline",
                        business_area="monthly",
                        affected_entity=pair,
                        current_value=curr_m["gross_profit"],
                        previous_value=prev_m["gross_profit"],
                        percentage_change=prof_chg,
                        detection_rule=f"Monthly profit dropped more than {thresholds['profit_decline_warning_pct']:.0f}% vs prior month",
                        candidate_severity=cand_sev,
                        explanation=(
                            f"Gross profit dropped {abs(prof_chg):.2f}% in {curr_m['month']} "
                            f"({_fmt_money(prev_m['gross_profit'], cur)} -> {_fmt_money(curr_m['gross_profit'], cur)})."
                        ),
                        money_impact=prof_diff,
                        thresholds=thresholds,
                        conflict_tags={"overall_profit", f"month:{curr_m['month']}"},
                    )

        # 3. Month-over-month margin decline (for every consecutive month pair)
        curr_margin = curr_m.get("profit_margin_pct")
        prev_margin = prev_m.get("profit_margin_pct")
        if curr_margin is not None and prev_margin is not None:
            margin_delta = round(float(curr_margin) - float(prev_margin), 2)
            margin_impact = (abs(margin_delta) / 100.0) * float(curr_m["net_revenue"])
            if (
                margin_delta < -float(thresholds["margin_decline_warning_pts"])
                and margin_impact >= float(thresholds["min_material_amount"])
            ):
                mom_margin_drops += 1
                cand_sev = (
                    "Critical"
                    if margin_delta < -float(thresholds["margin_decline_critical_pts"])
                    else "Warning"
                )
                builder.add_impact_issue(
                    issue_name="Month-over-Month Margin Decline",
                    business_area="monthly",
                    affected_entity=pair,
                    current_value=curr_margin,
                    previous_value=prev_margin,
                    percentage_change=margin_delta,
                    detection_rule=f"Monthly profit margin dropped more than {thresholds['margin_decline_warning_pts']:.1f} points vs prior month",
                    candidate_severity=cand_sev,
                    explanation=(
                        f"Profit margin dropped {abs(margin_delta):.2f} percentage points in {curr_m['month']} "
                        f"({prev_margin:.2f}% to {curr_margin:.2f}%), putting {_fmt_money(margin_impact, cur)} at risk."
                    ),
                    money_impact=margin_impact,
                    thresholds=thresholds,
                    conflict_tags={"overall_margin", f"month:{curr_m['month']}"},
                )

        # 4. Month-over-month discount rate shift (% of gross sales)
        prev_disc_rate = _safe_rate_pct(prev_m["discount_amount"], prev_m["gross_sales"])
        if curr_disc_rate is not None and prev_disc_rate is not None:
            rate_delta = round(curr_disc_rate - prev_disc_rate, 2)
            disc_impact = abs(float(curr_m["discount_amount"]) - float(prev_m["discount_amount"]))
            if (
                rate_delta >= float(thresholds["discount_rate_jump_warning_pts"])
                and disc_impact >= float(thresholds["min_material_amount"])
            ):
                cand_sev = (
                    "Critical"
                    if rate_delta >= float(thresholds["discount_rate_jump_critical_pts"])
                    else "Warning"
                )
                builder.add_impact_issue(
                    issue_name="Monthly Discount Rate Increase",
                    business_area="monthly",
                    affected_entity=pair,
                    current_value=curr_disc_rate,
                    previous_value=prev_disc_rate,
                    percentage_change=rate_delta,
                    detection_rule=f"Monthly discount rate jumped +{thresholds['discount_rate_jump_warning_pts']:.1f} points of gross sales",
                    candidate_severity=cand_sev,
                    explanation=(
                        f"Discount rate rose +{rate_delta:.2f} points of gross sales in {curr_m['month']} "
                        f"({prev_disc_rate:.2f}% to {curr_disc_rate:.2f}%), costing {_fmt_money(disc_impact, cur)} more."
                    ),
                    money_impact=disc_impact,
                    thresholds=thresholds,
                    conflict_tags={"overall_discount", f"month:{curr_m['month']}"},
                )
            elif (
                rate_delta <= -float(thresholds["discount_rate_jump_warning_pts"])
                and disc_impact >= float(thresholds["min_material_amount"])
            ):
                _add_good_news_candidate(
                    good_news_candidates,
                    business_area="monthly",
                    indicator="Monthly Discount Rate Reduced",
                    value=curr_disc_rate,
                    detail=(
                        f"Discount rate dropped {abs(rate_delta):.2f} points of gross sales ({pair}: "
                        f"{prev_disc_rate:.2f}% down to {curr_disc_rate:.2f}%)."
                    ),
                    conflict_tags={"overall_discount", f"month:{curr_m['month']}"},
                )

        # 5. Order & unit volume drops (skip tiny months with < min_orders_for_monthly_check)
        min_m_orders = int(thresholds["min_orders_for_monthly_check"])
        if int(prev_m["orders"]) >= min_m_orders or int(curr_m["orders"]) >= min_m_orders:
            orders_chg = _safe_pct_change(float(curr_m["orders"]), float(prev_m["orders"]))
            if orders_chg is not None and abs(int(curr_m["orders"]) - int(prev_m["orders"])) >= 2:
                if orders_chg < -float(thresholds["volume_decline_warning_pct"]):
                    cand_sev = (
                        "Critical"
                        if orders_chg < -float(thresholds["volume_decline_critical_pct"])
                        else "Warning"
                    )
                    builder.add_impact_issue(
                        issue_name="Monthly Order Volume Decline",
                        business_area="monthly",
                        affected_entity=pair,
                        current_value=curr_m["orders"],
                        previous_value=prev_m["orders"],
                        percentage_change=orders_chg,
                        detection_rule=f"Monthly order count dropped more than {thresholds['volume_decline_warning_pct']:.0f}%",
                        candidate_severity=cand_sev,
                        explanation=(
                            f"Order count fell {abs(orders_chg):.2f}% in {curr_m['month']} "
                            f"({prev_m['orders']} to {curr_m['orders']} orders)."
                        ),
                        money_impact=rev_diff if curr_m["net_revenue"] < prev_m["net_revenue"] else 0.0,
                        thresholds=thresholds,
                        conflict_tags={"overall_revenue", f"month:{curr_m['month']}"},
                    )

            units_chg = _safe_pct_change(float(curr_m["units_sold"]), float(prev_m["units_sold"]))
            if units_chg is not None and abs(int(curr_m["units_sold"]) - int(prev_m["units_sold"])) >= 2:
                if units_chg < -float(thresholds["volume_decline_warning_pct"]):
                    cand_sev = (
                        "Critical"
                        if units_chg < -float(thresholds["volume_decline_critical_pct"])
                        else "Warning"
                    )
                    builder.add_impact_issue(
                        issue_name="Monthly Units Sold Decline",
                        business_area="monthly",
                        affected_entity=pair,
                        current_value=curr_m["units_sold"],
                        previous_value=prev_m["units_sold"],
                        percentage_change=units_chg,
                        detection_rule=f"Monthly units sold dropped more than {thresholds['volume_decline_warning_pct']:.0f}%",
                        candidate_severity=cand_sev,
                        explanation=(
                            f"Units sold dropped {abs(units_chg):.2f}% in {curr_m['month']} "
                            f"({prev_m['units_sold']} to {curr_m['units_sold']} units)."
                        ),
                        money_impact=rev_diff if curr_m["net_revenue"] < prev_m["net_revenue"] else 0.0,
                        thresholds=thresholds,
                        conflict_tags={"overall_revenue", f"month:{curr_m['month']}"},
                    )

    if mom_rev_drops == 0:
        _add_good_news_candidate(
            good_news_candidates,
            business_area="monthly",
            indicator="Consistent Monthly Revenue Trajectory",
            value=len(months),
            detail=(
                f"No monthly revenue drops over {thresholds['revenue_decline_warning_pct']:.0f}% "
                f"across {len(months)} complete month(s)."
            ),
            conflict_tags={"overall_revenue"},
        )
    if mom_margin_drops == 0 and any(m.get("profit_margin_pct") is not None for m in months):
        _add_good_news_candidate(
            good_news_candidates,
            business_area="monthly",
            indicator="Stable Monthly Profit Margins",
            value=len(months),
            detail=(
                f"No monthly profit margin drops over {thresholds['margin_decline_warning_pts']:.1f} points "
                f"across {len(months)} complete month(s)."
            ),
            conflict_tags={"overall_margin"},
        )


# ---------------------------------------------------------------------------
# Visualization Generator (Matplotlib)
# ---------------------------------------------------------------------------
def generate_performance_charts(
    kpi_result: dict[str, Any],
    detection_report: dict[str, Any],
    output_dir: str | Path = DEFAULT_VISUALIZATIONS_DIR,
    *,
    file_prefix: str = "",
) -> dict[str, str]:
    """Generate factual PNG charts from Module 1 KPIs and Module 2 findings."""
    out_path = Path(output_dir)
    out_path.mkdir(parents=True, exist_ok=True)
    prefix = f"{file_prefix}_" if file_prefix else ""
    saved: dict[str, str] = {}

    cost_available = bool(kpi_result.get("metadata", {}).get("cost_available", True))
    currency = detection_report.get("metadata", {}).get("currency", DEFAULT_CURRENCY)
    monthly = kpi_result.get("monthly_kpis", [])
    products = kpi_result.get("product_kpis", {}).get("by_product", [])
    categories = kpi_result.get("category_kpis", [])
    channels = kpi_result.get("channel_kpis", [])
    issues_by_sev = detection_report.get("issues_by_severity", {})
    all_issues = detection_report.get("issues", [])
    low_margin_line = detection_report.get("metadata", {}).get("thresholds_used", {}).get(
        "low_overall_margin_pct", 10.0
    )

    if monthly:
        months = [m["month"] for m in monthly]
        revs = [m["net_revenue"] for m in monthly]
        has_profs = cost_available and any(m.get("gross_profit") is not None for m in monthly)

        fig, ax = plt.subplots(figsize=(10, 5))
        ax.plot(months, revs, marker="o", linewidth=2, color="#1f77b4", label=f"Net Revenue ({currency})")
        if has_profs:
            profs = [m["gross_profit"] for m in monthly]
            ax.plot(months, profs, marker="s", linewidth=2, color="#2ca02c", label=f"Gross Profit ({currency})")
        ax.set_title("Monthly Net Revenue & Gross Profit Trend" if has_profs else "Monthly Net Revenue Trend")
        ax.set_xlabel("Month")
        ax.set_ylabel(f"Amount ({currency})")
        ax.grid(True, linestyle="--", alpha=0.4)
        ax.legend()
        plt.xticks(rotation=45, ha="right")
        fig.tight_layout()
        p1 = out_path / f"{prefix}monthly_revenue_profit_trend.png"
        fig.savefig(p1, dpi=140)
        plt.close(fig)
        saved["monthly_revenue_profit_trend"] = str(p1)

    if products:
        top_prods = products[:12]
        labels = [f"{p['product_id']} - {p['product_name'][:18]}" for p in top_prods]
        revs = [p["net_revenue"] for p in top_prods]
        has_profs = cost_available and any(p.get("gross_profit") is not None for p in top_prods)
        y = np.arange(len(labels))
        h = 0.38 if has_profs else 0.6

        fig, ax = plt.subplots(figsize=(10, max(4.5, len(labels) * 0.45)))
        if has_profs:
            profs = [float(p["gross_profit"] or 0.0) for p in top_prods]
            ax.barh(y - h / 2, revs, height=h, color="#1f77b4", label=f"Net Revenue ({currency})")
            prof_colors = ["#d62728" if v < 0 else "#2ca02c" for v in profs]
            ax.barh(y + h / 2, profs, height=h, color=prof_colors, label=f"Gross Profit ({currency})")
            ax.axvline(0, color="#333333", linewidth=0.8)
            ax.set_title("Product-Wise Net Revenue & Gross Profit Comparison")
        else:
            ax.barh(y, revs, height=h, color="#1f77b4", label=f"Net Revenue ({currency})")
            ax.set_title("Product-Wise Net Revenue Comparison (Cost Unavailable)")
        ax.set_yticks(y)
        ax.set_yticklabels(labels)
        ax.invert_yaxis()
        ax.set_xlabel(f"Amount ({currency})")
        ax.grid(True, axis="x", linestyle="--", alpha=0.4)
        ax.legend()
        fig.tight_layout()
        p2 = out_path / f"{prefix}product_revenue_profit_comparison.png"
        fig.savefig(p2, dpi=140)
        plt.close(fig)
        saved["product_revenue_profit_comparison"] = str(p2)

    if categories:
        cat_names = [c["category"] for c in categories]
        revs = [c["net_revenue"] for c in categories]
        has_profs = cost_available and any(c.get("gross_profit") is not None for c in categories)
        x = np.arange(len(cat_names))
        w = 0.36

        fig, ax = plt.subplots(figsize=(9, 5))
        if has_profs:
            profs = [float(c["gross_profit"] or 0.0) for c in categories]
            ax.bar(x - w / 2, revs, width=w, color="#1f77b4", label=f"Net Revenue ({currency})")
            ax.bar(x + w / 2, profs, width=w, color="#2ca02c", label=f"Gross Profit ({currency})")
            ax.set_title("Category-Wise Net Revenue & Gross Profit")
        else:
            ax.bar(x, revs, width=0.5, color="#1f77b4", label=f"Net Revenue ({currency})")
            ax.set_title("Category-Wise Net Revenue (Cost Unavailable)")
        ax.set_xticks(x)
        ax.set_xticklabels(cat_names, rotation=25, ha="right")
        ax.set_ylabel(f"Amount ({currency})")
        ax.grid(True, axis="y", linestyle="--", alpha=0.4)
        ax.legend()
        fig.tight_layout()
        p3 = out_path / f"{prefix}category_performance.png"
        fig.savefig(p3, dpi=140)
        plt.close(fig)
        saved["category_performance"] = str(p3)

    valid_margin_prods = [p for p in products if p.get("profit_margin_pct") is not None][:12]
    if valid_margin_prods:
        labels = [f"{p['product_id']} - {p['product_name'][:18]}" for p in valid_margin_prods]
        margins = [p["profit_margin_pct"] for p in valid_margin_prods]
        colors = [
            "#d62728" if m < 0 else ("#ff7f0e" if m < low_margin_line else "#2ca02c")
            for m in margins
        ]
        y = np.arange(len(labels))

        fig, ax = plt.subplots(figsize=(10, max(4.5, len(labels) * 0.42)))
        ax.barh(y, margins, color=colors)
        ax.axvline(low_margin_line, color="#d62728", linestyle="--", linewidth=1.2, label=f"Margin Floor ({low_margin_line}%)")
        ax.axvline(0, color="#333333", linewidth=0.8)
        ax.set_yticks(y)
        ax.set_yticklabels(labels)
        ax.invert_yaxis()
        ax.set_title("Product Profit Margin (%) Comparison")
        ax.set_xlabel("Profit Margin (%)")
        ax.grid(True, axis="x", linestyle="--", alpha=0.4)
        ax.legend()
        fig.tight_layout()
        p4 = out_path / f"{prefix}profit_margin_comparison.png"
        fig.savefig(p4, dpi=140)
        plt.close(fig)
        saved["profit_margin_comparison"] = str(p4)

    sev_labels = ["Critical", "Warning", "Informational"]
    sev_counts = [len(issues_by_sev.get(s, [])) for s in sev_labels]
    sev_colors = ["#d62728", "#ff7f0e", "#1f77b4"]
    area_labels = ["overall", "product", "category", "channel", "monthly"]
    area_counts = [sum(1 for i in all_issues if i["business_area"] == a) for a in area_labels]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.5, 4.5))
    ax1.bar(sev_labels, sev_counts, color=sev_colors)
    ax1.set_title("Detected Issues by Severity")
    ax1.set_ylabel("Issue Count")
    ax1.grid(True, axis="y", linestyle="--", alpha=0.4)

    ax2.bar([a.title() for a in area_labels], area_counts, color="#4c78a8")
    ax2.set_title("Detected Issues by Business Area")
    ax2.set_ylabel("Issue Count")
    ax2.grid(True, axis="y", linestyle="--", alpha=0.4)

    fig.suptitle("Performance Detection Problem Indicators")
    fig.tight_layout()
    p5 = out_path / f"{prefix}detected_problem_indicators.png"
    fig.savefig(p5, dpi=140)
    plt.close(fig)
    saved["detected_problem_indicators"] = str(p5)

    if channels:
        ch_names = [c["channel"] for c in channels]
        ch_revs = [c["net_revenue"] for c in channels]
        ch_rets = [c.get("return_rate_pct") or 0.0 for c in channels]
        fig, (cx1, cx2) = plt.subplots(1, 2, figsize=(11, 4.2))
        cx1.bar(ch_names, ch_revs, color="#1f77b4")
        cx1.set_title(f"Delivered Net Revenue by Channel ({currency})")
        cx1.set_ylabel(f"Amount ({currency})")
        cx1.grid(True, axis="y", linestyle="--", alpha=0.4)

        cx2.bar(ch_names, ch_rets, color="#ff7f0e")
        cx2.set_title("Return Rate (%) by Channel")
        cx2.set_ylabel("Return Rate (%)")
        cx2.grid(True, axis="y", linestyle="--", alpha=0.4)
        fig.tight_layout()
        p6 = out_path / f"{prefix}channel_performance.png"
        fig.savefig(p6, dpi=140)
        plt.close(fig)
        saved["channel_performance"] = str(p6)

    return saved


# ---------------------------------------------------------------------------
# Main Module 2 Coordinator
# ---------------------------------------------------------------------------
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
    cfg = _merge_thresholds(thresholds)
    cur = _resolve_currency(kpi_result if isinstance(kpi_result, dict) else {}, currency)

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
        _record_skipped_check(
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
        _record_skipped_check(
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
        _record_skipped_check(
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
            _record_skipped_check(
                skipped_keys,
                skipped_details,
                warnings,
                check_key="product_monthly_trends",
                missing_input=", ".join(missing_line_cols),
                reason=f"Missing column(s) {', '.join(missing_line_cols)}, so product monthly trends and channel discounts were skipped.",
            )
            _record_skipped_check(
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
        _record_skipped_check(
            skipped_keys,
            skipped_details,
            warnings,
            check_key="product_monthly_trends",
            missing_input="validated_df",
            reason="Line-level order rows were not provided, so per-product month-over-month declines were skipped.",
            add_warning=False,
        )
        _record_skipped_check(
            skipped_keys,
            skipped_details,
            warnings,
            check_key="category_monthly_trends",
            missing_input="validated_df",
            reason="Line-level order rows were not provided, so per-category month-over-month declines were skipped.",
            add_warning=False,
        )

    complete_months = _select_complete_months(
        monthly, enriched_included_df, cfg, skipped_keys, skipped_details, warnings
    )

    if len(complete_months) < int(cfg["min_months_for_trend"]):
        msg = (
            f"Only {len(complete_months)} complete month(s) of data were found (need at least "
            f"{cfg['min_months_for_trend']} months), so month-to-month trend checks were skipped."
        )
        for ck in ("overall_trends", "monthly_trends"):
            _record_skipped_check(
                skipped_keys,
                skipped_details,
                warnings,
                check_key=ck,
                missing_input="multi_month_history",
                reason=msg,
            )

    if len(complete_months) < int(cfg["min_months_for_slow_trend"]):
        _record_skipped_check(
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
        _record_skipped_check(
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

    store_baselines = _compute_store_baselines(
        kpi_result, enriched_all_df, order_status_available=order_status_available
    )

    builder = _IssueBuilder(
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
    good_news = _filter_conflicting_good_news(good_news_candidates, sorted_tags)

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
