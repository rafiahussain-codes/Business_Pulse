"""The Ask page: answers common questions using only the sentences and figures of the report."""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

from backend.plain_text import money

Report = dict[str, Any]
NOT_KNOWN = "Your sales file does not answer that. Try one of the questions below."
NO_COST = "Your file does not have product costs, so profit cannot be calculated. Add a unit_cost column to see it."


def _figure(report: Report, start: str) -> dict[str, str] | None:
    return next((f for f in report["overview"]["figures"] if f["label"].startswith(start)), None)


def _amount(start: str) -> Callable[[Report], str]:
    def answer(report: Report) -> str:
        figure = _figure(report, start)
        if figure is None:
            return NO_COST
        note = f", {figure['note']}" if figure["note"] else ""
        return f"{figure['label']}: {figure['value']}{note}. {report['overview']['totals']}"

    return answer


def _went_down(figure: dict[str, str]) -> bool:
    return figure["note"].endswith("lower")


def _why_profit(report: Report) -> str:
    figure = _figure(report, "Profit")
    if figure is None:
        return NO_COST
    if not figure["note"]:
        return "Your file has too few orders to compare two periods, so a change in profit cannot be explained yet."
    overview = report["overview"]
    reasons = overview["reasons"]
    if _went_down(figure):
        start = f"Your profit is {figure['value']} a month, {figure['note']} than before."
    else:
        start = f"Your profit did not fall. It is {figure['value']} a month, {figure['note'].lower()} than before."
        start = start.replace("no change than before", "about the same as before")
    if not reasons:
        return start
    worst = [r for r in reasons["items"] if r["points"] <= -1]
    text = f"{start} {reasons['text']}"
    if worst:
        text += (" Biggest reasons: " if _went_down(figure) else " Held back by: ") + ", ".join(
            f"{r['label'].lower()} ({abs(r['points']):.1f} points)" for r in worst[:3]
        ) + "."
    return text


def _why_sales(report: Report) -> str:
    figure = _figure(report, "Sales")
    if not figure["note"]:
        return "Your file has too few orders to compare two periods, so a change in sales cannot be explained yet."
    if not _went_down(figure):
        note = figure["note"].lower().replace("no change", "the same as before")
        return f"Your sales did not fall. They are {figure['value']} a month, {note}."
    orders = _figure(report, "Delivered")
    text = f"Your sales are {figure['value']} a month, {figure['note']}. You had {orders['value']} delivered orders"
    return f"{text}. {orders['note'].replace('It was', 'Before it was')}."


def _first_step(report: Report) -> str:
    problems = report["problems"]["items"]
    if not problems:
        return "No problem needs your attention right now. Add a newer file next month."
    first = problems[0]
    worth = f" Fixing it is worth about {first['worth']} a month." if first["worth"] else ""
    return f"{first['title']}. {first['summary']} {first['steps'][0]}{worth}"


def _products(report: Report) -> str:
    return " ".join(report["overview"]["productNotes"]) or "Your file has only one product."


def _months(report: Report) -> str:
    return " ".join(report["overview"]["months"]["notes"]) or "Your file has only one month."


def _table(report: Report, title: str) -> list[dict[str, Any]]:
    return next((t["rows"] for t in report["overview"]["tables"] if t["title"] == title), [])


def _row_text(row: dict[str, Any], currency: str) -> str:
    text = f"{row['name']} brought in {money(row['sales'], currency)}"
    if row["profit"] is None:
        return f"{text}."
    result = f"made {money(row['profit'], currency)} of profit" if row["profit"] >= 0 else (
        f"lost {money(-row['profit'], currency)}")
    kept = "" if row["kept"] is None else f" You keep {row['kept']:.1f} of every 100 sold."
    return f"{text} and {result}.{kept}"


def _group(title: str, missing: str) -> Callable[[Report], str]:
    def answer(report: Report) -> str:
        rows = sorted(_table(report, title), key=lambda r: -r["sales"])
        return " ".join(_row_text(r, report["currency"]) for r in rows[:3]) or missing

    return answer


def _returns(report: Report) -> str:
    rows = [r for r in _table(report, "Channels") if r["extra"]]
    if not rows:
        return "Your file does not say where orders were sold, so returns cannot be split by place."
    rows.sort(key=lambda r: -float(r["extra"].rstrip("%")))
    return "Orders returned: " + ", ".join(f"{r['name']} {r['extra']}" for r in rows) + "."


def _topic_problem(word: str, otherwise: str) -> Callable[[Report], str]:
    def answer(report: Report) -> str:
        found = [p for p in report["problems"]["items"] if word in p["title"].lower()]
        return " ".join(f"{p['title']}. {p['summary']}" for p in found[:2]) or otherwise

    return answer


_FALLING = r"why|fall|fell|drop|down|less|decreas|lower|kam|kyun|kyu"
_TOPICS: list[tuple[str, Callable[[Report], str]]] = [
    (r"customer|visitor|advert|competitor|repeat|loyal|tomorrow|next year|forecast|predict", lambda r: NOT_KNOWN),
    (rf"(?=.*({_FALLING}))(?=.*(profit|margin|earn|keep))", _why_profit),
    (rf"(?=.*({_FALLING}))(?=.*(sale|sell|revenue|order))", _why_sales),
    (r"\bfirst\b|should i|what.*\bdo\b|improve|fix|problem|advice|suggest", _first_step),
    (r"return|come back|came back|refund", _returns),
    (r"discount|\boffers?\b", _topic_problem("discount", "Your discounts are not a problem right now.")),
    (r"\bcosts?\b|supplier|buying", _topic_problem("cost", "No problem with product costs was found.")),
    (r"channel|website|instagram|marketplace|where.*sell",
     _group("Channels", "Your file does not say where orders were sold.")),
    (r"categor", _group("Categories", "Your file has no product categories.")),
    (r"month|season|\bwhen\b", _months),
    (r"product|item|best|worst|\bmost\b|\bleast\b", _products),
    (r"profit|margin|earn|made|make", _amount("Profit")),
    (r"sale|sold|revenue|how much", _amount("Sales")),
    (r"order", lambda r: f"Delivered orders: {_figure(r, 'Delivered')['value']}. {r['overview']['period']}."),
]


def answer(question: str, report: Report) -> str:
    text = " ".join(question.lower().split())
    rows = _table(report, "Products") + _table(report, "Categories")
    for row in sorted(rows, key=lambda r: -len(r["name"])):
        if re.search(rf"\b{re.escape(row['name'].lower())}\b", text):
            return _about(row, report)
    for pattern, reply in _TOPICS:
        if re.search(pattern, text):
            return reply(report)
    return NOT_KNOWN


def _about(row: dict[str, Any], report: Report) -> str:
    related = next((p for p in report["problems"]["items"] if row["name"] in p["title"]), None)
    return _row_text(row, report["currency"]) + (f" {' '.join(related['reasons'])}" if related else "")


def suggestions(report: Report) -> list[str]:
    """Questions this file can answer."""
    profit = _figure(report, "Profit")
    figure = profit or _figure(report, "Sales")
    word = "profit" if profit else "sales"
    asked = [f"Why did my {word} fall?" if _went_down(figure) else f"How much {'profit did I make' if profit else 'did I sell'}?"]
    asked.append("What should I do first?")
    if any(r["extra"] for r in _table(report, "Channels")):
        asked.append("Where do returns come from?")
    return [*asked, f"Which product {'earns' if profit else 'sells'} the most?", "Which months are strong or weak?"]
