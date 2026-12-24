"""In-memory SQLite queries that total and compare sales lines."""

from __future__ import annotations

import sqlite3
from typing import Any

import numpy as np
import pandas as pd

from business_agent.safe_math import safe_pct_change


def _safe_share_pct(part: float, total: float) -> float | None:
    if total == 0 or not np.isfinite(part) or not np.isfinite(total):
        return None
    return round(float((part / total) * 100.0), 2)


def build_sql_connection(enriched_included_df: pd.DataFrame) -> sqlite3.Connection:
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


def sql_period_metrics(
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


def sql_segment_contributions(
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
            "percentage_change": safe_pct_change(curr_m, prev_m),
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


def sql_static_segment_breakdown(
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
