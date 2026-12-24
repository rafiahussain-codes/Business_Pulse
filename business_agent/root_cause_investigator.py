"""Module 3: Root-Cause Investigation Module for BusinessPulse Analytics (Agent 2).

Investigates ONLY the performance problems detected by Module 2 using Python,
Pandas, NumPy, and in-memory SQLite SQL queries over Module 1's validated
line-item metrics. Distinguishes confirmed data observations from possible
contributing factors, never claims correlation proves causation, and explicitly
reports 'Insufficient data to determine.' when evidence is lacking.
"""

from __future__ import annotations

import calendar
import logging
import re
import sqlite3
from pathlib import Path
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from business_agent.kpi_calculator import (
    CHANNEL_COLUMN_CANDIDATES,
    calculate_line_metrics,
    filter_included_rows,
    validate_kpi_inputs,
)
from business_agent.performance_detector import DEFAULT_VISUALIZATIONS_DIR

logger = logging.getLogger(__name__)

_MONTH_PAIR_RE = re.compile(r"(\d{4}-\d{2})\s*->\s*(\d{4}-\d{2})")
_SINGLE_MONTH_RE = re.compile(r"^(\d{4}-\d{2})$")
_PRODUCT_ENTITY_RE = re.compile(r"^([^\s(]+)\s*\((.+?)\)(?:\s*\(\d{4}-\d{2}\s*->\s*\d{4}-\d{2}\))?$")
_CATEGORY_PERIOD_RE = re.compile(r"^(.+?)\s*\(\d{4}-\d{2}\s*->\s*\d{4}-\d{2}\)$")

CONCENTRATION_SINGLE_PRODUCT_SHARE_PCT = 70.0
MEANINGFUL_FACTOR_CHANGE_PCT = 5.0
MEANINGFUL_DISCOUNT_RATE_CHANGE_PTS = 2.0
MIN_SAME_PRODUCT_CHANGE_PCT = 1.0


# ---------------------------------------------------------------------------
# Safe Math & SQL Helpers
# ---------------------------------------------------------------------------
def _safe_pct_change(current: float | None, previous: float | None) -> float | None:
    if current is None or previous is None:
        return None
    if previous == 0 or not np.isfinite(current) or not np.isfinite(previous):
        return None
    return round(float(((current - previous) / abs(previous)) * 100.0), 2)


def _safe_share_pct(part: float, total: float) -> float | None:
    if total == 0 or not np.isfinite(part) or not np.isfinite(total):
        return None
    return round(float((part / total) * 100.0), 2)


def _build_sql_connection(enriched_included_df: pd.DataFrame) -> sqlite3.Connection:
    """Load enriched included line items into an in-memory SQLite table for SQL drill-downs."""
    conn = sqlite3.connect(":memory:")
    cols = [
        "order_id",
        "order_date",
        "order_month",
        "product_id",
        "product_name",
        "category",
        "quantity",
        "unit_price",
        "unit_cost",
        "discount",
        "gross_sales",
        "discount_amount",
        "net_revenue",
        "line_cost",
        "gross_profit",
    ]
    work = enriched_included_df.copy()
    if "unit_cost" not in work.columns:
        work["unit_cost"] = np.nan
    export_df = work[cols].copy()
    export_df["quantity"] = pd.to_numeric(export_df["quantity"]).astype(float)
    export_df["unit_price"] = pd.to_numeric(export_df["unit_price"]).astype(float)
    export_df["unit_cost"] = pd.to_numeric(export_df["unit_cost"], errors="coerce").astype(float)
    export_df["discount"] = pd.to_numeric(export_df["discount"]).astype(float)
    export_df.to_sql("sales_lines", conn, index=False, if_exists="replace")
    return conn


def _sql_period_metrics(
    conn: sqlite3.Connection,
    month: str | None = None,
    *,
    product_id: str | None = None,
    category: str | None = None,
) -> dict[str, Any]:
    """Query aggregated volume, price, cost, discount, revenue, and profit via SQL."""
    clauses: list[str] = []
    params: list[Any] = []
    if month is not None:
        clauses.append("order_month = ?")
        params.append(month)
    if product_id is not None:
        clauses.append("product_id = ?")
        params.append(product_id)
    if category is not None:
        clauses.append("category = ?")
        params.append(category)

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    query = f"""
        SELECT
            COUNT(*) AS line_count,
            COUNT(DISTINCT order_id) AS orders,
            COALESCE(SUM(quantity), 0.0) AS units,
            COALESCE(SUM(gross_sales), 0.0) AS gross_sales,
            COALESCE(SUM(discount_amount), 0.0) AS discount_amount,
            COALESCE(SUM(net_revenue), 0.0) AS net_revenue,
            COALESCE(SUM(line_cost), 0.0) AS total_cost,
            COALESCE(SUM(gross_profit), 0.0) AS gross_profit,
            MIN(order_date) AS min_date,
            MAX(order_date) AS max_date,
            COUNT(DISTINCT order_date) AS active_days
        FROM sales_lines
        {where_sql}
    """
    row = pd.read_sql_query(query, conn, params=params).iloc[0]
    units = float(row["units"])
    gross_sales = float(row["gross_sales"])
    discount_amount = float(row["discount_amount"])
    net_revenue = float(row["net_revenue"])
    total_cost = float(row["total_cost"])
    gross_profit = float(row["gross_profit"])

    return {
        "line_count": int(row["line_count"]),
        "orders": int(row["orders"]),
        "units": round(units, 2),
        "gross_sales": round(gross_sales, 2),
        "discount_amount": round(discount_amount, 2),
        "net_revenue": round(net_revenue, 2),
        "total_cost": round(total_cost, 2),
        "gross_profit": round(gross_profit, 2),
        "avg_unit_price": round(gross_sales / units, 2) if units > 0 else None,
        "avg_selling_price": round(net_revenue / units, 2) if units > 0 else None,
        "avg_unit_cost": round(total_cost / units, 2) if units > 0 else None,
        "discount_rate_pct": round((discount_amount / gross_sales) * 100.0, 2) if gross_sales > 0 else None,
        "profit_margin_pct": round((gross_profit / net_revenue) * 100.0, 2) if net_revenue != 0 else None,
        "min_date": row["min_date"],
        "max_date": row["max_date"],
        "active_days": int(row["active_days"]),
    }


