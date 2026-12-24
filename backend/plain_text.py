"""Turns technical agent text into short, plain wording for shop owners."""

from __future__ import annotations

import re
from datetime import date

_PRODUCT_WITH_CODE = re.compile(r"\b[\w-]+ \(([^()]+)\)")
_MONTH = re.compile(r"\b(\d{4})-(\d{2})\b(?!-\d)")
_MONTH_RANGE = re.compile(r"(\d{4}-\d{2}) (?:->|to) (\d{4}-\d{2})")
_MONEY_AFTER = re.compile(r"(\d[\d,]*(?:\.\d+)?) ([A-Z]{3})\b")
_PERCENT = re.compile(r"(-?\d+\.\d+)%")


def money(value: float, currency: str) -> str:
    return f"{currency} {value:,.0f}"


def percent(value: float) -> str:
    """One decimal, without a trailing '.0'."""
    text = f"{value:.1f}"
    return f"{text.removesuffix('.0')}%"


def month_name(month: str) -> str:
    """'2026-11' becomes 'Nov 2026'."""
    year, number = month.split("-")
    return date(int(year), int(number), 1).strftime("%b %Y")


def month_range(months: list[str]) -> str:
    first, last = months[0], months[-1]
    if first == last:
        return month_name(first)
    if first[:4] == last[:4]:
        return f"{month_name(first)[:3]} to {month_name(last)}"
    return f"{month_name(first)} to {month_name(last)}"


def entity_name(entity: str | None) -> str:
    """'P13 (Winter Jacket)' becomes 'Winter Jacket'; month pairs become month names."""
    text = str(entity or "").strip()
    pair = _MONTH_RANGE.fullmatch(text)
    if pair:
        return f"{month_name(pair[1])} to {month_name(pair[2])}"
    text = re.sub(r"\s*\(\d{4}-\d{2}.*\)$", "", text)
    product = re.fullmatch(r"[\w-]+ \((.+)\)", text)
    return product[1] if product else _MONTH.sub(lambda m: month_name(m[0]), text)


def plain(text: str, currency: str) -> str:
    """Remove product codes, raw months and long decimals from an agent sentence."""
    text = _MONTH_RANGE.sub(lambda m: f"{month_name(m[1])} to {month_name(m[2])}", text)
    text = _MONTH.sub(lambda m: month_name(m[0]), text)
    text = _PRODUCT_WITH_CODE.sub(
        lambda m: m[1] if any(char.isdigit() for char in m[0].split(" (")[0]) else m[0], text
    )
    text = _MONEY_AFTER.sub(
        lambda m: money(float(m[1].replace(",", "")), currency) if m[2] == currency else m[0], text
    )
    text = _PERCENT.sub(lambda m: percent(float(m[1])), text)
    return re.sub(r"\b(?:Channel|Category) '([^']+)'", r"\1", text)
