"""The Python functions the AI agent may call. Every figure it can quote comes from here."""

from __future__ import annotations

from typing import Any

from google.genai import types

from backend import what_if
from backend.analysis import load_rows

_CHANGES = ("price", "discount", "quantity", "cost")


def _declare(name: str, description: str, properties: dict[str, Any] | None = None) -> types.FunctionDeclaration:
    return types.FunctionDeclaration(
        name=name,
        description=description,
        parameters_json_schema={"type": "object", "properties": properties or {}},
    )


DECLARATIONS = [
    _declare("get_overview", "Latest key figures compared with before, totals, and why the profit moved."),
    _declare("get_months", "Sales and profit of every month in the file."),
    _declare("get_breakdown", "Sales, profit and returns of each product, channel or category, over the whole file.",
             {"kind": {"type": "string", "enum": ["Products", "Channels", "Categories"]}}),
    _declare("get_problems", "Problems found, their reasons, what to do, their worth, and good news."),
    _declare(
        "run_what_if",
        "Profit a month after a change, in percent. Positive raises, negative lowers. "
        "Give a product name to change one product only.",
        {name: {"type": "number"} for name in _CHANGES} | {"product": {"type": "string"}},
    ),
]


def _what_if(record: dict[str, Any], args: dict[str, Any]) -> dict[str, Any]:
    report = record["report"]
    if not report["hasCost"]:
        return {"error": "The file has no product cost, so profit cannot be calculated."}
    changes = {name: float(args.get(name) or 0) for name in _CHANGES}
    for name, value in changes.items():
        low, high = what_if.LIMITS[name]
        if not low <= value <= high:
            return {"error": f"The {name} change must be between {low} and {high} percent."}
    product_id = None
    if args.get("product"):
        wanted = str(args["product"]).strip().lower()
        product_id = next((p["id"] for p in report["whatIf"]["products"] if p["name"].lower() == wanted), None)
        if product_id is None:
            return {"error": "That product had no orders in the recent months."}
    rows, metadata = load_rows(record)
    try:
        result = what_if.try_change(
            rows, metadata, report["focusMonths"], changes, currency=report["currency"], product_id=product_id
        )
    except ValueError as exc:
        return {"error": str(exc)}
    return result | {"period": report["whatIf"]["period"], "amounts": f"{report['currency']} a month"}


def run_tool(name: str, args: dict[str, Any], record: dict[str, Any]) -> dict[str, Any]:
    report = record["report"]
    overview = report["overview"]
    if name == "get_overview":
        keys = ("headline", "period", "figures", "totals", "reasons", "productNotes")
        return {"currency": report["currency"]} | {key: overview[key] for key in keys}
    if name == "get_months":
        return {"currency": report["currency"]} | overview["months"]
    if name == "get_breakdown":
        rows = next((t["rows"] for t in overview["tables"] if t["title"] == args.get("kind")), None)
        if rows is None:
            return {"error": "The file does not have this."}
        return {"currency": report["currency"], "rows": rows, "note": overview["tableNote"]}
    if name == "get_problems":
        return report["problems"]
    if name == "run_what_if":
        return _what_if(record, args)
    return {"error": "There is no such tool."}