def _sql_segment_contributions(
    conn: sqlite3.Connection,
    prev_month: str,
    curr_month: str,
    *,
    level: str,
    metric: str,
    category_filter: str | None = None,
    top_n: int = 5,
) -> list[dict[str, Any]]:
    """Calculate each product's or category's exact contribution to a period-over-period change via SQL."""
    metric_col = "net_revenue" if metric == "net_revenue" else "gross_profit"
    if level == "product":
        select_cols = "product_id, product_name, category"
        group_cols = "product_id, product_name, category"
    else:
        select_cols = "category"
        group_cols = "category"

    extra_where = "AND category = ?" if category_filter else ""
    params: list[Any] = [
        prev_month, curr_month,
        prev_month, curr_month,
        prev_month, curr_month,
        prev_month, curr_month,
        prev_month, curr_month,
    ]
    if category_filter:
        params.append(category_filter)

    query = f"""
        SELECT
            {select_cols},
            SUM(CASE WHEN order_month = ? THEN {metric_col} ELSE 0.0 END) AS prev_metric,
            SUM(CASE WHEN order_month = ? THEN {metric_col} ELSE 0.0 END) AS curr_metric,
            SUM(CASE WHEN order_month = ? THEN quantity ELSE 0.0 END) AS prev_units,
            SUM(CASE WHEN order_month = ? THEN quantity ELSE 0.0 END) AS curr_units,
            SUM(CASE WHEN order_month = ? THEN gross_sales ELSE 0.0 END) AS prev_gross,
            SUM(CASE WHEN order_month = ? THEN gross_sales ELSE 0.0 END) AS curr_gross,
            SUM(CASE WHEN order_month = ? THEN discount_amount ELSE 0.0 END) AS prev_disc,
            SUM(CASE WHEN order_month = ? THEN discount_amount ELSE 0.0 END) AS curr_disc,
            SUM(CASE WHEN order_month = ? THEN line_cost ELSE 0.0 END) AS prev_cost,
            SUM(CASE WHEN order_month = ? THEN line_cost ELSE 0.0 END) AS curr_cost
        FROM sales_lines
        WHERE order_month IN ('{prev_month}', '{curr_month}')
        {extra_where}
        GROUP BY {group_cols}
    """
    df = pd.read_sql_query(query, conn, params=params)
    if df.empty:
        return []

    df["delta"] = df["curr_metric"] - df["prev_metric"]
    total_delta = float(df["delta"].sum())

    records: list[dict[str, Any]] = []
    for row in df.itertuples(index=False):
        prev_m = float(row.prev_metric)
        curr_m = float(row.curr_metric)
        delta = float(row.delta)
        share = _safe_share_pct(delta, total_delta) if total_delta != 0 else None

        rec: dict[str, Any] = {
            "previous_value": round(prev_m, 2),
            "current_value": round(curr_m, 2),
            "delta": round(delta, 2),
            "percentage_change": _safe_pct_change(curr_m, prev_m),
            "contribution_share_pct": share,
            "previous_units": round(float(row.prev_units), 2),
            "current_units": round(float(row.curr_units), 2),
        }
        if level == "product":
            rec["product_id"] = str(row.product_id)
            rec["product_name"] = str(row.product_name)
            rec["category"] = str(row.category)
        else:
            rec["category"] = str(row.category)
        records.append(rec)

    # Sort primarily by largest contributor in the direction of total_delta (or largest absolute delta).
    if total_delta < 0:
        records.sort(key=lambda r: (r["delta"], -abs(r["delta"])))
    elif total_delta > 0:
        records.sort(key=lambda r: (-r["delta"], -abs(r["delta"])))
    else:
        records.sort(key=lambda r: -abs(r["delta"]))

    return records[:top_n]


def _sql_static_segment_breakdown(
    conn: sqlite3.Connection,
    *,
    level: str,
    sort_by: str = "gross_profit",
    ascending: bool = True,
    category_filter: str | None = None,
    product_id_filter: str | None = None,
    top_n: int = 5,
) -> list[dict[str, Any]]:
    """Query static product or category profitability & discount breakdown via SQL."""
    if level == "product":
        select_cols = "product_id, product_name, category"
        group_cols = "product_id, product_name, category"
    else:
        select_cols = "category"
        group_cols = "category"

    clauses: list[str] = []
    params: list[Any] = []
    if category_filter:
        clauses.append("category = ?")
        params.append(category_filter)
    if product_id_filter:
        clauses.append("product_id = ?")
        params.append(product_id_filter)
    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""

    query = f"""
        SELECT
            {select_cols},
            SUM(quantity) AS units,
            SUM(gross_sales) AS gross_sales,
            SUM(discount_amount) AS discount_amount,
            SUM(net_revenue) AS net_revenue,
            SUM(line_cost) AS total_cost,
            SUM(gross_profit) AS gross_profit
        FROM sales_lines
        {where_sql}
        GROUP BY {group_cols}
    """
    df = pd.read_sql_query(query, conn, params=params)
    if df.empty:
        return []

    records: list[dict[str, Any]] = []
    for row in df.itertuples(index=False):
        gross = float(row.gross_sales)
        net = float(row.net_revenue)
        disc = float(row.discount_amount)
        prof = float(row.gross_profit) if pd.notna(row.gross_profit) else None
        cost = float(row.total_cost) if pd.notna(row.total_cost) else None
        units = float(row.units)
        rec: dict[str, Any] = {
            "units": round(units, 2),
            "gross_sales": round(gross, 2),
            "discount_amount": round(disc, 2),
            "discount_rate_pct": round((disc / gross) * 100.0, 2) if gross > 0 else None,
            "net_revenue": round(net, 2),
            "total_cost": round(cost, 2) if cost is not None else None,
            "gross_profit": round(prof, 2) if prof is not None else None,
            "profit_margin_pct": round((prof / net) * 100.0, 2) if (prof is not None and net != 0) else None,
            "cost_to_price_ratio_pct": round((cost / gross) * 100.0, 2) if (cost is not None and gross > 0) else None,
        }
        if level == "product":
            rec["product_id"] = str(row.product_id)
            rec["product_name"] = str(row.product_name)
            rec["category"] = str(row.category)
        else:
            rec["category"] = str(row.category)
        records.append(rec)

    def _sort_key(r: dict[str, Any]) -> float:
        val = r.get(sort_by)
        if val is None:
            return float("inf") if ascending else float("-inf")
        return float(val)

    records.sort(key=_sort_key, reverse=not ascending)
    return records[:top_n]


