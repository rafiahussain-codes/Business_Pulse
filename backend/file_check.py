"""How a file was read, in plain words: ready, sales only, or what to fix."""

from __future__ import annotations

from datetime import date
from typing import Any

from backend.analysis import Analysis
from config import MAX_HISTORY_MONTHS, MAX_ORIGINAL_ROWS

COLUMN_HELP = {
    "order_id": "the number of each order",
    "order_date": "the day of each order",
    "product_id": "a code for each product",
    "product_name": "the name of each product",
    "category": "the group a product belongs to",
    "quantity": "how many items were sold",
    "unit_price": "the price of one item",
    "unit_cost": "what you pay for one item",
    "discount": "the discount on each line",
    "order_status": "delivered, cancelled or returned",
}
MAX_ROW_FIXES = 8
NO_KNOWN_FIX = "Export the file again as CSV and choose the new file. Your store data has not been changed."


def _day(value: str) -> str:
    day = date.fromisoformat(value)
    return f"{day.day} {day:%B %Y}"


def _rows(count: int) -> str:
    return f"{count:,} row{'' if count == 1 else 's'}"


def _reading_notes(check: dict[str, Any]) -> list[str]:
    """What was assumed while reading, so the owner can correct it."""
    notes = []
    for text in check["warnings"]:
        if "'shipped' row(s)" in text:
            count = int(text.split()[1])
            notes.append(f"{_rows(count)} still on the way, so {'it is' if count == 1 else 'they are'} not counted as sales.")
        elif "read as percentages (10 = 10% off)" in text:
            notes.append(
                "Discounts were read as percentages. If they are money amounts, name the column discount_amount."
            )
        elif "No 'order_status' column" in text:
            notes.append("The file does not say which orders were delivered, so every order is counted as a sale.")
        elif "unrecognized order_status" in text:
            words = ", ".join(str(v) for v in check["unknown_status_values"][:5])
            notes.append(f"Some order statuses were not recognised and are not counted as sales: {words}.")
        elif text.startswith("Short date history"):
            notes.append("The file covers less than 6 months, so trends are less certain.")
        elif "were left out at your request" not in text:
            notes.append(text)
    return notes


def _row_fixes(check: dict[str, Any]) -> list[str]:
    fixes = []
    for item in check["empty_values"]:
        rows = ", ".join(str(r) for r in item["rows"][:5]) + (" and more" if len(item["rows"]) > 5 else "")
        fixes.append(f"{item['column']} is empty in row{'s' if len(item['rows']) > 1 else ''} {rows}.")
    for item in check["invalid_values"]:
        fixes.append(f"Row {item['row']}: {item['column']} says “{item['value']}”, which cannot be read.")
    if len(fixes) > MAX_ROW_FIXES:
        fixes = [*fixes[:MAX_ROW_FIXES], f"{len(fixes) - MAX_ROW_FIXES} more like these."]
    if any(item["column"] == "order_date" for item in check["invalid_values"]):
        fixes.append("Write dates as year-month-day, for example 2026-03-25.")
    return fixes


def _fixes(check: dict[str, Any]) -> list[str]:
    fixes = []
    if check["row_limit_status"] == "empty":
        return ["The file has no orders in it. Export it again and choose the new file."]
    if check["row_limit_status"] == "exceeded":
        fixes.append(f"The file has {_rows(check['original_rows'])}. Keep the newest {MAX_ORIGINAL_ROWS:,}.")
    if check["date_history_status"] == "exceeds_maximum":
        fixes.append(f"The file covers more than {int(MAX_HISTORY_MONTHS)} months. Keep the newest {int(MAX_HISTORY_MONTHS)}.")
    for conflict in check["column_conflicts"]:
        names = " and ".join(str(c) for c in conflict["source_columns"])
        fixes.append(f"{names} mean the same thing. Keep only one of them.")
    if check["duplicate_columns"] and not check["column_conflicts"]:
        fixes.append(f"These columns appear twice: {', '.join(check['duplicate_columns'])}. Keep one of each.")
    for column in check["missing_columns"]:
        if column == "order_status" and check["assumed_order_status"]:
            continue
        fixes.append(f"Add the column {column}: {COLUMN_HELP.get(column, 'needed for the results')}.")
    return [*fixes, *_row_fixes(check)] or [*check["correction_instructions"]]


def describe_file(analysis: Analysis) -> dict[str, Any]:
    check = analysis.check
    skippable = None
    if check["can_exclude_faulty_rows"]:
        skippable = {"count": check["faulty_row_count"], "total": check["original_rows"]}
    result: dict[str, Any] = {"notes": _reading_notes(check), "fixes": [], "skippable": skippable}

    if analysis.no_delivered_orders:
        result["notes"] = []
        return result | {
            "status": "blocked", "label": "Needs a fix", "heading": "No delivered orders were found",
            "text": "Only delivered or completed orders count as sales.",
            "fixes": ["Use the word Delivered or Completed for finished orders, then choose the file again."],
        }
    if analysis.kpis is None:
        fixes = _fixes(check)
        return result | {
            "status": "blocked", "label": "Needs a fix", "heading": "This file cannot be used yet",
            "text": "Fix these points and choose the file again." if fixes else "The results could not be worked out.",
            "notes": [], "fixes": fixes or [NO_KNOWN_FIX],
        }

    left_out, repeated = check["excluded_row_count"], check["duplicate_rows_removed"]
    facts = [
        f"{_rows(check['original_rows'])} read, {'none' if not left_out else f'{left_out:,}'} left out.",
        f"{_rows(repeated)} repeated and removed." if repeated else "No repeated rows.",
    ]
    result["notes"] = [*facts, *result["notes"]]
    period = f"Orders from {_day(check['earliest_date'])} to {_day(check['latest_date'])}."
    if not analysis.has_cost:
        return result | {
            "status": "sales_only", "label": "Sales only", "heading": "You can see sales, but not profit",
            "text": f"{period} The file does not say what you pay for each product. We never guess a cost.",
            "fixes": _fixes(check),
        }
    return result | {
        "status": "ready", "label": "Ready", "heading": "Everything can be calculated", "text": period,
    }
