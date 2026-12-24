"""What is going well, from the good news the detection step found."""

from __future__ import annotations

from backend.analysis import Analysis
from backend.overview import comparison_label, recent_change, SAME_SALES_PCT
from backend.plain_text import money, month_name, percent

MAX_ITEMS = 5
MIN_DRIVER_POINTS = 1.0


def _recent_news(analysis: Analysis) -> list[tuple[str, str]]:
    recent = analysis.recent
    if not recent:
        return []
    news, versus = [], comparison_label(recent)
    sales, _ = recent_change(analysis)
    if sales >= SAME_SALES_PCT:
        news.append(("Your sales are growing", f"You sold {percent(sales)} more a month than in {versus}."))
    for driver in recent["margin_drivers"]:
        if driver["margin_effect_points"] < MIN_DRIVER_POINTS:
            continue
        points = f"{driver['margin_effect_points']:.1f} points"
        if driver["driver"] == "selling_price":
            news.append(("Your prices are working", f"Better selling prices added {points} to your profit margin."))
        elif driver["driver"] == "unit_cost":
            news.append(("Your products cost less to buy", f"This added {points} to your profit margin."))
        elif driver["driver"] == "discounts":
            news.append(("You give smaller discounts", f"This added {points} to your profit margin."))
    return news


def _standing_news(analysis: Analysis) -> list[tuple[str, str]]:
    kpis, currency = analysis.kpis, analysis.currency
    found = {(n["business_area"], n["indicator"].split(" (")[0]): n for n in reversed(analysis.detection["good_news"])}
    news = []
    if ("product", "Strong Top Product Performance") in found:
        top = max(kpis["product_kpis"]["by_product"], key=lambda p: p["net_revenue"])
        kept = "" if top["profit_margin_pct"] is None else f" You keep {top['profit_margin_pct']:.1f} of every 100."
        news.append(
            (f"{top['product_name']} leads the store", f"It brought in {money(top['net_revenue'], currency)}.{kept}")
        )
    if ("overall", "Standout High-Revenue Month") in found:
        value = found[("overall", "Standout High-Revenue Month")]["value"]
        month = next((m["month"] for m in kpis["monthly_kpis"] if m["net_revenue"] == value), None)
        if month:
            news.append((f"{month_name(month)} stood out", f"Sales reached {money(value, currency)}."))
    if ("monthly", "Consistent Monthly Revenue Trajectory") in found:
        news.append(("Your sales are steady", "No month fell by more than 10% from the month before."))
    if ("overall", "Healthy Overall Profit Margin") in found:
        kept = kpis["overall_kpis"]["profit_margin_pct"]
        news.append(("You make a profit on your sales", f"You keep {kept:.1f} of every 100 sold."))
    if ("category", "Leading Category Contribution") in found:
        top = max(kpis["category_kpis"], key=lambda c: c["net_revenue"])
        news.append(
            (f"{top['category']} is your biggest category", f"It brought in {money(top['net_revenue'], currency)}.")
        )
    return news


def good_news(analysis: Analysis) -> list[dict[str, str]]:
    news = [*_recent_news(analysis), *_standing_news(analysis)][:MAX_ITEMS]
    return [{"title": title, "text": text} for title, text in news]
