"""Dataset validation functions for BusinessPulse Analytics Data Agent.

Implements Step 2 (file limits), Step 3 (required columns), Step 4 (data
types and business constraints), Step 5 (6-to-36-month calendar date history),
and Step 8 (final quality verification on the cleaned DataFrame).
"""

from __future__ import annotations

import calendar
import logging
import math
import re
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

import pandas as pd

from config import (
    ALLOWED_ORDER_STATUSES,
    MAX_HISTORY_MONTHS,
    MAX_ORIGINAL_ROWS,
    MIN_HISTORY_MONTHS,
    STANDARD_COLUMNS,
)
from data_agent.cleaning.data_cleaner import InitialCleanResult

logger = logging.getLogger(__name__)

REQUIRED_COLUMNS: tuple[str, ...] = STANDARD_COLUMNS

_INT_RE = re.compile(r"^[+-]?\d+$")
_FLOAT_RE = re.compile(r"^[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?$")
_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


@dataclass
class ValidationResult:
    """Comprehensive validation report produced by Steps 2-5 or Step 8."""

    file_name: str
    original_rows: int
    row_limit_status: str
    required_columns_found: list[str]
    missing_columns: list[str]
    duplicate_columns: list[str]
    extra_columns: list[str]
    duplicate_rows_detected: int
    duplicate_row_numbers: list[int]
    empty_values: list[dict[str, Any]]
    invalid_values: list[dict[str, Any]]
    earliest_date: str | None
    latest_date: str | None
    history_months: float | None
    date_history_status: str
    columns_with_issues: set[str]
    mapping_report: list[dict[str, Any]]
    column_conflicts: list[dict[str, Any]]
    ambiguous_columns: list[dict[str, Any]]
    discount_metadata: dict[str, Any]
    warnings: list[str]
    assumed_order_status: bool = False
    unknown_status_values: list[str] = None  # type: ignore[assignment]
    is_empty_file: bool = False


def _add_months_clamped(start: date, months: int) -> date:
    total_months = (start.year - 1) * 12 + (start.month - 1) + months
    target_year = total_months // 12 + 1
    target_month = total_months % 12 + 1
    max_day = calendar.monthrange(target_year, target_month)[1]
    return date(target_year, target_month, min(start.day, max_day))


def calculate_calendar_months(earliest: date, latest: date) -> float:
    """Calculate elapsed calendar months between two dates with fractional precision."""
    if latest <= earliest:
        return 0.0

    raw_months = (latest.year - earliest.year) * 12 + (latest.month - earliest.month)
    anchor = _add_months_clamped(earliest, raw_months)

    if latest >= anchor:
        days_in_month = calendar.monthrange(latest.year, latest.month)[1]
        fraction = (latest - anchor).days / days_in_month
        return round(raw_months + fraction, 2)

    prev_months = max(0, raw_months - 1)
    prev_anchor = _add_months_clamped(earliest, prev_months)
    days_in_prev = calendar.monthrange(prev_anchor.year, prev_anchor.month)[1]
    fraction = (latest - prev_anchor).days / days_in_prev
    return round(prev_months + fraction, 2)


def _validate_cell(
    column: str,
    raw_value: Any,
    *,
    discount_unit: str | None = None,
) -> str | None:
    """Validate a single non-empty cell value against column rules."""
    value = str(raw_value).strip()

    if column in ("order_id", "product_id", "product_name", "category"):
        if not value:
            return f"Empty {column} is not allowed."
        return None

    if column == "quantity":
        if not _INT_RE.match(value):
            return f"Invalid quantity '{value}'. Expected a whole integer > 0."
        parsed_qty = int(value)
        if parsed_qty <= 0:
            return f"Invalid quantity {parsed_qty}. Quantity must be greater than 0."
        return None

    if column in ("unit_price", "unit_cost"):
        if not _FLOAT_RE.match(value):
            return f"Invalid numeric {column} '{value}'. Expected a finite number >= 0."
        parsed_num = float(value)
        if not math.isfinite(parsed_num) or parsed_num < 0:
            return f"Invalid {column} '{value}'. Value must be finite and >= 0."
        return None

    if column == "discount":
        if discount_unit == "fixed_amount":
            if not _FLOAT_RE.match(value):
                return f"Invalid discount amount '{value}'. Expected a finite number >= 0."
            parsed_disc = float(value)
            if not math.isfinite(parsed_disc) or parsed_disc < 0:
                return f"Invalid discount amount '{value}'. Value must be finite and >= 0."
            return None

        if not _FLOAT_RE.match(value):
            return f"Invalid discount '{value}'. Expected a percentage between 0 and 100."
        parsed_disc = float(value)
        if not math.isfinite(parsed_disc) or parsed_disc < 0 or parsed_disc > 100:
            return f"Invalid discount '{value}'. Discount must be between 0 and 100."
        return None

    if column == "order_status":
        if value.lower() not in ALLOWED_ORDER_STATUSES:
            allowed = ", ".join(ALLOWED_ORDER_STATUSES)
            return f"Invalid order_status '{value}'. Allowed values: {allowed}."
        return None

    return None


