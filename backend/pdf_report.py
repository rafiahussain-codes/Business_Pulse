"""The report as a PDF the owner can keep or send. It shows the dashboard's own sentences and figures."""

from __future__ import annotations

import re
from datetime import date
from html import escape
from io import BytesIO
from typing import Any

from reportlab.lib.colors import HexColor, white
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Flowable, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

# Both fonts come with reportlab.
FONT, BOLD = "Vera", "VeraBd"
for _name in (FONT, BOLD):
    pdfmetrics.registerFont(TTFont(_name, f"{_name}.ttf"))
_GLYPHS = pdfmetrics.getFont(FONT).face.charToGlyph

BRAND, INK, MUTED, LINE, TINT = map(HexColor, ("#5a2be2", "#17122e", "#494263", "#e4dff2", "#f4f0ff"))
TONES = {"good": HexColor("#1c6b3c"), "bad": HexColor("#b3163f"), "neutral": MUTED}
MARGIN = 18 * mm
FRAME_PADDING = 6  # reportlab adds this inside the margins
EDGE = MARGIN + FRAME_PADDING
WIDTH = A4[0] - 2 * EDGE
MISSING_LETTERS = "Some names use letters this PDF cannot show, so they appear as ?. The dashboard shows them in full."


def _style(size: float, color: Any = INK, font: str = FONT, **options: Any) -> ParagraphStyle:
    return ParagraphStyle(f"{font}{size}", fontName=font, fontSize=size, leading=size * 1.45, textColor=color, **options)


TITLE = _style(19, font=BOLD, spaceAfter=4)
# keepWithNext: never left alone at the bottom of a page.
HEADING = _style(14, font=BOLD, spaceBefore=16, spaceAfter=6, keepWithNext=1)
SUBHEADING = _style(11, font=BOLD, spaceBefore=8, spaceAfter=3, keepWithNext=1)
LABEL = _style(9.5, font=BOLD, spaceBefore=5, spaceAfter=2, keepWithNext=1)
BODY = _style(9.5, spaceAfter=4)
SMALL = _style(8.5, MUTED, spaceAfter=4)
STATUS = _style(8.5, MUTED, spaceAfter=4, keepWithNext=1)
CELL = _style(8.5)
CELL_RIGHT = _style(8.5, alignment=TA_RIGHT)
FIGURE = _style(12, font=BOLD)
BANNER = _style(9.5, white)
BANNER_TITLE = _style(12, white, BOLD, spaceAfter=3)


def _can_show(char: str) -> bool:
    return char.isspace() or ord(char) in _GLYPHS


def _text(value: Any, style: ParagraphStyle = BODY, *, color: Any = None, bullet: str | None = None) -> Paragraph:
    """File names and product names come from the owner, so nothing in them may act as markup."""
    safe = escape("".join(c if _can_show(c) else "?" for c in str(value)))
    if color is not None:
        safe = f'<font color="#{color.hexval()[2:]}">{safe}</font>'
    if bullet:
        style = ParagraphStyle(f"{style.name}-list", parent=style, leftIndent=14, spaceAfter=2, bulletFontName=FONT)
    return Paragraph(safe, style, bulletText=bullet)


def _has_missing_letters(value: Any) -> bool:
    if isinstance(value, dict):
        return any(map(_has_missing_letters, value.values()))
    if isinstance(value, list):
        return any(map(_has_missing_letters, value))
    return isinstance(value, str) and not all(map(_can_show, value))


def _number(value: float | None) -> str:
    return "" if value is None else f"{value:,.0f}"


def _grid(headings: list[str], rows: list[list[Any]]) -> Table:
    """A table with names on the left, numbers on the right, and headings repeated on each page."""
    first = 0.34 * WIDTH
    others = (WIDTH - first) / (len(headings) - 1)
    head = [_text(h, CELL_RIGHT if i else CELL, color=MUTED) for i, h in enumerate(headings)]
    body = [
        [cell if isinstance(cell, Flowable) else _text(cell, CELL_RIGHT if i else CELL) for i, cell in enumerate(row)]
        for row in rows
    ]
    table = Table([head, *body], colWidths=[first] + [others] * (len(headings) - 1), repeatRows=1)
    table.setStyle(TableStyle([
        ("LINEBELOW", (0, 0), (-1, -1), 0.6, LINE),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (0, -1), 0),
    ]))
    return table


def _box(cells: list[list[Flowable]], background: Any) -> Table:
    table = Table([cells], colWidths=[WIDTH / len(cells)] * len(cells))
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), background),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        *((side, (0, 0), (-1, -1), 10) for side in ("LEFTPADDING", "RIGHTPADDING", "TOPPADDING", "BOTTOMPADDING")),
    ]))
    return table


def _overview(report: dict[str, Any]) -> list[Flowable]:
    overview = report["overview"]
    figures = [
        [
            _text(f["label"], SMALL),
            _text(f["value"], FIGURE),
            *([_text(f["note"], SMALL, color=TONES[f["tone"]])] if f["note"] else []),
        ]
        for f in overview["figures"]
    ]
    step = overview["nextStep"]
    return [
        _text(overview["headline"], TITLE),
        _text(overview["period"], SMALL),
        Spacer(1, 6),
        _box(figures, TINT),
        Spacer(1, 8),
        _text(overview["totals"]),
        Spacer(1, 4),
        _box([[_text(step["title"], BANNER_TITLE), _text(step["text"], BANNER)]], BRAND),
    ]


