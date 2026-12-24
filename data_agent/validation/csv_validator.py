"""BusinessPulse Analytics CSV Schema Validation Module.

Provides a fixed 10-column schema definition and modular validation functions
for uploaded sales CSV datasets. Never guesses, invents, or silently fills
missing columns or values.
"""

from __future__ import annotations

import csv
import io
import json
import math
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, BinaryIO, Callable, TextIO, Union

from config import ALLOWED_ORDER_STATUSES

CSVSource = Union[str, Path, TextIO, BinaryIO]

COLUMN_IMPACT_NOTES: dict[str, str] = {
    "unit_cost": "Profit analysis cannot proceed.",
    "order_date": "Monthly performance analysis cannot proceed.",
}

_INT_PATTERN = re.compile(r"^[+-]?\d+$")
_FLOAT_PATTERN = re.compile(r"^[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?$")
_DATE_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")


@dataclass(frozen=True)
class ColumnRule:
    """Validation specification for a single CSV schema column."""

    name: str
    data_type: str
    required: bool
    allow_empty: bool
    rule_description: str
    validator: Callable[[str], str | None]


def _validate_non_empty_string(value: str) -> str | None:
    if not value.strip():
        return "Value must be a non-empty string."
    return None


def _validate_iso_date(value: str) -> str | None:
    if not _DATE_PATTERN.match(value):
        return f"Invalid date '{value}'. Expected YYYY-MM-DD format."
    try:
        datetime.strptime(value, "%Y-%m-%d")
    except ValueError:
        return f"Invalid calendar date '{value}'. Expected a valid YYYY-MM-DD date."
    return None


def _validate_positive_integer(value: str) -> str | None:
    if not _INT_PATTERN.match(value):
        return f"Invalid integer '{value}'. Expected a whole number."
    parsed = int(value)
    if parsed <= 0:
        return f"Invalid quantity {parsed}. Quantity must be greater than 0."
    return None


def _validate_non_negative_float(label: str) -> Callable[[str], str | None]:
    def _validator(value: str) -> str | None:
        if not _FLOAT_PATTERN.match(value):
            return f"Invalid numeric {label} '{value}'. Expected a decimal number."
        parsed = float(value)
        if not math.isfinite(parsed):
            return f"Invalid numeric {label} '{value}'. Value must be finite."
        if parsed < 0:
            return f"Invalid {label} {parsed}. Value cannot be negative."
        return None

    return _validator


def _validate_discount(value: str) -> str | None:
    if not _FLOAT_PATTERN.match(value):
        return f"Invalid numeric discount '{value}'. Expected a percentage between 0 and 100."
    parsed = float(value)
    if not math.isfinite(parsed):
        return f"Invalid numeric discount '{value}'. Value must be finite."
    if parsed < 0 or parsed > 100:
        return f"Invalid discount {parsed}. Discount must be between 0 and 100."
    return None


def _validate_order_status(value: str) -> str | None:
    normalized = value.strip().lower()
    if normalized not in ALLOWED_ORDER_STATUSES:
        allowed = ", ".join(ALLOWED_ORDER_STATUSES)
        return f"Invalid order_status '{value}'. Allowed values: {allowed}."
    return None


CSV_SCHEMA: dict[str, ColumnRule] = {
    "order_id": ColumnRule(
        name="order_id",
        data_type="string",
        required=True,
        allow_empty=False,
        rule_description="Non-empty order identifier string.",
        validator=_validate_non_empty_string,
    ),
    "order_date": ColumnRule(
        name="order_date",
        data_type="date",
        required=True,
        allow_empty=False,
        rule_description="Valid calendar date in YYYY-MM-DD format.",
        validator=_validate_iso_date,
    ),
    "product_id": ColumnRule(
        name="product_id",
        data_type="string",
        required=True,
        allow_empty=False,
        rule_description="Non-empty product identifier string.",
        validator=_validate_non_empty_string,
    ),
    "product_name": ColumnRule(
        name="product_name",
        data_type="string",
        required=True,
        allow_empty=False,
        rule_description="Non-empty product name string.",
        validator=_validate_non_empty_string,
    ),
    "category": ColumnRule(
        name="category",
        data_type="string",
        required=True,
        allow_empty=False,
        rule_description="Non-empty product category string.",
        validator=_validate_non_empty_string,
    ),
    "quantity": ColumnRule(
        name="quantity",
        data_type="integer",
        required=True,
        allow_empty=False,
        rule_description="Positive integer (> 0).",
        validator=_validate_positive_integer,
    ),
    "unit_price": ColumnRule(
        name="unit_price",
        data_type="float",
        required=True,
        allow_empty=False,
        rule_description="Non-negative finite number (>= 0).",
        validator=_validate_non_negative_float("unit_price"),
    ),
    "unit_cost": ColumnRule(
        name="unit_cost",
        data_type="float",
        required=True,
        allow_empty=False,
        rule_description="Non-negative finite number (>= 0).",
        validator=_validate_non_negative_float("unit_cost"),
    ),
    "discount": ColumnRule(
        name="discount",
        data_type="float",
        required=True,
        allow_empty=False,
        rule_description="Finite percentage number between 0 and 100 inclusive.",
        validator=_validate_discount,
    ),
    "order_status": ColumnRule(
        name="order_status",
        data_type="string",
        required=True,
        allow_empty=False,
        rule_description=f"Allowed status string ({', '.join(ALLOWED_ORDER_STATUSES)}).",
        validator=_validate_order_status,
    ),
}