def validate_dataset(
    clean_result: InitialCleanResult,
    *,
    df_override: pd.DataFrame | None = None,
    row_count_override: int | None = None,
) -> ValidationResult:
    """Validate file limits, schema columns, cell values, and date history.

    Can validate either the Step 1 initial clean result or a Step 7 cleaned
    DataFrame (via df_override) for the Step 8 final quality check.
    """
    df = df_override if df_override is not None else clean_result.working_df
    original_rows = (
        row_count_override if row_count_override is not None else clean_result.original_rows
    )

    # Step 2: File limits (checked before duplicate removal).
    if clean_result.is_empty_file or original_rows == 0:
        row_limit_status = "empty"
    elif original_rows > MAX_ORIGINAL_ROWS:
        row_limit_status = "exceeded"
    else:
        row_limit_status = "within_limit"

    # Step 3: Required, missing, duplicate, conflicting, and extra columns (after alias mapping).
    dup_set = set(clean_result.duplicate_columns)
    effective_headers = clean_result.mapped_headers or clean_result.normalized_headers
    present_set = set(effective_headers)

    required_columns_found = [col for col in REQUIRED_COLUMNS if col in present_set]
    missing_columns = [col for col in REQUIRED_COLUMNS if col not in present_set]

    extra_columns: list[str] = []
    seen_extra: set[str] = set()
    for col in effective_headers:
        if col not in REQUIRED_COLUMNS and col not in seen_extra:
            extra_columns.append(col)
            seen_extra.add(col)

    # Step 4: Data validation across present non-duplicated required columns.
    empty_values: list[dict[str, Any]] = []
    invalid_values: list[dict[str, Any]] = list(clean_result.structural_row_errors)
    non_blocking_missing = {"order_status"} if clean_result.assumed_order_status else set()
    columns_with_issues: set[str] = (set(missing_columns) - non_blocking_missing) | dup_set
    for conflict in clean_result.column_conflicts:
        columns_with_issues.add(conflict["target_column"])

    warnings: list[str] = list(clean_result.notes)
    if clean_result.assumed_order_status:
        warnings.append(
            "No 'order_status' column found; treating all rows as 'Delivered' (completed) by default."
        )
    if clean_result.shipped_as_pending_count > 0:
        warnings.append(
            f"Found {clean_result.shipped_as_pending_count} 'shipped' row(s); normalized to 'Pending' (kept separate from 'Delivered')."
        )
    if clean_result.unknown_status_count > 0:
        warnings.append(
            f"Found {clean_result.unknown_status_count} row(s) with unrecognized order_status "
            f"{clean_result.unknown_status_values}; normalized to 'Unknown'."
        )

    if clean_result.structural_row_errors:
        columns_with_issues.add("_row_structure")

    # Map normalized required columns to DataFrame keys safely.
    col_key_map = (
        {col: col for col in df.columns if col in REQUIRED_COLUMNS and col not in dup_set}
        if df_override is not None
        else {
            col: key
            for col, key in clean_result.column_index_map.items()
            if col in REQUIRED_COLUMNS
        }
    )

    for col_name in REQUIRED_COLUMNS:
        if col_name not in col_key_map or df.empty:
            continue

        df_key = col_key_map[col_name]
        series = df[df_key]

        empty_rows: list[int] = []
        for idx, raw_val in enumerate(series.tolist(), start=2):
            val_str = "" if raw_val is None else str(raw_val).strip()
            if val_str == "":
                empty_rows.append(idx)
                continue

            if col_name == "order_date":
                # Handled carefully below with date_issues & history checks.
                continue

            err = _validate_cell(
                col_name,
                val_str,
                discount_unit=clean_result.discount_metadata.get("unit"),
            )
            if err is not None:
                invalid_values.append(
                    {
                        "row": idx,
                        "column": col_name,
                        "value": val_str,
                        "reason": err,
                    }
                )
                columns_with_issues.add(col_name)

        if empty_rows:
            empty_values.append(
                {
                    "column": col_name,
                    "empty_count": len(empty_rows),
                    "rows": empty_rows,
                }
            )
            columns_with_issues.add(col_name)

    # Step 5: Date history validation (6 months min, 36 months max).
    earliest_date_str: str | None = None
    latest_date_str: str | None = None
    history_months: float | None = None

    if "order_date" in missing_columns:
        date_history_status = "missing_column"
    elif "order_date" in dup_set:
        date_history_status = "duplicate_column"
    elif df.empty or "order_date" not in col_key_map:
        date_history_status = "insufficient_valid_dates"
    else:
        date_key = col_key_map["order_date"]
        valid_dates: list[date] = []
        has_date_errors = False

        if df_override is None:
            for issue_type in ("invalid", "ambiguous", "missing"):
                for item in clean_result.date_issues.get(issue_type, []):
                    has_date_errors = True
                    columns_with_issues.add("order_date")
                    if issue_type != "missing":
                        invalid_values.append(
                            {
                                "row": item["row"],
                                "column": "order_date",
                                "value": item["value"],
                                "reason": item["reason"],
                            }
                        )

        for idx, raw_date in enumerate(df[date_key].tolist(), start=2):
            val_str = str(raw_date).strip()
            if _ISO_DATE_RE.match(val_str):
                try:
                    valid_dates.append(datetime.strptime(val_str, "%Y-%m-%d").date())
                except ValueError:
                    if df_override is not None:
                        has_date_errors = True
                        columns_with_issues.add("order_date")
                        invalid_values.append(
                            {
                                "row": idx,
                                "column": "order_date",
                                "value": val_str,
                                "reason": f"Invalid calendar date '{val_str}'.",
                            }
                        )
            elif df_override is not None and val_str != "":
                has_date_errors = True
                columns_with_issues.add("order_date")
                invalid_values.append(
                    {
                        "row": idx,
                        "column": "order_date",
                        "value": val_str,
                        "reason": f"Invalid date '{val_str}'. Expected YYYY-MM-DD.",
                    }
                )

        if valid_dates:
            earliest_dt = min(valid_dates)
            latest_dt = max(valid_dates)
            earliest_date_str = earliest_dt.strftime("%Y-%m-%d")
            latest_date_str = latest_dt.strftime("%Y-%m-%d")
            history_months = calculate_calendar_months(earliest_dt, latest_dt)

        if has_date_errors or not valid_dates:
            date_history_status = "invalid_dates" if has_date_errors else "insufficient_valid_dates"
        elif history_months is not None and history_months < MIN_HISTORY_MONTHS:
            date_history_status = "below_minimum"
            if df_override is None:
                warnings.append(
                    f"Short date history ({history_months} months < {int(MIN_HISTORY_MONTHS)} minimum months); "
                    "proceeding with warning."
                )
        elif history_months is not None and history_months > MAX_HISTORY_MONTHS:
            date_history_status = "exceeds_maximum"
            columns_with_issues.add("order_date")
        else:
            date_history_status = "valid"

    # Recompute duplicate rows when validating df_override (Step 8).
    if df_override is not None:
        dup_mask = df.duplicated(keep="first") if not df.empty else pd.Series(dtype=bool)
        duplicate_row_numbers = [int(i) + 2 for i in df.index[dup_mask]] if not df.empty else []
        duplicate_rows_detected = len(duplicate_row_numbers)
    else:
        duplicate_rows_detected = clean_result.duplicate_rows_detected
        duplicate_row_numbers = clean_result.duplicate_row_numbers

    logger.info(
        "Validation completed for '%s': row_limit=%s, missing_cols=%s, "
        "invalid_values=%d, empty_cols=%d, date_history=%s (%s months).",
        clean_result.file_name,
        row_limit_status,
        missing_columns,
        len(invalid_values),
        len(empty_values),
        date_history_status,
        history_months,
    )

    return ValidationResult(
        file_name=clean_result.file_name,
        original_rows=original_rows,
        row_limit_status=row_limit_status,
        required_columns_found=required_columns_found,
        missing_columns=missing_columns,
        duplicate_columns=clean_result.duplicate_columns,
        extra_columns=extra_columns,
        duplicate_rows_detected=duplicate_rows_detected,
        duplicate_row_numbers=duplicate_row_numbers,
        empty_values=empty_values,
        invalid_values=invalid_values,
        earliest_date=earliest_date_str,
        latest_date=latest_date_str,
        history_months=history_months,
        date_history_status=date_history_status,
        columns_with_issues=columns_with_issues,
        mapping_report=clean_result.mapping_report,
        column_conflicts=clean_result.column_conflicts,
        ambiguous_columns=clean_result.ambiguous_columns,
        discount_metadata=clean_result.discount_metadata,
        warnings=warnings,
        assumed_order_status=clean_result.assumed_order_status,
        unknown_status_values=list(clean_result.unknown_status_values),
        is_empty_file=clean_result.is_empty_file,
    )
