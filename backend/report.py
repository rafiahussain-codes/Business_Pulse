"""Builds the one report that every dashboard page reads."""

from __future__ import annotations

from typing import Any

from backend import breakdown, overview, what_if
from backend.analysis import Analysis, focus_months
from backend.good_news import good_news
from backend.plain_text import money
from backend.problems import problem_list, problems_heading


def _next_step(analysis: Analysis, problems: list[dict[str, Any]]) -> dict[str, Any]:
    if not problems:
        return {
            "title": "Nothing needs fixing right now",
            "text": "Add a newer sales file next month to keep an eye on your store.",
            "problemId": None,
        }
    first = problems[0]
    text = first["summary"]
    if first["worth"]:
        text += f" Fixing it is worth about {first['worth']} of profit a month."
    return {"title": f"Start here: {first['title'][0].lower() + first['title'][1:]}", "text": text, "problemId": first["id"]}


def _totals_text(analysis: Analysis) -> str:
    totals, currency = analysis.kpis["overall_kpis"], analysis.currency
    count = len(analysis.kpis["monthly_kpis"])
    span = "In this month" if count == 1 else f"In all {count} months"
    text = f"{span} you sold {money(totals['net_revenue'], currency)}"
    profit = totals["gross_profit"]
    if profit is None:
        return f"{text}. Profit is not shown because the file has no product cost."
    result = f"made {money(profit, currency)} of profit" if profit >= 0 else f"lost {money(-profit, currency)}"
    return f"{text} and {result}. Profit here is sales minus product cost, before other expenses."


def build_report(analysis: Analysis) -> dict[str, Any]:
    problems = problem_list(analysis)
    return {
        "currency": analysis.currency,
        "hasCost": analysis.has_cost,
        "focusMonths": focus_months(analysis),
        "overview": {
            "headline": overview.headline(analysis),
            "period": overview.period_text(analysis),
            "figures": overview.key_figures(analysis),
            "totals": _totals_text(analysis),
            "nextStep": _next_step(analysis, problems),
            "months": breakdown.months(analysis),
            "reasons": breakdown.margin_reasons(analysis),
            "productNotes": breakdown.product_notes(analysis),
            "tables": breakdown.tables(analysis),
            "tableNote": breakdown.table_note(analysis),
        },
        "problems": {"heading": problems_heading(problems), "items": problems, "goodNews": good_news(analysis)},
        "whatIf": what_if.options(analysis),
    }
