"""Compares price, cost and quantity between two periods, like for like."""

from __future__ import annotations

import sqlite3
from typing import Any

import pandas as pd

from business_agent.safe_math import safe_pct_change

MIN_SAME_PRODUCT_CHANGE_PCT = 1.0


def same_product_changes(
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


def build_factor_change(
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
        delta if is_percentage_points else safe_pct_change(curr_val, prev_val)
    )
    return {
        "previous": prev_val,
        "current": curr_val,
        "delta": delta,
        "percentage_change": pct_change,
    }
