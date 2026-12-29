"""The Problems page: each current problem with its size, reasons and next steps."""

from __future__ import annotations

import re
from typing import Any

from backend.action_text import SAME_QUANTITY, default_steps, describe_action
from backend import what_if
from backend.analysis import Analysis, focus_months
from backend.plain_text import money
from backend.problem_text import place, title_and_summary
from backend.reasons import NOT_KNOWN, plain_reason

SURE_WORDS = {"High": "very sure", "Medium": "fairly sure", "Low": "not very sure"}
NUMBER_WORDS = ["No", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten"]


def _current_issues(analysis: Analysis) -> list[dict[str, Any]]:
    """Critical and warning issues, without a second report of the same change."""
    issues = [i for i in analysis.detection["issues"] if i["severity"] in ("Critical", "Warning")]
    if any(i.get("driver") for i in issues):
        issues = [i for i in issues if i["issue_name"] != "Recent Profit Margin Is Down"]
    kept, seen = [], set()
    for issue in issues:
        same = (issue["affected_entity"], issue["current_value"], issue["previous_value"])
        if same not in seen:
            seen.add(same)
            kept.append(issue)
    return kept


def _reasons(investigation: dict[str, Any] | None, currency: str) -> list[str]:
    factors = investigation["possible_contributing_factors"] if investigation else []
    if any("discounted more" in f for f in factors):
        factors = [f for f in factors if not f.startswith("High discount level")]
    return [plain_reason(f, currency) for f in factors] or [NOT_KNOWN]


def _product_id(issue: dict[str, Any]) -> str | None:
    match = re.match(r"^([^\s(]+)\s*\(", str(issue["affected_entity"]))
    return match[1] if issue["business_area"] == "product" and match else None


def _try_it(issue: dict[str, Any], changes: dict[str, float] | None) -> dict[str, Any] | None:
    """What if works for the whole store or one product, so other places have no button."""
    if not changes or issue["business_area"] in ("category", "channel"):
        return None
    # Kept inside the sliders' range, so What if shows exactly this change.
    within = {key: min(max(value, what_if.LIMITS[key][0]), what_if.LIMITS[key][1]) for key, value in changes.items()}
    return {"productId": _product_id(issue), "changes": within}


def _gain(try_it: dict[str, Any], analysis: Analysis) -> float | None:
    """The monthly gain What if shows for this change. None when it cannot be calculated."""
    try:
        result = what_if.try_change(
            analysis.rows, analysis.check, focus_months(analysis), try_it["changes"],
            currency=analysis.currency, product_id=try_it["productId"],
        )
    except ValueError:
        return None
    return result["difference"]


def _problem(
    issue: dict[str, Any], rec: dict[str, Any] | None, investigation: dict[str, Any] | None, analysis: Analysis
) -> dict[str, Any]:
    name = place(issue)
    title, summary = title_and_summary(issue, analysis.currency)
    action = describe_action(issue, rec["action_type"], name) if rec else default_steps(
        name if issue["business_area"] in ("product", "category", "channel") else ""
    )
    worth = rec["estimated_profit_impact"] if rec else None
    try_it = _try_it(issue, action.get("changes")) if analysis.has_cost else None
    if worth is not None and try_it:
        shown = _gain(try_it, analysis)
        worth = worth if shown is None else shown
    if worth is not None and worth <= 0:
        worth = None
    sure = SURE_WORDS.get(investigation["confidence_level"]) if investigation else None
    return {
        "id": issue["issue_id"],
        "title": title,
        "urgent": issue["severity"] == "Critical",
        "summary": summary,
        "worth": None if worth is None else money(worth, analysis.currency),
        "worthAmount": worth,
        "reasons": _reasons(investigation, analysis.currency),
        "steps": action["steps"],
        "sure": sure,
        "assumes": action.get("assumes", SAME_QUANTITY) if worth is not None else None,
        "decision": {"title": action["decision"], "goal": action["goal"]},
        "tryIt": try_it,
    }


def problem_list(analysis: Analysis) -> list[dict[str, Any]]:
    """Urgent first, then by what fixing it is worth in one month."""
    recs = {r["source_issue_id"]: r for r in analysis.recommendations["recommendations"]}
    causes = {i["issue_id"]: i for i in analysis.investigation["investigations"]}
    found = [
        _problem(issue, recs.get(issue["issue_id"]), causes.get(issue["issue_id"]), analysis)
        for issue in _current_issues(analysis)
    ]
    return sorted(found, key=lambda p: (not p["urgent"], -(p["worthAmount"] or 0)))


def problems_heading(problems: list[dict[str, Any]]) -> str:
    count, urgent = len(problems), sum(p["urgent"] for p in problems)
    if not count:
        return "No problems need your attention right now"
    word = NUMBER_WORDS[count] if count < len(NUMBER_WORDS) else str(count)
    first = f"{word} problem{'s need' if count > 1 else ' needs'} your attention."
    if not urgent:
        return f"{first} None {'are' if count > 1 else 'is'} urgent."
    if count == 1:
        return f"{first} It is urgent."
    many = NUMBER_WORDS[urgent] if urgent < len(NUMBER_WORDS) else str(urgent)
    return f"{first} {many} {'is' if urgent == 1 else 'are'} urgent."
