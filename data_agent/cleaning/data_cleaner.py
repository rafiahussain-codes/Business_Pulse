"""Dataset cleaning functions for BusinessPulse Analytics Data Agent.

Performs non-destructive initial cleaning (Step 1) and approved final
cleaning (Step 7) using pandas on a working copy while preserving the
original uploaded CSV file.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from config import normalize_order_status
from data_agent.cleaning.column_aliases import map_columns, normalize_column_name
from data_agent.cleaning.format_rules import (
    clean_numeric_column,
    detect_day_month_order,
    parse_numeric_date,
    read_csv_rows,
    resolve_discount,
)

logger = logging.getLogger(__name__)

_AMBIGUOUS_NUMERIC_DATE_RE = re.compile(r"^\d{1,2}[/-]\d{1,2}[/-]\d{2,4}$")
_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_ISO_SLASH_DATE_RE = re.compile(r"^\d{4}/\d{2}/\d{2}$")
_ISO_TIMESTAMP_RE = re.compile(
    r"^(\d{4}-\d{2}-\d{2})[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?$"
)

_NAMED_MONTH_FORMATS: tuple[str, ...] = (
    "%d-%b-%Y",
    "%d %b %Y",
    "%b %d, %Y",
    "%b %d %Y",
    "%d-%B-%Y",
    "%d %B %Y",
    "%B %d, %Y",
    "%B %d %Y",
)


@dataclass
class InitialCleanResult:
    """Output of Step 1 initial cleaning on a working copy."""

    file_name: str
    source_path: Path
    original_rows: int
    raw_headers: list[str]
    normalized_headers: list[str]
    mapped_headers: list[str]
    duplicate_columns: list[str]
    working_df: pd.DataFrame
    column_index_map: dict[str, str]
    duplicate_rows_detected: int
    duplicate_row_numbers: list[int]
    empty_values: list[dict[str, Any]]
    date_issues: dict[str, list[dict[str, Any]]]
    mapping_report: list[dict[str, Any]] = field(default_factory=list)
    column_conflicts: list[dict[str, Any]] = field(default_factory=list)
    ambiguous_columns: list[dict[str, Any]] = field(default_factory=list)
    discount_metadata: dict[str, Any] = field(default_factory=dict)
    cleaning_log: list[str] = field(default_factory=list)
    structural_row_errors: list[dict[str, Any]] = field(default_factory=list)
    assumed_order_status: bool = False
    unknown_status_values: list[str] = field(default_factory=list)
    unknown_status_count: int = 0
    shipped_as_pending_count: int = 0
    is_empty_file: bool = False
    notes: list[str] = field(default_factory=list)


@dataclass
class FinalCleanResult:
    """Output of Step 7 final approved cleaning."""

    cleaned_df: pd.DataFrame
    cleaned_rows: int
    duplicate_rows_removed: int
    cleaning_log: list[str]


def normalize_safe_date(raw_value: str) -> tuple[str, str]:
    """Normalize safely recognizable date formats to YYYY-MM-DD.

    Returns a tuple of (resulting_value, status), where status is one of:
    'empty', 'valid', 'ambiguous', or 'invalid'.
    Ambiguous numeric formats (e.g. MM/DD/YYYY vs DD/MM/YYYY) are never guessed.
    """
    value = raw_value.strip()
    if not value:
        return "", "empty"

    if _ISO_DATE_RE.match(value):
        try:
            parsed = datetime.strptime(value, "%Y-%m-%d")
            return parsed.strftime("%Y-%m-%d"), "valid"
        except ValueError:
            return value, "invalid"

    if _ISO_SLASH_DATE_RE.match(value):
        try:
            parsed = datetime.strptime(value, "%Y/%m/%d")
            return parsed.strftime("%Y-%m-%d"), "valid"
        except ValueError:
            return value, "invalid"

    ts_match = _ISO_TIMESTAMP_RE.match(value)
    if ts_match:
        date_part = ts_match.group(1)
        try:
            parsed = datetime.strptime(date_part, "%Y-%m-%d")
            return parsed.strftime("%Y-%m-%d"), "valid"
        except ValueError:
            return value, "invalid"

    if _AMBIGUOUS_NUMERIC_DATE_RE.match(value):
        return value, "ambiguous"

    for fmt in _NAMED_MONTH_FORMATS:
        try:
            parsed = datetime.strptime(value, fmt)
            return parsed.strftime("%Y-%m-%d"), "valid"
        except ValueError:
            continue

    return value, "invalid"


def _make_internal_keys(normalized_headers: list[str]) -> list[str]:
    """Create unique internal DataFrame column keys without dropping duplicates."""
    counts: dict[str, int] = {}
    keys: list[str] = []
    for col in normalized_headers:
        count = counts.get(col, 0)
        counts[col] = count + 1
        keys.append(col if count == 0 else f"{col}__dup_{count}")
    return keys


def initial_clean(file_path: str | Path) -> InitialCleanResult:
    """Run Step 1 initial non-destructive cleaning on a CSV file.

    Preserves the original file on disk, creates a pandas working copy,
    standardizes headers, maps column aliases, trims whitespace, detects
    duplicate columns and exact duplicate rows, identifies empty values, and
    safely normalizes unambiguous date formats.
    """
    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"CSV file not found: {path}")

    rows, notes = read_csv_rows(path.read_bytes())
    file_name = path.name
    cleaning_log: list[str] = []

    if not rows:
        logger.warning("Uploaded file '%s' is empty.", file_name)
        return InitialCleanResult(
            file_name=file_name,
            source_path=path,
            original_rows=0,
            raw_headers=[],
            normalized_headers=[],
            mapped_headers=[],
            duplicate_columns=[],
            working_df=pd.DataFrame(),
            column_index_map={},
            duplicate_rows_detected=0,
            duplicate_row_numbers=[],
            empty_values=[],
            date_issues={"invalid": [], "ambiguous": [], "missing": []},
            cleaning_log=["Detected empty CSV file (0 bytes or whitespace only)."],
            is_empty_file=True,
        )

    raw_headers = rows[0]
    data_rows = rows[1:]
    mapping_result = map_columns(raw_headers)
    normalized_headers = mapping_result.normalized_headers
    mapped_headers = mapping_result.mapped_headers
    duplicate_columns = mapping_result.duplicate_columns

    if raw_headers != normalized_headers:
        cleaning_log.append(
            f"Normalized headers to lowercase snake_case: {raw_headers} -> {normalized_headers}"
        )

    for rename_msg in mapping_result.automatic_renames:
        cleaning_log.append(rename_msg)

    for amb in mapping_result.ambiguous_columns:
        cleaning_log.append(
            f"Preserved ambiguous column '{amb['original_column']}' without auto-mapping: {amb['notes']}"
        )

    for conflict in mapping_result.column_conflicts:
        cleaning_log.append(f"Column mapping conflict: {conflict['reason']}")

    original_rows = len(data_rows)
    header_len = len(mapped_headers)

    structural_row_errors: list[dict[str, Any]] = []
    padded_rows: list[list[str]] = []
    for idx, row in enumerate(data_rows, start=2):
        if len(row) != header_len:
            structural_row_errors.append(
                {
                    "row": idx,
                    "column": "_row_structure",
                    "value": str(row),
                    "reason": f"Row has {len(row)} cell(s), expected {header_len}.",
                }
            )
            if len(row) < header_len:
                padded_rows.append(row + [""] * (header_len - len(row)))
            else:
                padded_rows.append(row[:header_len])
        else:
            padded_rows.append(list(row))

    internal_keys = _make_internal_keys(mapped_headers)
    working_df = pd.DataFrame(padded_rows, columns=internal_keys, dtype=str)

    # Trim leading/trailing spaces and collapse multiple internal spaces in text cells.
    trimmed_count = 0
    for key in internal_keys:
        original_series = working_df[key]
        cleaned_series = original_series.map(
            lambda v: re.sub(r"\s+", " ", v.strip()) if isinstance(v, str) else ""
        )
        trimmed_count += int((original_series != cleaned_series).sum())
        working_df[key] = cleaned_series

    if trimmed_count > 0:
        cleaning_log.append(
            f"Trimmed unnecessary whitespace from {trimmed_count} cell value(s)."
        )

    # Map unique (non-conflicting) mapped column names to internal keys.
    column_index_map: dict[str, str] = {}
    for mapped_col, internal_key in zip(mapped_headers, internal_keys):
        if mapped_col not in duplicate_columns:
            column_index_map[mapped_col] = internal_key

    # Safely normalize recognizable dates in order_date if unambiguously present.
    date_issues: dict[str, list[dict[str, Any]]] = {
        "invalid": [],
        "ambiguous": [],
        "missing": [],
    }
    if "order_date" in column_index_map and original_rows > 0:
        date_key = column_index_map["order_date"]
        normalized_date_count = 0
        new_dates: list[str] = []

        raw_dates = working_df[date_key].tolist()
        day_month_order = detect_day_month_order(raw_dates)
        if day_month_order:
            pattern = "day/month/year" if day_month_order == "dmy" else "month/day/year"
            notes.append(f"Dates were read as {pattern}, because some dates in the file only fit that order.")

        for row_idx, raw_date in enumerate(raw_dates, start=2):
            norm_val, status = normalize_safe_date(raw_date)
            if day_month_order and status in ("ambiguous", "invalid"):
                parsed_date = parse_numeric_date(raw_date, day_month_order)
                if parsed_date:
                    norm_val, status = parsed_date, "valid"
            if status == "valid":
                if norm_val != raw_date:
                    normalized_date_count += 1
                new_dates.append(norm_val)
            elif status == "empty":
                date_issues["missing"].append(
                    {"row": row_idx, "value": raw_date, "reason": "Empty order_date."}
                )
                new_dates.append(raw_date)
            elif status == "ambiguous":
                date_issues["ambiguous"].append(
                    {
                        "row": row_idx,
                        "value": raw_date,
                        "reason": (
                            f"Ambiguous date format '{raw_date}'. "
                            "Use unambiguous YYYY-MM-DD format."
                        ),
                    }
                )
                new_dates.append(raw_date)
            else:
                date_issues["invalid"].append(
                    {
                        "row": row_idx,
                        "value": raw_date,
                        "reason": f"Invalid date '{raw_date}'. Expected YYYY-MM-DD.",
                    }
                )
                new_dates.append(raw_date)

        working_df[date_key] = new_dates
        if normalized_date_count > 0:
            cleaning_log.append(
                f"Safely normalized {normalized_date_count} recognizable date(s) to YYYY-MM-DD."
            )

    # Fill in optional columns the store did not export, and say so.
    if original_rows > 0:
        for column, default, note in (
            ("discount", "0", "No discount column found; sales were calculated without discounts. "
             "If you give discounts, add that column, otherwise revenue and profit will look too high."),
            ("category", "Uncategorized", "No category column found; all products are shown as 'Uncategorized'."),
        ):
            if column not in mapped_headers and column not in duplicate_columns:
                working_df[column] = default
                mapped_headers = [*mapped_headers, column]
                column_index_map[column] = column
                notes.append(note)

    # Read numbers written the way people write them: 'Rs 1,200', '10%', '2.0'.
    discount_metadata = dict(mapping_result.discount_metadata)
    if original_rows > 0:
        for column in ("quantity", "unit_price", "unit_cost", "discount"):
            if column in column_index_map:
                key = column_index_map[column]
                working_df[key], column_notes = clean_numeric_column(working_df[key], column)
                notes.extend(column_notes)
        if column_index_map.get("discount") == "discount":
            working_df["discount"], unit, column_notes = resolve_discount(
                working_df, discount_metadata.get("source_column"), discount_metadata.get("unit") or "percentage"
            )
            discount_metadata["unit"] = unit
            notes.extend(column_notes)
    cleaning_log.extend(notes)

    # Identify empty values across non-duplicated columns.
    empty_values: list[dict[str, Any]] = []
    for norm_col, internal_key in column_index_map.items():
        empty_mask = working_df[internal_key] == ""
        if empty_mask.any():
            empty_rows = [int(i) + 2 for i in working_df.index[empty_mask]]
            empty_values.append(
                {
                    "column": norm_col,
                    "empty_count": len(empty_rows),
                    "rows": empty_rows,
                }
            )

    # Normalize order_status values (or default to Delivered when status column is absent).
    assumed_order_status = False
    unknown_status_values: list[str] = []
    unknown_status_count = 0
    shipped_as_pending_count = 0

    if "order_status" in column_index_map and original_rows > 0:
        status_key = column_index_map["order_status"]
        normalized_statuses: list[str] = []
        seen_unknown: set[str] = set()
        for raw_st in working_df[status_key].tolist():
            if raw_st == "":
                normalized_statuses.append("")
                continue
            canonical, is_unknown, was_shipped = normalize_order_status(raw_st)
            normalized_statuses.append(canonical)
            if was_shipped:
                shipped_as_pending_count += 1
            if is_unknown:
                unknown_status_count += 1
                if raw_st not in seen_unknown:
                    seen_unknown.add(raw_st)
                    unknown_status_values.append(raw_st)
        working_df[status_key] = normalized_statuses
        if shipped_as_pending_count > 0:
            cleaning_log.append(
                f"Mapped {shipped_as_pending_count} 'shipped' row(s) to 'Pending' (kept separate from 'Delivered')."
            )
        if unknown_status_count > 0:
            cleaning_log.append(
                f"Warning: {unknown_status_count} row(s) had unrecognized order_status {unknown_status_values}; normalized to 'Unknown'."
            )
    elif "order_status" not in column_index_map and "order_status" not in duplicate_columns:
        assumed_order_status = True
        if original_rows > 0:
            working_df["order_status"] = "Delivered"
        cleaning_log.append(
            "Warning: 'order_status' column not found; treating all rows as 'Delivered' (completed)."
        )

    # Detect exact duplicate rows across ALL columns (never by order_id alone).
    duplicate_mask = working_df.duplicated(keep="first") if original_rows > 0 else pd.Series(dtype=bool)
    duplicate_row_numbers = [int(i) + 2 for i in working_df.index[duplicate_mask]] if original_rows > 0 else []
    duplicate_rows_detected = len(duplicate_row_numbers)

    if duplicate_rows_detected > 0:
        cleaning_log.append(
            f"Detected {duplicate_rows_detected} exact duplicate row(s) at CSV row(s): {duplicate_row_numbers}."
        )

    logger.info(
        "Initial cleaning completed for '%s': %d original rows, %d duplicate rows detected.",
        file_name,
        original_rows,
        duplicate_rows_detected,
    )

    return InitialCleanResult(
        file_name=file_name,
        source_path=path,
        original_rows=original_rows,
        raw_headers=raw_headers,
        normalized_headers=normalized_headers,
        mapped_headers=mapped_headers,
        duplicate_columns=duplicate_columns,
        working_df=working_df,
        column_index_map=column_index_map,
        duplicate_rows_detected=duplicate_rows_detected,
        duplicate_row_numbers=duplicate_row_numbers,
        empty_values=empty_values,
        date_issues=date_issues,
        mapping_report=mapping_result.mapping_report,
        column_conflicts=mapping_result.column_conflicts,
        ambiguous_columns=mapping_result.ambiguous_columns,
        discount_metadata=discount_metadata,
        cleaning_log=cleaning_log,
        structural_row_errors=structural_row_errors,
        assumed_order_status=assumed_order_status,
        unknown_status_values=unknown_status_values,
        unknown_status_count=unknown_status_count,
        shipped_as_pending_count=shipped_as_pending_count,
        is_empty_file=False,
        notes=notes,
    )


def final_clean(initial_result: InitialCleanResult) -> FinalCleanResult:
    """Apply Step 7 approved final cleaning operations on the working copy.

    Removes exact duplicate rows, normalizes order_status to lowercase and
    numeric fields to clean canonical formatting, and logs every modification.
    Never modifies the original file or fabricates missing values.
    """
    cleaned_df = initial_result.working_df.copy()
    log = list(initial_result.cleaning_log)

    duplicate_rows_removed = 0
    if not cleaned_df.empty and initial_result.duplicate_rows_detected > 0:
        dup_mask = cleaned_df.duplicated(keep="first")
        for idx in cleaned_df.index[dup_mask]:
            row_dict = cleaned_df.loc[idx].to_dict()
            log.append(
                f"Removed exact duplicate row at CSV line {int(idx) + 2}: {row_dict}"
            )
        duplicate_rows_removed = int(dup_mask.sum())
        cleaned_df = cleaned_df.loc[~dup_mask].reset_index(drop=True)

    # Canonicalize order_status using canonical Title Case mapping.
    if "order_status" in cleaned_df.columns and not cleaned_df.empty:
        before = cleaned_df["order_status"].copy()
        cleaned_df["order_status"] = cleaned_df["order_status"].map(
            lambda v: normalize_order_status(v)[0]
        )
        changed = int((before != cleaned_df["order_status"]).sum())
        if changed > 0:
            log.append(
                f"Standardized 'order_status' to canonical status values for {changed} row(s)."
            )

    # Canonicalize numeric types safely (only after validation passed).
    if "quantity" in cleaned_df.columns and not cleaned_df.empty:
        cleaned_df["quantity"] = cleaned_df["quantity"].astype(int)
        log.append("Cast 'quantity' column to integer.")

    for float_col in ("unit_price", "unit_cost", "discount"):
        if float_col in cleaned_df.columns and not cleaned_df.empty:
            parsed = pd.to_numeric(cleaned_df[float_col], errors="coerce")
            if float_col == "unit_cost" and parsed.isna().any():
                # Profit on part of the sales would mislead, so cost is dropped as a whole.
                parsed = pd.Series(np.nan, index=cleaned_df.index)
                log.append("Some product costs are missing; profit will be shown as not available.")
            cleaned_df[float_col] = parsed.round(4)
            log.append(f"Standardized '{float_col}' column as float.")

    cleaned_rows = len(cleaned_df)
    log.append(
        f"Final cleaning completed: {initial_result.original_rows} original row(s) -> {cleaned_rows} cleaned row(s)."
    )

    logger.info(
        "Final cleaning completed for '%s': removed %d duplicate row(s), %d cleaned row(s).",
        initial_result.file_name,
        duplicate_rows_removed,
        cleaned_rows,
    )

    return FinalCleanResult(
        cleaned_df=cleaned_df,
        cleaned_rows=cleaned_rows,
        duplicate_rows_removed=duplicate_rows_removed,
        cleaning_log=log,
    )