# ---------------------------------------------------------------------------
# Period & Scope Parsing + Incomplete Month Check
# ---------------------------------------------------------------------------
def _parse_issue_scope(
    issue: dict[str, Any],
    available_months: list[str],
) -> dict[str, Any]:
    """Extract (prev_period, curr_period, product_id, category, affected_metric) from a Module 2 issue."""
    entity = str(issue.get("affected_entity") or "").strip()
    area = str(issue.get("business_area") or "").lower()
    name = str(issue.get("issue_name") or "")

    prev_period: str | None = None
    curr_period: str | None = None
    product_id: str | None = None
    category: str | None = None

    pair_match = _MONTH_PAIR_RE.search(entity)
    if pair_match:
        prev_period, curr_period = pair_match.group(1), pair_match.group(2)
    elif _SINGLE_MONTH_RE.match(entity):
        curr_period = entity
        if curr_period in available_months:
            idx = available_months.index(curr_period)
            if idx > 0:
                prev_period = available_months[idx - 1]
    elif len(available_months) >= 2:
        prev_period, curr_period = available_months[-2], available_months[-1]
    elif len(available_months) == 1:
        curr_period = available_months[0]

    if area == "product":
        pm = _PRODUCT_ENTITY_RE.match(entity)
        if pm:
            product_id = pm.group(1).strip()
    elif area == "category":
        cm = _CATEGORY_PERIOD_RE.match(entity)
        category = cm.group(1).strip() if cm else (entity or None)

    lower_name = name.lower()
    if "margin" in lower_name:
        metric = "profit_margin_pct"
    elif "discount" in lower_name:
        metric = "discount_amount"
    elif "profit" in lower_name:
        metric = "gross_profit"
    elif "order" in lower_name and "average" not in lower_name:
        metric = "orders"
    elif "unit" in lower_name:
        metric = "units"
    elif "average order value" in lower_name or "aov" in lower_name:
        metric = "average_order_value"
    else:
        metric = "net_revenue"

    return {
        "prev_period": prev_period,
        "curr_period": curr_period,
        "product_id": product_id,
        "category": category,
        "affected_metric": metric,
    }


def _check_incomplete_month_warning(
    prev_metrics: dict[str, Any],
    curr_metrics: dict[str, Any],
    prev_month: str,
    curr_month: str,
) -> str | None:
    """Warn if current month appears incomplete relative to calendar length and previous month."""
    curr_max = curr_metrics.get("max_date")
    prev_max = prev_metrics.get("max_date")
    if not curr_max or not prev_max:
        return None
    try:
        curr_year, curr_m = map(int, curr_month.split("-"))
        curr_days_in_cal = calendar.monthrange(curr_year, curr_m)[1]
        curr_max_day = int(str(curr_max).split("-")[2])
        prev_max_day = int(str(prev_max).split("-")[2])
    except (ValueError, IndexError):
        return None

    if curr_max_day < 20 and (prev_max_day - curr_max_day) >= 7 and curr_max_day < (curr_days_in_cal - 8):
        return (
            f"Incomplete month warning: {curr_month} only has data through {curr_max} "
            f"(day {curr_max_day}/{curr_days_in_cal}) compared with {prev_month} through {prev_max}. "
            "Period comparison may reflect partial-month coverage."
        )
    return None


def _same_product_changes(
    conn: sqlite3.Connection, prev_month: str, curr_month: str, category: str | None
) -> dict[str, float | None]:
    """Percent change in price and cost for the same products, using current quantities.

    An average across products also moves when customers buy different items, so it
    cannot show on its own that prices or costs changed.
    """
    category_sql = "AND category = ?" if category is not None else ""
    query = f"""
        SELECT product_id, order_month, SUM(quantity) AS units,
               SUM(gross_sales) / SUM(quantity) AS price, SUM(line_cost) / SUM(quantity) AS cost
        FROM sales_lines WHERE order_month IN (?, ?) {category_sql}
        GROUP BY product_id, order_month
    """
    params = [prev_month, curr_month] + ([category] if category is not None else [])
    rows = pd.read_sql_query(query, conn, params=params)
    before = rows[rows["order_month"] == prev_month].set_index("product_id")
    now = rows[rows["order_month"] == curr_month].set_index("product_id")
    common = before.index.intersection(now.index)
    result: dict[str, float | None] = {"price": None, "cost": None}
    for key in result:
        old = float((now.loc[common, "units"] * before.loc[common, key]).sum())
        new = float((now.loc[common, "units"] * now.loc[common, key]).sum())
        result[key] = round((new / old - 1) * 100, 2) if old > 0 else None
    return result


def _is_standing_issue(issue: dict[str, Any]) -> bool:
    """True for problems about a level (such as a low margin) and not a change over time."""
    return (
        str(issue.get("business_area")).lower() in ("product", "category", "channel")
        and str(issue.get("issue_name")).startswith(("Low ", "Weak ", "High "))
        and "->" not in str(issue.get("affected_entity"))
    )


