"""Shared limits, formatting and severity rules for performance detection."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from config import (
    DEFAULT_CURRENCY,
    PERFORMANCE_DETECTION_SETTINGS,
)


SEVERITY_ORDER: dict[str, int] = {
    "Critical": 0,
    "Warning": 1,
    "Informational": 2,
}


def safe_rate_pct(part: float | None, whole: float | None) -> float | None:
    """Compute (part / whole) * 100 safely."""
    if part is None or whole is None or whole == 0:
        return None
    if not np.isfinite(part) or not np.isfinite(whole):
        return None
    return round(float((part / whole) * 100.0), 2)


def fmt_money(amount: float | None, currency: str) -> str:
    if amount is None or not np.isfinite(amount):
        return "Not available"
    return f"{amount:,.2f} {currency}"


def merge_thresholds(custom: dict[str, Any] | None) -> dict[str, Any]:
    merged = dict(PERFORMANCE_DETECTION_SETTINGS)
    if custom:
        merged.update(custom)
    return merged


def resolve_currency(kpi_result: dict[str, Any], currency: str | None) -> str:
    if currency and str(currency).strip():
        return str(currency).strip()
    meta_cur = kpi_result.get("metadata", {}).get("currency")
    if meta_cur and str(meta_cur).strip():
        return str(meta_cur).strip()
    return DEFAULT_CURRENCY


def robust_zscores(values: list[float]) -> list[float]:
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


def record_skipped_check(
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


def select_complete_months(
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
        record_skipped_check(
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


def assign_severity_by_impact(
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

    rev_risk_pct = safe_rate_pct(impact_abs, total_net_revenue) or 0.0
    profit_abs = (
        abs(float(total_gross_profit))
        if total_gross_profit is not None and float(total_gross_profit) != 0.0
        else None
    )
    profit_risk_pct = safe_rate_pct(impact_abs, profit_abs) if profit_abs is not None else None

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


def compute_store_baselines(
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
    store_discount_rate_pct = safe_rate_pct(total_discounts, gross_sales)

    store_return_rate_pct: float | None = None
    if order_status_available:
        if enriched_all_df is not None and not enriched_all_df.empty:
            total_orders = int(enriched_all_df["order_id"].nunique())
            ret_orders = int(
                enriched_all_df.loc[enriched_all_df["order_status_norm"] == "Returned", "order_id"].nunique()
            )
            store_return_rate_pct = safe_rate_pct(float(ret_orders), float(total_orders))
        else:
            sb = kpi_result.get("status_breakdown", [])
            if sb:
                total_orders = sum(int(r.get("orders", 0) or 0) for r in sb)
                ret_orders = sum(int(r.get("orders", 0) or 0) for r in sb if r.get("status") == "Returned")
                store_return_rate_pct = safe_rate_pct(float(ret_orders), float(total_orders))

    return {
        "store_margin_pct": float(store_margin_pct) if store_margin_pct is not None else None,
        "store_discount_rate_pct": store_discount_rate_pct,
        "store_return_rate_pct": store_return_rate_pct,
    }
