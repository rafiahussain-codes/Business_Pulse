"""Reads which product, category and months an issue is about."""

from __future__ import annotations

import calendar
import re
from typing import Any

_MONTH_PAIR_RE = re.compile(r"(\d{4}-\d{2})\s*->\s*(\d{4}-\d{2})")

_SINGLE_MONTH_RE = re.compile(r"^(\d{4}-\d{2})$")

_PRODUCT_ENTITY_RE = re.compile(r"^([^\s(]+)\s*\((.+?)\)(?:\s*\(\d{4}-\d{2}\s*->\s*\d{4}-\d{2}\))?$")

_CATEGORY_PERIOD_RE = re.compile(r"^(.+?)\s*\(\d{4}-\d{2}\s*->\s*\d{4}-\d{2}\)$")


def parse_issue_scope(
    issue: dict[str, Any],
    available_months: list[str],
) -> dict[str, Any]:
    """Extract (prev_period, curr_period, product_id, category, affected_metric) from a Module 2 issue."""
    entity = str(issue.get("affected_entity") or "").strip()
    area = str(issue.get("business_area") or "").lower()
    name = str(issue.get("issue_name") or "")

    prev_period: str | None = None
    curr_period: str | None = None
    product_id: str | None = None
    category: str | None = None

    pair_match = _MONTH_PAIR_RE.search(entity)
    if pair_match:
        prev_period, curr_period = pair_match.group(1), pair_match.group(2)
    elif _SINGLE_MONTH_RE.match(entity):
        curr_period = entity
        if curr_period in available_months:
            idx = available_months.index(curr_period)
            if idx > 0:
                prev_period = available_months[idx - 1]
    elif len(available_months) >= 2:
        prev_period, curr_period = available_months[-2], available_months[-1]
    elif len(available_months) == 1:
        curr_period = available_months[0]

    if area == "product":
        pm = _PRODUCT_ENTITY_RE.match(entity)
        if pm:
            product_id = pm.group(1).strip()
    elif area == "category":
        cm = _CATEGORY_PERIOD_RE.match(entity)
        category = cm.group(1).strip() if cm else (entity or None)

    lower_name = name.lower()
    if "margin" in lower_name:
        metric = "profit_margin_pct"
    elif "discount" in lower_name:
        metric = "discount_amount"
    elif "profit" in lower_name:
        metric = "gross_profit"
    elif "order" in lower_name and "average" not in lower_name:
        metric = "orders"
    elif "unit" in lower_name:
        metric = "units"
    elif "average order value" in lower_name or "aov" in lower_name:
        metric = "average_order_value"
    else:
        metric = "net_revenue"

    return {
        "prev_period": prev_period,
        "curr_period": curr_period,
        "product_id": product_id,
        "category": category,
        "affected_metric": metric,
    }


def check_incomplete_month_warning(
    prev_metrics: dict[str, Any],
    curr_metrics: dict[str, Any],
    prev_month: str,
    curr_month: str,
) -> str | None:
    """Warn if current month appears incomplete relative to calendar length and previous month."""
    curr_max = curr_metrics.get("max_date")
    prev_max = prev_metrics.get("max_date")
    if not curr_max or not prev_max:
        return None
    try:
        curr_year, curr_m = map(int, curr_month.split("-"))
        curr_days_in_cal = calendar.monthrange(curr_year, curr_m)[1]
        curr_max_day = int(str(curr_max).split("-")[2])
        prev_max_day = int(str(prev_max).split("-")[2])
    except (ValueError, IndexError):
        return None

    if curr_max_day < 20 and (prev_max_day - curr_max_day) >= 7 and curr_max_day < (curr_days_in_cal - 8):
        return (
            f"Incomplete month warning: {curr_month} only has data through {curr_max} "
            f"(day {curr_max_day}/{curr_days_in_cal}) compared with {prev_month} through {prev_max}. "
            "Period comparison may reflect partial-month coverage."
        )
    return None


def is_standing_issue(issue: dict[str, Any]) -> bool:
    """True for problems about a level (such as a low margin) and not a change over time."""
    return (
        str(issue.get("business_area")).lower() in ("product", "category", "channel")
        and str(issue.get("issue_name")).startswith(("Low ", "Weak ", "High "))
        and "->" not in str(issue.get("affected_entity"))
    )