def _build_factor_change(
    prev_val: float | None,
    curr_val: float | None,
    *,
    is_percentage_points: bool = False,
) -> dict[str, Any]:
    delta = (
        round(float(curr_val - prev_val), 2)
        if prev_val is not None and curr_val is not None
        else None
    )
    pct_change = (
        delta if is_percentage_points else _safe_pct_change(curr_val, prev_val)
    )
    return {
        "previous": prev_val,
        "current": curr_val,
        "delta": delta,
        "percentage_change": pct_change,
    }


# ---------------------------------------------------------------------------
# Core Per-Issue Investigation Logic
# ---------------------------------------------------------------------------
DRIVER_LABELS: dict[str, str] = {
    "product_mix": "A different mix of products",
    "selling_price": "Selling prices",
    "discounts": "Discounts",
    "unit_cost": "Product costs",
}


def investigate_recent_change(
    issue: dict[str, Any], recent: dict[str, Any], included_df: pd.DataFrame
) -> dict[str, Any]:
    """Explain a recent-period issue from the exact comparison Module 2 already made."""
    now, before = recent["recent"], recent["baseline"]
    size = len(recent["recent_months"])
    drivers = recent["margin_drivers"]
    is_revenue = issue["issue_name"] == "Recent Revenue Is Down"
    metric = "net_revenue" if is_revenue else "profit_margin_pct"

    def average(totals: dict[str, Any], key: str) -> float:
        return round(totals["net_revenue"] / totals[key], 2) if totals[key] else 0.0

    qty = _build_factor_change(float(before["units"]), float(now["units"]))
    price = _build_factor_change(average(before, "units"), average(now, "units"))
    rate = _build_factor_change(before["discount_rate_pct"], now["discount_rate_pct"], is_percentage_points=True)

    factors: list[str] = []
    if is_revenue:
        change = _build_factor_change(before["net_revenue_per_month"], now["net_revenue_per_month"])
        evidence = [
            f"Units sold: {before['units']:,} before, {now['units']:,} now.",
            f"Orders: {before['orders']:,} before, {now['orders']:,} now.",
            f"Average amount received per unit: {average(before, 'units'):,.2f} before, {average(now, 'units'):,.2f} now.",
        ]
        if now["units"] < before["units"]:
            factors.append(f"Fewer units were sold ({qty['percentage_change']:+.1f}%).")
        if average(now, "units") < average(before, "units"):
            factors.append(f"Less money was received per unit ({price['percentage_change']:+.1f}%).")
    else:
        change = _build_factor_change(
            before["profit_margin_pct"], now["profit_margin_pct"], is_percentage_points=True
        )
        evidence = [
            f"{DRIVER_LABELS[d['driver']]}: {d['margin_effect_points']:+.2f} margin points." for d in drivers
        ]
        own = issue.get("driver")
        candidates = [own] if own else [d for d in drivers if d["margin_effect_points"] <= -1]
        lowering = sorted(candidates, key=lambda d: d["margin_effect_points"])
        for d in lowering:
            factors.append(
                f"{DRIVER_LABELS[d['driver']]} lowered the margin by {abs(d['margin_effect_points']):.1f} points."
            )

    by_product = (
        included_df[included_df["order_month"].isin(recent["recent_months"] + recent["baseline_months"])]
        .assign(period=lambda d: d["order_month"].isin(recent["recent_months"]).map({True: "current", False: "previous"}))
        .pivot_table(
            index=["product_id", "product_name"], columns="period",
            values="net_revenue" if is_revenue else "gross_profit", aggfunc="sum", fill_value=0.0,
        )
        .reset_index()
    )
    by_product["delta"] = by_product["current"] - by_product["previous"]
    top = by_product[by_product["delta"] < 0].nsmallest(5, "delta").round(2)

    return {
        "issue_id": issue.get("issue_id"),
        "original_detected_problem": issue["issue_name"],
        "affected_metric": metric,
        "current_period": f"{recent['recent_months'][0]} to {recent['recent_months'][-1]}",
        "previous_period": f"{recent['baseline_months'][0]} to {recent['baseline_months'][-1]}",
        "actual_change": change,
        "main_contributing_products": top.to_dict("records"),
        "main_contributing_categories": [],
        "relevant_quantity_changes": qty,
        "relevant_price_changes": price,
        "relevant_cost_changes": {
            "previous": None, "current": None, "delta": None,
            "percentage_change": next((d["change_pct"] for d in drivers if d["driver"] == "unit_cost"), None),
        },
        "relevant_discount_changes": {
            "amount": {"previous": None, "current": None, "delta": None, "percentage_change": None},
            "rate_pct": rate,
        },
        "evidence": evidence,
        "possible_contributing_factors": factors or ["Insufficient data to determine."],
        "confidence_level": "High" if factors else "Insufficient",
        "missing_information_or_limitations": [
            f"Compares {size} complete month(s) with {recent['basis_label']}. The sales file does not show why "
            "customers, suppliers or competitors behaved differently."
            + (" Seasonal effects may play a part." if recent["basis"] == "previous_months" else "")
        ],
    }


