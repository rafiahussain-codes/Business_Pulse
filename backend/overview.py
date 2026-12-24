"""The Overview page: key figures, months, tables and the reasons behind the change."""

from __future__ import annotations

from typing import Any

from backend.analysis import Analysis
from backend.plain_text import money, month_range, percent
from business_agent.safe_math import safe_pct_change

SAME_SALES_PCT = 2.0
BIG_SALES_PCT = 15.0
SAME_KEPT_POINTS = 1.0
BIG_KEPT_POINTS = 5.0

def _sales_words(change: float) -> str:
    if abs(change) < SAME_SALES_PCT:
        return "about the same"
    size = "a lot" if abs(change) >= BIG_SALES_PCT else "a little"
    return f"{size} {'more' if change > 0 else 'less'}"


def _kept_words(points: float) -> str:
    if abs(points) < SAME_KEPT_POINTS:
        return "about the same"
    size = "much" if abs(points) >= BIG_KEPT_POINTS else "a little"
    return f"{size} {'more' if points > 0 else 'less'}"


def recent_change(analysis: Analysis) -> tuple[float, float | None]:
    """Change in monthly sales (%) and in the amount kept from every 100 sold (points)."""
    now, before = analysis.recent["recent"], analysis.recent["baseline"]
    sales = safe_pct_change(now["net_revenue_per_month"], before["net_revenue_per_month"]) or 0.0
    if now["profit_margin_pct"] is None or before["profit_margin_pct"] is None:
        return sales, None
    return sales, now["profit_margin_pct"] - before["profit_margin_pct"]


def headline(analysis: Analysis) -> str:
    totals, currency = analysis.kpis["overall_kpis"], analysis.currency
    if analysis.recent is None:
        sales = money(totals["net_revenue"], currency)
        if totals["gross_profit"] is None:
            return f"You sold {sales} of products"
        if totals["gross_profit"] < 0:
            return f"You sold {sales} of products and lost {money(abs(totals['gross_profit']), currency)}"
        return f"You made {money(totals['gross_profit'], currency)} of profit from {sales} of sales"
    sales, kept = recent_change(analysis)
    if kept is None:
        return f"You are selling {_sales_words(sales)} {'as' if abs(sales) < SAME_SALES_PCT else 'than'} before"
    joiner = "but" if sales * kept < 0 else "and"
    return f"You are selling {_sales_words(sales)}, {joiner} keeping {_kept_words(kept)} of each sale"


def period_text(analysis: Analysis) -> str:
    if analysis.recent is None:
        months = [m["month"] for m in analysis.kpis["monthly_kpis"]]
        return f"All delivered orders in your file, {month_range(months)}"
    recent = analysis.recent
    return f"{month_range(recent['recent_months'])}, compared with {comparison_label(recent)}"


def comparison_label(recent: dict[str, Any]) -> str:
    if recent["basis"] == "same_months_last_year":
        return "the same months last year"
    return month_range(recent["baseline_months"])


def _figure(label: str, value: str, note: str = "", tone: str = "neutral") -> dict[str, str]:
    return {"label": label, "value": value, "note": note, "tone": tone}


def _compared(label: str, value: str, now: float | None, before: float | None) -> dict[str, str]:
    change = safe_pct_change(now, before)
    if change is None:
        return _figure(label, value)
    if round(abs(change), 1) == 0:
        return _figure(label, value, "No change")
    word, tone = ("higher", "good") if change > 0 else ("lower", "bad")
    return _figure(label, value, f"{percent(abs(change))} {word}", tone)


def key_figures(analysis: Analysis) -> list[dict[str, str]]:
    currency = analysis.currency
    if analysis.recent is None:
        totals = analysis.kpis["overall_kpis"]
        figures = [_figure("Sales", money(totals["net_revenue"], currency))]
        if totals["gross_profit"] is not None:
            figures.append(_figure("Profit", money(totals["gross_profit"], currency)))
        if totals["profit_margin_pct"] is not None:
            figures.append(_figure("Kept from every 100", f"{totals['profit_margin_pct']:.1f}"))
        return [*figures, _figure("Delivered orders", f"{totals['total_orders']:,}")]

    now, before = analysis.recent["recent"], analysis.recent["baseline"]
    sales, sales_before = now["net_revenue_per_month"], before["net_revenue_per_month"]
    figures = [_compared("Sales a month", money(sales, currency), sales, sales_before)]
    if now["gross_profit_per_month"] is not None:
        profit = now["gross_profit_per_month"]
        figures.append(
            _compared("Profit a month", money(profit, currency), profit, before["gross_profit_per_month"])
        )
    kept, kept_before = now["profit_margin_pct"], before["profit_margin_pct"]
    if kept is not None and kept_before is not None:
        tone = "neutral" if abs(kept - kept_before) < SAME_KEPT_POINTS else "good" if kept > kept_before else "bad"
        figures.append(_figure("Kept from every 100", f"{kept:.1f}", f"It was {kept_before:.1f}", tone))
    figures.append(_figure("Delivered orders", f"{now['orders']:,}", f"It was {before['orders']:,}"))
    return figures