REQUIRED_COLUMNS: tuple[str, ...] = tuple(CSV_SCHEMA.keys())


def get_schema() -> dict[str, dict[str, Any]]:
    """Return a serializable description of the fixed CSV schema."""
    return {
        col: {
            "data_type": rule.data_type,
            "required": rule.required,
            "allow_empty": rule.allow_empty,
            "rule": rule.rule_description,
        }
        for col, rule in CSV_SCHEMA.items()
    }


def _resolve_file_name(source: CSVSource, file_name: str | None) -> str:
    if file_name:
        return file_name
    if isinstance(source, (str, Path)):
        return Path(source).name
    name = getattr(source, "name", None)
    if isinstance(name, str) and name:
        return Path(name).name
    return "uploaded.csv"


def _read_text_from_source(source: CSVSource) -> str:
    if isinstance(source, (str, Path)):
        path = Path(source)
        if not path.exists():
            raise FileNotFoundError(f"CSV file not found: {path}")
        return path.read_text(encoding="utf-8-sig")

    raw = source.read()
    if isinstance(raw, bytes):
        return raw.decode("utf-8-sig")
    if raw.startswith("\ufeff"):
        return raw.lstrip("\ufeff")
    return raw


def check_required_columns(headers: list[str]) -> tuple[list[str], list[str]]:
    """Identify missing required columns and duplicate header names."""
    seen: set[str] = set()
    duplicate_headers: list[str] = []
    for header in headers:
        if header in seen and header not in duplicate_headers:
            duplicate_headers.append(header)
        seen.add(header)

    missing_columns = [col for col in REQUIRED_COLUMNS if col not in seen]
    return missing_columns, duplicate_headers


def _validate_rows(
    headers: list[str],
    data_rows: list[list[str]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], int]:
    """Validate cell values, empty cells, and duplicate records across rows."""
    invalid_by_col: dict[str, list[dict[str, Any]]] = {}
    empty_by_col: dict[str, list[int]] = {}
    seen_records: set[tuple[str, ...]] = set()
    duplicate_rows = 0

    present_schema_cols = [
        (idx, header, CSV_SCHEMA[header])
        for idx, header in enumerate(headers)
        if header in CSV_SCHEMA
    ]

    for row_offset, raw_row in enumerate(data_rows, start=2):
        # Detect structural row length mismatch without silently filling missing cells.
        if len(raw_row) != len(headers):
            invalid_by_col.setdefault("_row_structure", []).append(
                {
                    "row": row_offset,
                    "value": raw_row,
                    "reason": (
                        f"Row has {len(raw_row)} column(s), expected {len(headers)}."
                    ),
                }
            )

        normalized_record = tuple(cell.strip() for cell in raw_row)
        if normalized_record in seen_records:
            duplicate_rows += 1
        else:
            seen_records.add(normalized_record)

        for idx, col_name, rule in present_schema_cols:
            if idx >= len(raw_row):
                continue
            cell_value = raw_row[idx].strip()

            if cell_value == "":
                empty_by_col.setdefault(col_name, []).append(row_offset)
                continue

            error_reason = rule.validator(cell_value)
            if error_reason is not None:
                invalid_by_col.setdefault(col_name, []).append(
                    {
                        "row": row_offset,
                        "value": cell_value,
                        "reason": error_reason,
                    }
                )

    invalid_columns: list[dict[str, Any]] = []
    for col_name, errors in invalid_by_col.items():
        if col_name == "_row_structure":
            invalid_columns.append(
                {
                    "column": "_row_structure",
                    "expected_type": "csv_row",
                    "rule": "Each row must match the header column count.",
                    "invalid_count": len(errors),
                    "errors": errors,
                }
            )
        else:
            rule = CSV_SCHEMA[col_name]
            invalid_columns.append(
                {
                    "column": col_name,
                    "expected_type": rule.data_type,
                    "rule": rule.rule_description,
                    "invalid_count": len(errors),
                    "errors": errors,
                }
            )

    empty_values: list[dict[str, Any]] = [
        {
            "column": col_name,
            "empty_count": len(rows),
            "rows": rows,
        }
        for col_name, rows in empty_by_col.items()
    ]

    return invalid_columns, empty_values, duplicate_rows


