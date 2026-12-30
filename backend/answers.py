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


def _best_product(report: Report) -> str:
    """Only the best product: the weakest was not asked for."""
    notes = report["overview"]["productNotes"]
    return notes[0] if notes else "Your file has only one product."


def _by_sales(report: Report, weakest_too: bool) -> str:
    """Products ranked by sales, for a question about selling rather than earning."""
    rows = sorted(_table(report, "Products"), key=lambda r: r["sales"])
    if len(rows) < 2:
        return "Your file has only one product."
    currency = report["currency"]
    text = f"Top product by sales: {rows[-1]['name']}, {money(rows[-1]['sales'], currency)}."
    if weakest_too:
        text += f" Lowest: {rows[0]['name']}, {money(rows[0]['sales'], currency)}."
    return text


def _months(report: Report) -> str:
    return " ".join(report["overview"]["months"]["notes"]) or "Your file has only one month."


_NAMED_MONTH = re.compile(
    r"\b(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|june?|july?|aug(?:ust)?|sep(?:t|tember)?|"
    r"oct(?:ober)?|nov(?:ember)?|dec(?:ember)?|(?<=\bin )may|(?<=\bof )may|may(?= 20\d\d| k[ai]\b| mein\b))\b"
    r"(?: (20\d\d))?"
)
_MONTH_WORD = r"(?:months?|mahin\w*|maheen\w*)"
_LATEST = rf"\b(?:last|latest|previous|this|current|pichh?l\w*|a+khri|guzishta|iss?) {_MONTH_WORD}"
_FIRST = rf"\b(?:first|p[ae]hl\w*) {_MONTH_WORD}"
_SEVERAL = rf"\b(?:last|latest|pichh?l\w*) (\d+|two|three|six|twelve) {_MONTH_WORD}"
_NUMBERS = {"two": 2, "three": 3, "six": 6, "twelve": 12}
_MOST = r"\b(?:most|highest|best|strongest|maximum|zy?ada|ziy?ada)\b"
_LEAST = r"\b(?:least|lowest|worst|weakest|minimum|kam)\b"
_WANTS_ADVICE_OR_REASON = r"why|kyun|kyu|should|chahiye|improve|fix|advice|suggest|kya karu"
_PROFIT_WORDS = r"profit|margin|earn|munafa|kamai"


def _month_line(item: dict[str, Any], currency: str) -> str:
    text = f"{item['name']}: sales {money(item['sales'], currency)}"
    if item["profit"] is not None:
        text += f", profit {money(item['profit'], currency)}"
    return f"{text}." if item["complete"] else f"{text} so far (this month is not complete)."


def _asked_months(text: str, report: Report) -> str | None:
    """Figures for the month or months a question points at, or None if it points at none."""
    if re.search(_WANTS_ADVICE_OR_REASON, text):
        return None
    items = report["overview"]["months"]["items"]
    complete = [item for item in items if item["complete"]]
    currency = report["currency"]
    named = _NAMED_MONTH.search(text)
    several = re.search(_SEVERAL, text)
    most, least = re.search(_MOST, text), re.search(_LEAST, text)

    if named:
        wanted, year = named[1][:3].title(), named[2]
        chosen = [i for i in items if i["name"].startswith(wanted) and (not year or i["name"].endswith(year))]
        if not chosen:
            return f"Your file has no orders for {wanted}{f' {year}' if year else ''}."
    elif several:
        count = _NUMBERS.get(several[1]) or int(several[1])
        chosen = complete[-count:] if count else []
    elif re.search(_LATEST, text):
        chosen = complete[-1:] + [item for item in items if not item["complete"]]
    elif re.search(_FIRST, text):
        chosen = items[:1]
    elif re.search(_MONTH_WORD, text) and bool(most) != bool(least) and complete:
        key = "profit" if re.search(_PROFIT_WORDS, text) else "sales"
        if key == "profit" and complete[0]["profit"] is None:
            return NO_COST
        found = (max if most else min)(complete, key=lambda item: item[key])
        start = f"Month with the {'most' if most else 'least'} {key}: "
        return start + _with_profit_note(_month_line(found, currency), [found])
    else:
        return None
    if not chosen:
        return None
    return _with_profit_note(" ".join(_month_line(item, currency) for item in chosen), chosen)


def _with_profit_note(text: str, items: list[dict[str, Any]]) -> str:
    if all(item["profit"] is None for item in items):
        return text
    return f"{text} Profit here is sales minus product cost, before other expenses."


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


