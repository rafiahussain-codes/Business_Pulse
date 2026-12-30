"""The What if page: one month of results before and after a change."""

from __future__ import annotations

from typing import Any

import pandas as pd

from backend.analysis import Analysis, focus_months, month_rows
from backend.plain_text import money, month_range
from business_agent.what_if_simulator import simulate_scenario

LIMITS = {"price": (-20, 20), "discount": (-100, 100), "quantity": (-30, 30), "cost": (-20, 20)}


def options(analysis: Analysis) -> dict[str, Any] | None:
    """What can be tried. None when the file has no product cost."""
    if not analysis.has_cost:
        return None
    months = focus_months(analysis)
    rows = month_rows(analysis.rows, months)
    delivered = rows[rows["order_status"] == "Delivered"] if "order_status" in rows else rows
    sold = set(delivered["product_id"].astype(str))
    products = [
        {"id": str(p["product_id"]), "name": str(p["product_name"])}
        for p in analysis.kpis["product_kpis"]["by_product"]
        if str(p["product_id"]) in sold
    ]
    return {"period": month_range(months), "products": products}


def _view(results: dict[str, Any], months: int) -> dict[str, float | None]:
    return {
        "sales": round(results["revenue"] / months),
        "cost": round(results["total_cost"] / months),
        "profit": round(results["gross_profit"] / months),
        "kept": None if results["profit_margin_pct"] is None else round(results["profit_margin_pct"], 1),
    }


def _sentence(difference: float, currency: str, changed: bool) -> str:
    if not changed:
        return "This is today. Move a slider."
    if abs(difference) < 1:
        return "The same as today"
    return f"{money(abs(difference), currency)} {'more' if difference > 0 else 'less'} than today"


def try_change(
    rows: pd.DataFrame,
    metadata: dict[str, Any],
    months: list[str],
    changes: dict[str, float],
    *,
    currency: str,
    product_id: str | None = None,
) -> dict[str, Any]:
    result = simulate_scenario(
        month_rows(rows, months),
        metadata,
        price_change_pct=changes.get("price", 0),
        discount_change_pct=changes.get("discount", 0),
        quantity_change_pct=changes.get("quantity", 0),
        unit_cost_change_pct=changes.get("cost", 0),
        product_id=product_id,
    )
    if result["status"] != "success":
        too_high = any("exceeded 100%" in error for error in result["errors"])
        raise ValueError(
            "Some items would have a discount above 100%. Try a smaller increase."
            if too_high else "This change cannot be calculated. Try a smaller one."
        )
    changed = any(changes.values())
    difference = result["financial_differences"]["gross_profit_difference"] / len(months) if changed else 0
    today = _view(result["original_results"], len(months))
    return {
        "today": today,
        # With nothing moved, recalculating each line must not shift today's figures by a few rupees.
        "after": _view(result["simulated_results"], len(months)) if changed else dict(today),
        "difference": round(difference),
        "sentence": _sentence(difference, currency, changed),
    }