def _build_message(
    *,
    valid: bool,
    total_rows: int,
    missing_columns: list[str],
    invalid_columns: list[dict[str, Any]],
    empty_values: list[dict[str, Any]],
    duplicate_rows: int,
    duplicate_headers: list[str],
) -> str:
    if valid:
        return (
            f"Validation passed for {total_rows} row(s). "
            "All 10 required columns and values are valid. Dataset is ready for analysis."
        )

    parts: list[str] = []

    if missing_columns:
        if len(missing_columns) == 1:
            parts.append(
                f"Your dataset is missing the required {missing_columns[0]} column."
            )
        else:
            joined = ", ".join(missing_columns)
            parts.append(f"Your dataset is missing the required columns: {joined}.")

        for col in missing_columns:
            if col in COLUMN_IMPACT_NOTES:
                parts.append(COLUMN_IMPACT_NOTES[col])

    if duplicate_headers:
        parts.append(
            f"Duplicate header column(s) detected: {', '.join(duplicate_headers)}."
        )

    if total_rows == 0 and not missing_columns:
        parts.append("The CSV file contains headers but no data rows.")

    if invalid_columns:
        col_summaries = [
            f"{entry['column']} ({entry['invalid_count']} invalid)"
            for entry in invalid_columns
        ]
        parts.append(
            f"Invalid values detected in: {', '.join(col_summaries)}."
        )

    if empty_values:
        empty_summaries = [
            f"{entry['column']} ({entry['empty_count']} empty)"
            for entry in empty_values
        ]
        parts.append(
            f"Empty values detected in: {', '.join(empty_summaries)}."
        )

    if duplicate_rows > 0:
        parts.append(f"Detected {duplicate_rows} duplicate row(s).")

    if not missing_columns and parts:
        parts.append("Analysis is blocked until all data quality issues are resolved.")

    return " ".join(parts)


def validate_csv(source: CSVSource, file_name: str | None = None) -> dict[str, Any]:
    """Validate an uploaded CSV against the fixed BusinessPulse Analytics schema."""
    resolved_name = _resolve_file_name(source, file_name)
    text = _read_text_from_source(source)

    if not text.strip():
        return {
            "file_name": resolved_name,
            "valid": False,
            "total_rows": 0,
            "missing_columns": list(REQUIRED_COLUMNS),
            "invalid_columns": [],
            "empty_values": [],
            "duplicate_rows": 0,
            "analysis_status": "blocked",
            "message": (
                "The uploaded CSV file is empty. "
                "All 10 required columns are missing. Analysis cannot proceed."
            ),
        }

    reader = csv.reader(io.StringIO(text, newline=""))
    rows = list(reader)
    if not rows:
        return {
            "file_name": resolved_name,
            "valid": False,
            "total_rows": 0,
            "missing_columns": list(REQUIRED_COLUMNS),
            "invalid_columns": [],
            "empty_values": [],
            "duplicate_rows": 0,
            "analysis_status": "blocked",
            "message": (
                "The uploaded CSV file contains no readable rows. "
                "Analysis cannot proceed."
            ),
        }

    headers = [header.strip() for header in rows[0]]
    data_rows = rows[1:]
    total_rows = len(data_rows)

    missing_columns, duplicate_headers = check_required_columns(headers)
    invalid_columns, empty_values, duplicate_rows = _validate_rows(headers, data_rows)

    has_issues = any(
        [
            bool(missing_columns),
            bool(duplicate_headers),
            total_rows == 0,
            bool(invalid_columns),
            bool(empty_values),
            duplicate_rows > 0,
        ]
    )
    valid = not has_issues
    analysis_status = "ready" if valid else "blocked"

    message = _build_message(
        valid=valid,
        total_rows=total_rows,
        missing_columns=missing_columns,
        invalid_columns=invalid_columns,
        empty_values=empty_values,
        duplicate_rows=duplicate_rows,
        duplicate_headers=duplicate_headers,
    )

    return {
        "file_name": resolved_name,
        "valid": valid,
        "total_rows": total_rows,
        "missing_columns": missing_columns,
        "invalid_columns": invalid_columns,
        "empty_values": empty_values,
        "duplicate_rows": duplicate_rows,
        "analysis_status": analysis_status,
        "message": message,
    }


def validate_csv_json(
    source: CSVSource,
    file_name: str | None = None,
    *,
    indent: int = 2,
) -> str:
    """Validate an uploaded CSV and return the report formatted as a JSON string."""
    report = validate_csv(source, file_name=file_name)
    return json.dumps(report, indent=indent)