def investigate_single_issue(
    issue: dict[str, Any],
    conn: sqlite3.Connection,
    available_months: list[str],
    store_metrics: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Investigate one Module 2 detected issue using SQL + Pandas period and segment analysis."""
    scope = _parse_issue_scope(issue, available_months)
    prev_period = scope["prev_period"]
    curr_period = scope["curr_period"]
    product_id = scope["product_id"]
    category = scope["category"]
    metric = scope["affected_metric"]
    area = str(issue.get("business_area") or "").lower()
    issue_name = str(issue.get("issue_name") or "")

    evidence: list[str] = []
    possible_factors: list[str] = []
    limitations: list[str] = [
        "Transactional sales data only: external factors (competitor pricing, marketing campaigns, stockouts, or seasonal demand shifts) are not observable in this dataset."
    ]

    standing = _is_standing_issue(issue)
    has_comparable_periods = prev_period is not None and curr_period is not None and not standing
    if standing:
        prev_period, curr_period = None, "Whole period"
    prev_m: dict[str, Any] = {}
    curr_m: dict[str, Any] = {}

    if has_comparable_periods:
        prev_m = _sql_period_metrics(conn, prev_period, product_id=product_id, category=category)
        curr_m = _sql_period_metrics(conn, curr_period, product_id=product_id, category=category)
        if prev_m["line_count"] == 0 or curr_m["line_count"] == 0:
            has_comparable_periods = False
            limitations.append(
                f"Insufficient comparable period records for scope "
                f"(prev={prev_period}: {prev_m['line_count']} row(s), curr={curr_period}: {curr_m['line_count']} row(s))."
            )
        else:
            inc_warn = _check_incomplete_month_warning(prev_m, curr_m, prev_period, curr_period)
            if inc_warn:
                limitations.append(inc_warn)
    elif standing:
        limitations.append("Compares the whole period in the file with the store average.")
    else:
        limitations.append(
            f"Only {len(available_months)} month(s) of history available; period-over-period comparison is not possible."
        )

    # Full-scope static metrics (always available even with 1 month)
    full_m = _sql_period_metrics(conn, None, product_id=product_id, category=category)

    # Actual change block
    if has_comparable_periods:
        if metric == "profit_margin_pct":
            actual_change = _build_factor_change(
                prev_m["profit_margin_pct"], curr_m["profit_margin_pct"], is_percentage_points=True
            )
        elif metric == "discount_amount":
            actual_change = _build_factor_change(prev_m["discount_amount"], curr_m["discount_amount"])
        elif metric == "gross_profit":
            actual_change = _build_factor_change(prev_m["gross_profit"], curr_m["gross_profit"])
        elif metric == "orders":
            actual_change = _build_factor_change(float(prev_m["orders"]), float(curr_m["orders"]))
        elif metric == "units":
            actual_change = _build_factor_change(prev_m["units"], curr_m["units"])
        elif metric == "average_order_value":
            prev_aov = round(prev_m["net_revenue"] / prev_m["orders"], 2) if prev_m["orders"] > 0 else None
            curr_aov = round(curr_m["net_revenue"] / curr_m["orders"], 2) if curr_m["orders"] > 0 else None
            actual_change = _build_factor_change(prev_aov, curr_aov)
        else:
            actual_change = _build_factor_change(prev_m["net_revenue"], curr_m["net_revenue"])
    else:
        actual_change = {
            "previous": issue.get("previous_value"),
            "current": issue.get("current_value"),
            "delta": None,
            "percentage_change": issue.get("percentage_change"),
        }

    # Quantity, price, cost, and discount changes
    if has_comparable_periods:
        qty_changes = _build_factor_change(prev_m["units"], curr_m["units"])
        price_changes = _build_factor_change(prev_m["avg_unit_price"], curr_m["avg_unit_price"])
        cost_changes = _build_factor_change(prev_m["avg_unit_cost"], curr_m["avg_unit_cost"])
        discount_changes = {
            "amount": _build_factor_change(prev_m["discount_amount"], curr_m["discount_amount"]),
            "rate_pct": _build_factor_change(
                prev_m["discount_rate_pct"], curr_m["discount_rate_pct"], is_percentage_points=True
            ),
        }
    else:
        qty_changes = {"previous": None, "current": full_m["units"], "delta": None, "percentage_change": None}
        price_changes = {"previous": None, "current": full_m["avg_unit_price"], "delta": None, "percentage_change": None}
        cost_changes = {"previous": None, "current": full_m["avg_unit_cost"], "delta": None, "percentage_change": None}
        discount_changes = {
            "amount": {"previous": None, "current": full_m["discount_amount"], "delta": None, "percentage_change": None},
            "rate_pct": {"previous": None, "current": full_m["discount_rate_pct"], "delta": None, "percentage_change": None},
        }

    # Main contributing products & categories
    contrib_metric = "gross_profit" if metric in ("gross_profit", "profit_margin_pct") else "net_revenue"
    main_products: list[dict[str, Any]] = []
    main_categories: list[dict[str, Any]] = []

    if has_comparable_periods and product_id is None:
        main_products = _sql_segment_contributions(
            conn,
            prev_period,
            curr_period,
            level="product",
            metric=contrib_metric,
            category_filter=category,
            top_n=5,
        )
        if category is None:
            main_categories = _sql_segment_contributions(
                conn,
                prev_period,
                curr_period,
                level="category",
                metric=contrib_metric,
                top_n=5,
            )
    else:
        # Static breakdown for single-period, negative-profit, low-margin, or discount issues
        sort_field = "discount_rate_pct" if metric == "discount_amount" else (
            "profit_margin_pct" if metric == "profit_margin_pct" else "gross_profit"
        )
        asc = sort_field != "discount_rate_pct"
        main_products = _sql_static_segment_breakdown(
            conn,
            level="product",
            sort_by=sort_field,
            ascending=asc,
            category_filter=category,
            product_id_filter=product_id,
            top_n=5,
        )
        if category is None and product_id is None:
            main_categories = _sql_static_segment_breakdown(
                conn,
                level="category",
                sort_by=sort_field,
                ascending=asc,
                top_n=5,
            )

    # -----------------------------------------------------------------------
    # Synthesize Evidence & Possible Contributing Factors (never claim causation)
    # -----------------------------------------------------------------------
    if has_comparable_periods:
        qty_pct = qty_changes["percentage_change"]
        price_pct = price_changes["percentage_change"]
        cost_pct = cost_changes["percentage_change"]
        disc_rate_pts = discount_changes["rate_pct"]["delta"]
        same_price_pct, same_cost_pct = price_pct, cost_pct
        if product_id is None:
            same = _same_product_changes(conn, prev_period, curr_period, category)
            same_price_pct, same_cost_pct = same["price"], same["cost"]
            moved = [p for p in (price_pct, cost_pct) if p is not None and abs(p) >= MEANINGFUL_FACTOR_CHANGE_PCT]
            steady = all(p is None or abs(p) < MIN_SAME_PRODUCT_CHANGE_PCT for p in (same_price_pct, same_cost_pct))
            if moved and steady:
                evidence.append("Prices and costs of the same products did not change; customers bought different items.")
                if metric in ("net_revenue", "gross_profit", "profit_margin_pct", "average_order_value"):
                    possible_factors.append("Customers bought a different mix of products.")
        disc_amt_pct = discount_changes["amount"]["percentage_change"]

        if qty_pct is not None and abs(qty_pct) >= MEANINGFUL_FACTOR_CHANGE_PCT:
            direction = "decreased" if qty_pct < 0 else "increased"
            evidence.append(
                f"Sales quantity {direction} by {qty_pct:+.2f}% "
                f"({qty_changes['previous']} -> {qty_changes['current']} units)."
            )
            if qty_pct < 0 and metric in ("net_revenue", "gross_profit", "units", "orders"):
                possible_factors.append(
                    f"Lower sales quantity ({qty_pct:+.2f}%) is associated with the {metric.replace('_', ' ')} decline."
                )

        if price_pct is not None and abs(price_pct) >= MEANINGFUL_FACTOR_CHANGE_PCT:
            direction = "decreased" if price_pct < 0 else "increased"
            evidence.append(
                f"Average unit selling price {direction} by {price_pct:+.2f}% "
                f"({price_changes['previous']} -> {price_changes['current']})."
            )
            if price_pct < 0 and (same_price_pct or 0) <= -MIN_SAME_PRODUCT_CHANGE_PCT and metric in ("net_revenue", "gross_profit", "profit_margin_pct", "average_order_value"):
                possible_factors.append(
                    f"Lower average selling prices ({same_price_pct:+.2f}% for the same products) are associated with reduced {metric.replace('_', ' ')}."
                )

        if cost_pct is not None and abs(cost_pct) >= MEANINGFUL_FACTOR_CHANGE_PCT:
            direction = "increased" if cost_pct > 0 else "decreased"
            evidence.append(
                f"Average unit cost {direction} by {cost_pct:+.2f}% "
                f"({cost_changes['previous']} -> {cost_changes['current']})."
            )
            if cost_pct > 0 and (same_cost_pct or 0) >= MIN_SAME_PRODUCT_CHANGE_PCT and metric in ("gross_profit", "profit_margin_pct"):
                possible_factors.append(
                    f"Higher unit costs ({same_cost_pct:+.2f}% for the same products) directly reduced profitability."
                )

        if disc_rate_pts is not None and abs(disc_rate_pts) >= MEANINGFUL_DISCOUNT_RATE_CHANGE_PTS:
            direction = "increased" if disc_rate_pts > 0 else "decreased"
            evidence.append(
                f"Discount rate {direction} by {disc_rate_pts:+.2f} percentage points "
                f"({discount_changes['rate_pct']['previous']}% -> {discount_changes['rate_pct']['current']}%)."
            )
            if disc_rate_pts > 0 and metric in ("net_revenue", "gross_profit", "profit_margin_pct", "discount_amount"):
                possible_factors.append(
                    f"Increased discounting (+{disc_rate_pts:.2f} pts) reduced net revenue realization and profit margin."
                )
        elif disc_amt_pct is not None and disc_amt_pct > 25.0 and metric == "discount_amount":
            evidence.append(
                f"Total discount deductions rose {disc_amt_pct:+.2f}% "
                f"({discount_changes['amount']['previous']} -> {discount_changes['amount']['current']})."
            )
            possible_factors.append(
                f"Higher discount deductions (+{disc_amt_pct:.2f}%) increased promotional spend."
            )

        # Product concentration check (for overall, monthly, or category declines)
        if main_products and actual_change.get("delta") is not None and actual_change["delta"] < 0:
            top_p = main_products[0]
            share = top_p.get("contribution_share_pct")
            if share is not None and share >= CONCENTRATION_SINGLE_PRODUCT_SHARE_PCT:
                p_label = f"{top_p['product_id']} ({top_p['product_name']})"
                evidence.append(
                    f"Product {p_label} accounted for {share:.2f}% of the change "
                    f"(delta: {top_p['delta']:+,.2f})."
                )
                possible_factors.append(
                    f"Decline is concentrated in a single product: {p_label} ({share:.2f}% share of decline)."
                )
            else:
                declining_prods = [p for p in main_products if p.get("delta", 0) < 0]
                if len(declining_prods) >= 2:
                    names = ", ".join(f"{p['product_id']} ({p['delta']:+,.2f})" for p in declining_prods[:3])
                    evidence.append(
                        f"Decline is spread across {len(declining_prods)} product(s): {names}."
                    )
                    possible_factors.append(
                        f"Decline is spread across multiple products ({len(declining_prods)} contributing products)."
                    )

        if main_categories and actual_change.get("delta") is not None and actual_change["delta"] < 0:
            top_c = main_categories[0]
            c_share = top_c.get("contribution_share_pct")
            if c_share is not None and c_share > 0:
                evidence.append(
                    f"Category '{top_c['category']}' contributed {c_share:.2f}% of the total change "
                    f"(delta: {top_c['delta']:+,.2f})."
                )

    # Static profitability / discount / margin evidence (works even with 1 month!)
    if "negative" in issue_name.lower() or "margin" in issue_name.lower() or "discount" in issue_name.lower():
        if full_m["avg_unit_cost"] is not None and full_m["avg_selling_price"] is not None:
            if full_m["avg_unit_cost"] > full_m["avg_selling_price"]:
                evidence.append(
                    f"Average unit cost ({full_m['avg_unit_cost']:,.2f}) exceeds average net selling price "
                    f"({full_m['avg_selling_price']:,.2f}), producing negative unit economics."
                )
                possible_factors.append(
                    "Unit cost exceeds net selling price after discounts, directly causing negative gross profit."
                )
            elif full_m["avg_unit_price"] and (full_m["avg_unit_cost"] / full_m["avg_unit_price"]) >= 0.75:
                ratio = round((full_m["avg_unit_cost"] / full_m["avg_unit_price"]) * 100.0, 2)
                evidence.append(
                    f"High unit cost-to-price ratio ({ratio:.2f}%: cost {full_m['avg_unit_cost']:,.2f} vs "
                    f"price {full_m['avg_unit_price']:,.2f})."
                )
                possible_factors.append(
                    f"High unit cost relative to selling price ({ratio:.2f}% cost ratio) compresses profit margin."
                )

        if full_m["discount_rate_pct"] is not None and full_m["discount_rate_pct"] >= 15.0:
            evidence.append(
                f"Discounts deduct {full_m['discount_amount']:,.2f} "
                f"({full_m['discount_rate_pct']:.2f}% of gross sales {full_m['gross_sales']:,.2f})."
            )
            possible_factors.append(
                f"High discount level ({full_m['discount_rate_pct']:.2f}% of gross sales) is associated with compressed margins."
            )

    # A weak product, category or channel: compare its cost and discounts with the whole store.
    if standing and store_metrics and ("margin" in issue_name.lower() or "discount" in issue_name.lower()):
        store_m = store_metrics
        if full_m["avg_unit_cost"] and full_m["avg_unit_price"] and store_m["avg_unit_cost"] and store_m["avg_unit_price"]:
            own_cost = full_m["avg_unit_cost"] / full_m["avg_unit_price"] * 100
            store_cost = store_m["avg_unit_cost"] / store_m["avg_unit_price"] * 100
            evidence.append(
                f"Product cost is {own_cost:.1f}% of the list price here, compared with {store_cost:.1f}% across the store."
            )
            if own_cost - store_cost >= 3:
                possible_factors.append(
                    f"It costs more to buy relative to its price: {own_cost:.1f}% of the list price, "
                    f"compared with {store_cost:.1f}% across the store."
                )
        own_disc, store_disc = full_m["discount_rate_pct"], store_m["discount_rate_pct"]
        if own_disc is not None and store_disc is not None and own_disc - store_disc >= 2:
            possible_factors.append(
                f"It is discounted more: {own_disc:.1f}% of sales, compared with {store_disc:.1f}% across the store."
            )

    # Confidence level & explicit 'Insufficient data to determine.' fallback
    if not possible_factors:
        possible_factors.append("Insufficient data to determine.")
        confidence_level = "Insufficient"
        limitations.append(
            "No single internal transactional driver (quantity, price, cost, or discount) met materiality "
            "thresholds or sufficient historical depth to explain this issue."
        )
    elif not has_comparable_periods:
        confidence_level = "Medium" if evidence else "Insufficient"
    elif any("Incomplete month warning" in lim for lim in limitations):
        confidence_level = "Low"
    elif len(possible_factors) == 1:
        confidence_level = "High"
    else:
        confidence_level = "Medium"

    return {
        "issue_id": issue.get("issue_id"),
        "original_detected_problem": issue_name,
        "affected_metric": metric,
        "current_period": curr_period,
        "previous_period": prev_period,
        "actual_change": actual_change,
        "main_contributing_products": main_products,
        "main_contributing_categories": main_categories,
        "relevant_quantity_changes": qty_changes,
        "relevant_price_changes": price_changes,
        "relevant_cost_changes": cost_changes,
        "relevant_discount_changes": discount_changes,
        "evidence": evidence,
        "possible_contributing_factors": possible_factors,
        "confidence_level": confidence_level,
        "missing_information_or_limitations": limitations,
    }


# ---------------------------------------------------------------------------
# Visualization Generator (Matplotlib)
# ---------------------------------------------------------------------------
def generate_investigation_charts(
    conn: sqlite3.Connection,
    investigations: list[dict[str, Any]],
    available_months: list[str],
    output_dir: str | Path = DEFAULT_VISUALIZATIONS_DIR,
    *,
    file_prefix: str = "",
) -> dict[str, str]:
    """Generate factual investigation PNG charts in reports/visualizations/."""
    out_path = Path(output_dir)
    out_path.mkdir(parents=True, exist_ok=True)
    prefix = f"{file_prefix}_" if file_prefix else ""
    saved: dict[str, str] = {}

    # 1. Product contribution to revenue change (latest vs previous month if >= 2 months)
    if len(available_months) >= 2:
        prev_m, curr_m = available_months[-2], available_months[-1]
        prod_rev = _sql_segment_contributions(
            conn, prev_m, curr_m, level="product", metric="net_revenue", top_n=10
        )
        if prod_rev:
            labels = [f"{p['product_id']} - {p['product_name'][:16]}" for p in prod_rev]
            deltas = [p["delta"] for p in prod_rev]
            colors = ["#d62728" if d < 0 else "#2ca02c" for d in deltas]
            y = np.arange(len(labels))
            fig, ax = plt.subplots(figsize=(10, max(4.2, len(labels) * 0.42)))
            ax.barh(y, deltas, color=colors)
            ax.axvline(0, color="#333333", linewidth=0.9)
            ax.set_yticks(y)
            ax.set_yticklabels(labels)
            ax.invert_yaxis()
            ax.set_title(f"Product Contribution to Revenue Change ({prev_m} -> {curr_m})")
            ax.set_xlabel("Net Revenue Delta")
            ax.grid(True, axis="x", linestyle="--", alpha=0.4)
            fig.tight_layout()
            p1 = out_path / f"{prefix}rc_product_contribution_revenue.png"
            fig.savefig(p1, dpi=140)
            plt.close(fig)
            saved["product_contribution_revenue"] = str(p1)

        # 2. Category contribution to profit change
        cat_prof = _sql_segment_contributions(
            conn, prev_m, curr_m, level="category", metric="gross_profit", top_n=10
        )
        if cat_prof:
            labels = [c["category"] for c in cat_prof]
            deltas = [c["delta"] for c in cat_prof]
            colors = ["#d62728" if d < 0 else "#2ca02c" for d in deltas]
            x = np.arange(len(labels))
            fig, ax = plt.subplots(figsize=(9, 4.8))
            ax.bar(x, deltas, color=colors)
            ax.axhline(0, color="#333333", linewidth=0.9)
            ax.set_xticks(x)
            ax.set_xticklabels(labels, rotation=25, ha="right")
            ax.set_title(f"Category Contribution to Profit Change ({prev_m} -> {curr_m})")
            ax.set_ylabel("Gross Profit Delta")
            ax.grid(True, axis="y", linestyle="--", alpha=0.4)
            fig.tight_layout()
            p2 = out_path / f"{prefix}rc_category_contribution_profit.png"
            fig.savefig(p2, dpi=140)
            plt.close(fig)
            saved["category_contribution_profit"] = str(p2)

        # 3. Quantity vs Revenue % changes by product
        if prod_rev:
            labels = [f"{p['product_id']}" for p in prod_rev]
            qty_pcts = [_safe_pct_change(p["current_units"], p["previous_units"]) or 0.0 for p in prod_rev]
            rev_pcts = [p["percentage_change"] or 0.0 for p in prod_rev]
            x = np.arange(len(labels))
            w = 0.36
            fig, ax = plt.subplots(figsize=(10, 4.8))
            ax.bar(x - w / 2, qty_pcts, width=w, color="#1f77b4", label="Quantity % Change")
            ax.bar(x + w / 2, rev_pcts, width=w, color="#ff7f0e", label="Revenue % Change")
            ax.axhline(0, color="#333333", linewidth=0.9)
            ax.set_xticks(x)
            ax.set_xticklabels(labels, rotation=25, ha="right")
            ax.set_title(f"Quantity vs Net Revenue % Change ({prev_m} -> {curr_m})")
            ax.set_ylabel("% Change")
            ax.grid(True, axis="y", linestyle="--", alpha=0.4)
            ax.legend()
            fig.tight_layout()
            p3 = out_path / f"{prefix}rc_quantity_vs_revenue_changes.png"
            fig.savefig(p3, dpi=140)
            plt.close(fig)
            saved["quantity_vs_revenue_changes"] = str(p3)

    # 4. Discount rate vs Profit margin comparison across products
    static_prods = _sql_static_segment_breakdown(
        conn, level="product", sort_by="gross_profit", ascending=True, top_n=12
    )
    if static_prods:
        valid = [p for p in static_prods if p["discount_rate_pct"] is not None and p["profit_margin_pct"] is not None]
        if valid:
            disc_rates = [p["discount_rate_pct"] for p in valid]
            margins = [p["profit_margin_pct"] for p in valid]
            fig, ax = plt.subplots(figsize=(9, 5))
            ax.scatter(disc_rates, margins, s=80, color="#1f77b4", alpha=0.85, edgecolors="#222222")
            for p in valid:
                ax.annotate(
                    p["product_id"],
                    (p["discount_rate_pct"], p["profit_margin_pct"]),
                    textcoords="offset points",
                    xytext=(5, 4),
                    fontsize=8,
                )
            ax.axhline(0, color="#d62728", linestyle="--", linewidth=0.9)
            ax.set_title("Product Discount Rate (%) vs Profit Margin (%)")
            ax.set_xlabel("Discount Rate (% of Gross Sales)")
            ax.set_ylabel("Profit Margin (%)")
            ax.grid(True, linestyle="--", alpha=0.4)
            fig.tight_layout()
            p4 = out_path / f"{prefix}rc_discount_vs_profit.png"
            fig.savefig(p4, dpi=140)
            plt.close(fig)
            saved["discount_vs_profit"] = str(p4)

        # 5. Product-level profit margin comparison
        valid_m = [p for p in static_prods if p["profit_margin_pct"] is not None]
        if valid_m:
            labels = [f"{p['product_id']} - {p['product_name'][:16]}" for p in valid_m]
            margins = [p["profit_margin_pct"] for p in valid_m]
            colors = ["#d62728" if m < 0 else ("#ff7f0e" if m < 10.0 else "#2ca02c") for m in margins]
            y = np.arange(len(labels))
            fig, ax = plt.subplots(figsize=(10, max(4.2, len(labels) * 0.42)))
            ax.barh(y, margins, color=colors)
            ax.axvline(10.0, color="#d62728", linestyle="--", linewidth=1.1, label="10% Low-Margin Reference")
            ax.axvline(0, color="#333333", linewidth=0.8)
            ax.set_yticks(y)
            ax.set_yticklabels(labels)
            ax.invert_yaxis()
            ax.set_title("Product-Level Profit Margin (%) Comparison")
            ax.set_xlabel("Profit Margin (%)")
            ax.grid(True, axis="x", linestyle="--", alpha=0.4)
            ax.legend()
            fig.tight_layout()
            p5 = out_path / f"{prefix}rc_product_profit_margin.png"
            fig.savefig(p5, dpi=140)
            plt.close(fig)
            saved["product_profit_margin"] = str(p5)

    return saved


# ---------------------------------------------------------------------------
# Main Module 3 Entry Point
# ---------------------------------------------------------------------------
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
    channel_conn = _build_sql_connection(rows if not rows.empty else included_df)
    try:
        return investigate_single_issue(issue, channel_conn, available_months, store_metrics)
    finally:
        channel_conn.close()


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
    conn = _build_sql_connection(included_df)
    store_metrics = _sql_period_metrics(conn)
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
