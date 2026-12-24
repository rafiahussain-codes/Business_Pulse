"""Format rules for real-world CSV exports.

Every rule either converts a value whose meaning is certain or leaves it alone
so validation can report it. Each conversion returns a plain-language note.
"""

from __future__ import annotations

import csv
import io
import re
from datetime import datetime

import pandas as pd

_DELIMITERS = ",;\t|"
_NUMERIC_DATE_RE = re.compile(r"^(\d{1,2})[/.-](\d{1,2})[/.-](\d{4}|\d{2})(?:[ T]\d{1,2}:\d{2}.*)?$")
_CURRENCY_RE = re.compile(r"^(rs\.?|pkr|₨|\$|usd|€|eur|£|gbp)\s*|\s*(rs\.?|pkr|₨|\$|usd|€|eur|£|gbp)$", re.I)
_CURRENCY_NAMES = {"rs": "PKR", "rs.": "PKR", "pkr": "PKR", "₨": "PKR", "$": "USD", "usd": "USD",
                   "€": "EUR", "eur": "EUR", "£": "GBP", "gbp": "GBP"}
# 1,200 / 12,34,567 (lakh grouping) / 1,200.50, but never 12,50 (could be a decimal comma).
_THOUSANDS_RE = re.compile(r"^-?\d{1,3}(?:,\d{2,3})*,\d{3}(?:\.\d+)?$")
_WHOLE_RE = re.compile(r"^-?\d+\.0+$")


def read_csv_rows(raw: bytes) -> tuple[list[list[str]], list[str]]:
    """Decode and parse CSV bytes, dropping fully blank lines."""
    notes: list[str] = []
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        text = raw.decode("utf-16", errors="replace")
    else:
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = raw.decode("cp1252", errors="replace")
            notes.append("File was not UTF-8; it was read as Windows (Excel) text.")

    first_line = next((ln for ln in text.splitlines() if ln.strip()), "")
    delimiter = max(_DELIMITERS, key=first_line.count) if first_line else ","
    if first_line.count(delimiter) == 0:
        delimiter = ","
    if delimiter != ",":
        name = {";": "semicolon", "\t": "tab", "|": "pipe"}[delimiter]
        notes.append(f"Columns are separated by {name} instead of comma; read accordingly.")

    all_rows = list(csv.reader(io.StringIO(text, newline=""), delimiter=delimiter))
    # Blank lines at the end are harmless; blank lines in the middle are kept so that
    # reported row numbers still match the customer's file.
    while all_rows and not any(cell.strip() for cell in all_rows[-1]):
        all_rows.pop()
    return all_rows, notes


def detect_day_month_order(values: list[str]) -> str | None:
    """Return 'dmy' or 'mdy' only when the column itself proves the order."""
    first_over = second_over = False
    for value in values:
        match = _NUMERIC_DATE_RE.match(value)
        if match:
            first_over |= int(match.group(1)) > 12
            second_over |= int(match.group(2)) > 12
    if first_over == second_over:
        return None
    return "dmy" if first_over else "mdy"


def parse_numeric_date(value: str, order: str) -> str | None:
    match = _NUMERIC_DATE_RE.match(value)
    if not match:
        return None
    first, second, year = match.groups()
    day, month = (first, second) if order == "dmy" else (second, first)
    full_year = int(year) + 2000 if len(year) == 2 else int(year)
    try:
        return datetime(full_year, int(month), int(day)).strftime("%Y-%m-%d")
    except ValueError:
        return None


def clean_numeric_column(series: pd.Series, column: str) -> tuple[pd.Series, list[str]]:
    """Strip one consistent currency symbol, thousands commas, '%' and '.0'."""
    notes: list[str] = []
    currencies: set[str] = set()
    for value in series:
        match = _CURRENCY_RE.search(value)
        if match:
            currencies.add(_CURRENCY_NAMES[(match.group(1) or match.group(2)).lower()])
    if len(currencies) > 1:
        # Mixed currencies cannot be added together; let validation reject them.
        return series, notes

    out = series
    if currencies:
        out = out.map(lambda v: _CURRENCY_RE.sub("", v).strip())
        notes.append(f"Removed the {currencies.pop()} currency label from '{column}'.")
    commas = out.map(lambda v: bool(_THOUSANDS_RE.match(v)))
    if commas.any():
        out = out.where(~commas, out.str.replace(",", "", regex=False))
        notes.append(f"Read {int(commas.sum())} '{column}' value(s) with thousands commas, such as 1,200.")
    if column == "quantity":
        whole = out.map(lambda v: bool(_WHOLE_RE.match(v)))
        if whole.any():
            out = out.where(~whole, out.str.split(".").str[0])
    return out, notes


def resolve_discount(
    df: pd.DataFrame, source_column: str | None, unit: str | None
) -> tuple[pd.Series, str | None, list[str]]:
    """Decide what the discount numbers mean, using the data as evidence.

    Expects cleaned quantity and unit_price columns when they exist.
    """
    series = df["discount"]
    notes: list[str] = []
    percent_sign = series.str.endswith("%")
    filled = series != ""
    if percent_sign.any():
        if not percent_sign[filled].all():
            return series, unit, notes  # Mixed '10%' and '10': leave for validation.
        return series.str.rstrip("% ").str.strip(), "percentage", notes

    nums = pd.to_numeric(series, errors="coerce")
    nonzero = nums[nums > 0]
    if nonzero.empty:
        return series, unit, notes

    if unit == "percentage" and nonzero.max() <= 1 and (nonzero < 1).any():
        notes.append(
            f"Discounts are written as fractions (for example {nonzero.iloc[0]:g}); "
            f"read as {nonzero.iloc[0] * 100:g}%."
        )
        scaled = (nums * 100).round(6).map(lambda v: f"{v:g}")
        return scaled.where(nums.notna(), series), "percentage", notes

    if source_column != "discount":
        return series, unit, notes

    # A column just called 'discount' may hold percentages or money. If the file has
    # its own revenue figure, use whichever reading reproduces it.
    if {"revenue", "quantity", "unit_price"} <= set(df.columns):
        num = {c: pd.to_numeric(df[c].str.replace(",", "", regex=False), errors="coerce")
               for c in ("revenue", "quantity", "unit_price")}
        gross = num["quantity"] * num["unit_price"]
        rows = nums > 0
        tolerance = (num["revenue"].abs() * 0.005).clip(lower=1.0)
        as_pct = ((gross * (1 - nums / 100) - num["revenue"]).abs() <= tolerance)[rows].mean()
        as_amt = ((gross - nums - num["revenue"]).abs() <= tolerance)[rows].mean()
        if max(as_pct, as_amt) >= 0.9 and abs(as_pct - as_amt) > 0.5:
            resolved = "percentage" if as_pct > as_amt else "fixed_amount"
            meaning = "percentages" if resolved == "percentage" else "money amounts per order line"
            notes.append(f"Discounts were read as {meaning}, because that matches the revenue column.")
            return series, resolved, notes

    if (nonzero > 100).mean() >= 0.5:
        notes.append("Discounts were read as money amounts per order line, because most are above 100.")
        return series, "fixed_amount", notes

    notes.append(
        "The 'discount' column was read as percentages (10 = 10% off). "
        "If it holds money amounts, rename it to 'discount_amount' and upload again."
    )
    return series, unit, notes
