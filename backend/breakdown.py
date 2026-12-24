"""Months, margin reasons, and the product, channel and category tables."""

from __future__ import annotations

from typing import Any

from backend.analysis import Analysis
from backend.plain_text import money, month_name, percent
from config import PERFORMANCE_DETECTION_SETTINGS

DRIVER_LABELS = {
    "unit_cost": ("Higher product costs", "Lower product costs"),
    "discounts": ("Bigger discounts", "Smaller discounts"),
    "selling_price": ("Lower selling prices", "Better selling prices"),
    "product_mix": ("Which products sold", "Which products sold"),
}
SMALLEST_DRIVER_POINTS = 0.05


def months(analysis: Analysis) -> dict[str, Any]:
    rows = analysis.kpis["monthly_kpis"]
    complete = analysis.detection["metadata"]["months_analyzed"]
    items = [
        {
            "name": month_name(row["month"]),
            "sales": round(row["net_revenue"]),
            "profit": None if row["gross_profit"] is None else round(row["gross_profit"]),
            "complete": index < complete,
        }
        for index, row in enumerate(rows)
    ]
    return {"items": items, "notes": _month_notes(rows[:complete], rows[complete:], analysis.currency)}


def _month_notes(complete: list[dict[str, Any]], incomplete: list[dict[str, Any]], currency: str) -> list[str]:
    notes = []
    if len(complete) > 1:
        best = max(complete, key=lambda row: row["net_revenue"])
        weakest = min(complete, key=lambda row: row["net_revenue"])
        notes.append(f"Strongest month: {month_name(best['month'])}, sales of {money(best['net_revenue'], currency)}.")
        notes.append(
            f"Weakest month: {month_name(weakest['month'])}, sales of {money(weakest['net_revenue'], currency)}."
        )
    for row in incomplete:
        notes.append(f"{month_name(row['month'])} is not complete yet, so it is left out of comparisons.")
    return notes


def margin_reasons(analysis: Analysis) -> dict[str, Any] | None:
    """What moved the amount kept from every 100 sold, largest effect first."""
    recent = analysis.recent
    if not recent or not recent["margin_drivers"]:
        return None
    now, before = recent["recent"]["profit_margin_pct"], recent["baseline"]["profit_margin_pct"]
    if now is None or before is None:
        return None
    drivers = sorted(recent["margin_drivers"], key=lambda d: d["margin_effect_points"])
    change = now - before
    title = "Why you keep less" if change <= -1 else "Why you keep more" if change >= 1 else "What moved your profit"
    when = "last year" if recent["basis"] == "same_months_last_year" else "in the months before"
    return {
        "title": title,
        "text": f"Out of every 100 in sales you kept {before:.1f} {when}. Now you keep {now:.1f}.",
        "items": [
            {
                "label": DRIVER_LABELS[d["driver"]][0 if d["margin_effect_points"] < 0 else 1],
                "points": round(d["margin_effect_points"], 1),
            }
            for d in drivers
            if abs(d["margin_effect_points"]) >= SMALLEST_DRIVER_POINTS
        ],
    }


def _row(name: str, item: dict[str, Any], extra: str, store_kept: float | None) -> dict[str, Any]:
    kept = item["profit_margin_pct"]
    gap = PERFORMANCE_DETECTION_SETTINGS["product_margin_below_store_warning_pts"]
    return {
        "name": name,
        "sales": round(item["net_revenue"]),
        "profit": None if item["gross_profit"] is None else round(item["gross_profit"]),
        "kept": None if kept is None else round(kept, 1),
        "low": kept is not None and store_kept is not None and store_kept - kept >= gap,
        "extra": extra,
    }


def tables(analysis: Analysis) -> list[dict[str, Any]]:
    kpis = analysis.kpis
    store_kept = kpis["overall_kpis"]["profit_margin_pct"]
    groups = [
        ("Products", "Product", "Items sold", [
            _row(str(p["product_name"]), p, f"{p['units_sold']:,}", store_kept)
            for p in kpis["product_kpis"]["by_product"]
        ]),
        ("Channels", "Channel", "Orders returned", [
            _row(str(c["channel"]), c, "" if c["return_rate_pct"] is None else percent(c["return_rate_pct"]), store_kept)
            for c in kpis["channel_kpis"]
        ]),
        ("Categories", "Category", "Items sold", [
            _row(str(c["category"]), c, f"{c['units_sold']:,}", store_kept) for c in kpis["category_kpis"]
        ]),
    ]
    return [
        {"title": title, "nameLabel": name_label, "extraLabel": extra_label, "rows": rows}
        for title, name_label, extra_label, rows in groups
        if rows
    ]


def table_note(analysis: Analysis) -> str:
    count = len(analysis.kpis["monthly_kpis"])
    note = f"{'All ' if count > 1 else ''}{count} month{'s' if count > 1 else ''}, delivered orders, in {analysis.currency}."
    kept = analysis.kpis["overall_kpis"]["profit_margin_pct"]
    if kept is None:
        return note + " Profit is not shown because the file has no product cost."
    return note + f" Red means well below the store average of {kept:.1f}. Profit is sales minus product cost."


def product_notes(analysis: Analysis) -> list[str]:
    """The best and worst product, by profit when the cost is known."""
    products = analysis.kpis["product_kpis"]["by_product"]
    if len(products) < 2:
        return []
    key, word = ("gross_profit", "profit") if analysis.has_cost else ("net_revenue", "sales")
    best = max(products, key=lambda p: p[key])
    worst = min(products, key=lambda p: p[key])
    if worst[key] < 0:
        last = f"Worst product: {worst['product_name']}, a loss of {money(abs(worst[key]), analysis.currency)}."
    else:
        last = f"Weakest product: {worst['product_name']}, {money(worst[key], analysis.currency)} of {word}."
    return [f"Best product: {best['product_name']}, {money(best[key], analysis.currency)} of {word}.", last]