def _problem(problem: dict[str, Any]) -> list[Flowable]:
    status = "Urgent" if problem["urgent"] else "Needs attention"
    if problem["worth"]:
        status += f". Fixing it is worth about {problem['worth']} a month."
    sure = f"How sure we are: {problem['sure']}. " if problem["sure"] else ""
    small_print = sure + (problem["assumes"] or "")
    return [
        _text(problem["title"], SUBHEADING),
        _text(status, STATUS, color=TONES["bad"] if problem["urgent"] else None),
        _text(problem["summary"]),
        _text("Why it happened", LABEL),
        *(_text(reason, bullet="•") for reason in problem["reasons"]),
        _text("What to do", LABEL),
        *(_text(step, bullet=f"{number}.") for number, step in enumerate(problem["steps"], 1)),
        *([_text(small_print, SMALL)] if small_print else []),
        Spacer(1, 8),
    ]


def _problems(problems: dict[str, Any]) -> list[Flowable]:
    parts: list[Flowable] = [_text(problems["heading"], HEADING)]
    for problem in problems["items"]:
        parts += _problem(problem)
    if len(problems["items"]) > 1:
        parts.append(_text("Problems can overlap, so do not add the amounts together.", SMALL))
    if problems["goodNews"]:
        parts.append(_text("What is going well", HEADING))
        for item in problems["goodNews"]:
            parts += [_text(item["title"], SUBHEADING), _text(item["text"])]
    return parts


def _months(overview: dict[str, Any], has_cost: bool, currency: str) -> list[Flowable]:
    rows = [
        [m["name"] if m["complete"] else f"{m['name']} (not complete)", _number(m["sales"])]
        + ([_number(m["profit"])] if has_cost else [])
        for m in overview["months"]["items"]
    ]
    parts = [
        _text("Month by month", HEADING),
        _grid(["Month", f"Sales ({currency})", *([f"Profit ({currency})"] if has_cost else [])], rows),
        Spacer(1, 6),
        *(_text(note) for note in overview["months"]["notes"]),
    ]
    if reasons := overview["reasons"]:
        effects = [[item["label"], f"{item['points']:+.1f}"] for item in reasons["items"]]
        parts += [
            _text(reasons["title"], HEADING),
            _text(reasons["text"]),
            _grid(["Reason", "Effect on what you keep from every 100"], effects),
        ]
    return parts


def _earnings(overview: dict[str, Any], has_cost: bool) -> list[Flowable]:
    parts: list[Flowable] = [
        _text("What earns your money" if has_cost else "What brings in your sales", HEADING),
        *(_text(note) for note in overview["productNotes"]),
    ]
    for table in overview["tables"]:
        headings = [table["nameLabel"], "Sales", *(["Profit", "Kept from every 100"] if has_cost else [])]
        rows = []
        for row in table["rows"]:
            cells: list[Any] = [row["name"], _number(row["sales"])]
            if has_cost:
                kept = "" if row["kept"] is None else f"{row['kept']:.1f}"
                cells += [_number(row["profit"]), _text(kept, CELL_RIGHT, color=TONES["bad"] if row["low"] else None)]
            rows.append([*cells, row["extra"]])
        parts += [_text(table["title"], SUBHEADING), _grid([*headings, table["extraLabel"]], rows)]
    return [*parts, Spacer(1, 6), _text(overview["tableNote"], SMALL)]


def _decisions(decisions: list[dict[str, Any]]) -> list[Flowable]:
    if not decisions:
        return []
    parts: list[Flowable] = [_text("Your decisions", HEADING)]
    for item in decisions:
        parts += [
            _text(item["title"], SUBHEADING),
            _text(f"{item['writtenOn']}. Goal: {item['goal']}.", STATUS),
            _text(f"Before: {item['before']}. After: {item['after']}."),
            _text(item["result"], color=TONES[item["tone"]]),
            *([_text(item["note"], SMALL)] if item["note"] else []),
        ]
    return parts


def _file_notes(check: dict[str, Any]) -> list[Flowable]:
    if not check["notes"]:
        return []
    return [_text("About your file", HEADING), *(_text(note, bullet="•") for note in check["notes"])]


def _footer(canvas: Any, document: Any) -> None:
    canvas.saveState()
    canvas.setFont(FONT, 8)
    canvas.setFillColor(MUTED)
    canvas.drawString(EDGE, 10 * mm, "BusinessPulse")
    canvas.drawRightString(A4[0] - EDGE, 10 * mm, f"Page {document.page}")
    canvas.restoreState()


def build_pdf(record: dict[str, Any], decisions: list[dict[str, Any]], made_on: date) -> bytes:
    report = record["report"]
    overview, has_cost = report["overview"], report["hasCost"]
    made = f"{made_on.day} {made_on:%b %Y}"
    parts = [
        _text(f"Sales report for {record['name']}, made on {made}", SMALL),
        *_overview(report),
        *_problems(report["problems"]),
        *_months(overview, has_cost, report["currency"]),
        *_earnings(overview, has_cost),
        *_decisions(decisions),
        *_file_notes(record["check"]),
    ]
    if _has_missing_letters([record["name"], report, decisions, record["check"]]):
        parts.append(_text(MISSING_LETTERS, SMALL))

    buffer = BytesIO()
    SimpleDocTemplate(
        buffer, pagesize=A4, title="BusinessPulse sales report", author="BusinessPulse",
        leftMargin=MARGIN, rightMargin=MARGIN, topMargin=MARGIN, bottomMargin=MARGIN,
    ).build(parts, onFirstPage=_footer, onLaterPages=_footer)
    return buffer.getvalue()