def _losses(report: Report) -> str:
    """Only the products that lost money, or the one that earns least when none did."""
    products = [row for row in _table(report, "Products") if row["profit"] is not None]
    if not products:
        return NO_COST
    lost = [row for row in products if row["profit"] < 0]
    if lost:
        return "Products that lost money: " + ", ".join(
            f"{row['name']} ({money(-row['profit'], report['currency'])})" for row in lost
        ) + "."
    low = min(products, key=lambda row: row["profit"])
    return (
        f"No product made a loss. The lowest profit is from {low['name']}, "
        f"{money(low['profit'], report['currency'])}."
    )


_UNKNOWABLE = r"customer|visitor|advert|competitor|repeat|loyal|tomorrow|next (?:year|month)|forecast|predict"
# A question about products that asks what sells, not what earns.
_BY_SALES = r"^(?!.*(profit|earn|margin|munafa|loss|lose|losing|lost))(?=.*(product|item))(?=.*(sale|sell|sold|revenue))"
_FALLING = r"why|fall|fell|drop|down|less|decreas|lower|kam|kyun|kyu"
_TOPICS: list[tuple[str, Callable[[Report], str]]] = [
    (_UNKNOWABLE, lambda r: NOT_KNOWN),
    (rf"(?=.*({_FALLING}))(?=.*(profit|margin|earn|keep))", _why_profit),
    (rf"(?=.*({_FALLING}))(?=.*(sale|sell|revenue|order))", _why_sales),
    (r"\bfirst\b|should i|what.*\bdo\b|improve|fix|problem|advice|suggest", _first_step),
    (r"return|come back|came back|refund", _returns),
    (r"discount|\boffers?\b", _topic_problem("discount", "Your discounts are not a problem right now.")),
    (r"\bcosts?\b|supplier|buying", _topic_problem("cost", "No problem with product costs was found.")),
    (r"channel|website|instagram|marketplace|where.*sell",
     _group("Channels", "Your file does not say where orders were sold.")),
    (r"categor", _group("Categories", "Your file has no product categories.")),
    (r"(?=.*(product|item))(?=.*(loss|lose|losing|lost|nuqsan|nuksan|ghata))", _losses),
    (r"month|season|\bwhen\b", _months),
    (_BY_SALES + r"(?!.*(worst|weak|least|lowest|\bkam\b))(?=.*(\bbest\b|\bmost\b|zy?ada))",
     lambda r: _by_sales(r, weakest_too=False)),
    (_BY_SALES, lambda r: _by_sales(r, weakest_too=True)),
    (r"^(?!.*(worst|weak|least|lowest|\bkam\b))(?=.*(product|item))(?=.*(\bbest\b|\bmost\b))", _best_product),
    (r"product|item|best|worst|\bmost\b|\bleast\b", _products),
    (r"profit|margin|earn|made|make", _amount("Profit")),
    (r"sale|sold|revenue|how much", _amount("Sales")),
    (r"order", lambda r: f"Delivered orders: {_figure(r, 'Delivered')['value']}. {r['overview']['period']}."),
]


def answer(question: str, report: Report) -> str:
    text = " ".join(question.lower().split())
    rows = _table(report, "Products") + _table(report, "Categories")
    by_month = None if re.search(_UNKNOWABLE, text) else _asked_months(text, report)
    if by_month:
        parts = [row["name"].lower() for row in rows + _table(report, "Channels")]
        if any(re.search(rf"\b{re.escape(name)}\b", text) for name in parts):
            return f"Month figures are for the whole store, not one part of it. {by_month}"
        return by_month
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


# A question made only of these words is simple enough for the built-in rules. Any other word
# ("why", "and", "kam", a product name) may change the meaning, so the AI agent reads it.
_PLAIN_WORDS = frozenset("""
a the is are was were my me i of in for to do did does have had how much many what which show
tell give total sale sales sell sold revenue profit made make earn order orders month months
last latest previous this current first strong weak or best most strongest weakest product
products item items loss lost lose losing return returns should
jan january feb february mar march apr april may jun june jul july aug august sep sept
september oct october nov november dec december
kya kaya kitni kitna kitne hai hain hn ha tha thi the hoi hui hua hoa huwa ho ka ki ke mein
mai me meiin meri mera mere batao bata mujhe mujy kn kon kaun kis sa si gaya gayi nuqsan nuksan
pichla pichle pichli pehla pehle pehli mahina mahine sab sy se zada zyada ziada munafa
""".split())


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


def sure(question: str, report: Report) -> str | None:
    """The built-in answer when the rules surely understand the question, else None."""
    words = _words(question)
    suggested = any(words == _words(text) for text in suggestions(report))
    plain = bool(words) and all(word in _PLAIN_WORDS or re.fullmatch(r"20\d\d", word) for word in words)
    if not (suggested or plain):
        return None
    text = answer(question, report)
    return None if text == NOT_KNOWN else text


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
