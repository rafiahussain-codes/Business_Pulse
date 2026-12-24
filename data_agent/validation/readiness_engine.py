"""IF/ELSE Analysis Readiness Engine for BusinessPulse Analytics Data Agent.

Evaluates ValidationResult (Step 6) to decide whether the dataset can proceed
to final cleaning and full analytics, or whether it must be routed to error
reporting and partial/blocked analysis classification.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from config import MAX_HISTORY_MONTHS, MAX_ORIGINAL_ROWS, MIN_HISTORY_MONTHS
from data_agent.validation.data_validator import ValidationResult

logger = logging.getLogger(__name__)

ANALYSIS_DEPENDENCIES: dict[str, tuple[str, ...]] = {
    "revenue_analysis": ("quantity", "unit_price", "discount", "order_status"),
    "profit_analysis": ("quantity", "unit_price", "unit_cost", "discount", "order_status"),
    "monthly_performance_analysis": (
        "order_date",
        "quantity",
        "unit_price",
        "discount",
        "order_status",
    ),
    "category_analysis": ("category", "quantity", "unit_price", "discount", "order_status"),
    "product_performance_analysis": (
        "product_id",
        "product_name",
        "quantity",
        "unit_price",
        "discount",
        "order_status",
    ),
    "order_fulfillment_analysis": ("order_id", "order_status", "order_date"),
}


@dataclass
class ReadinessDecision:
    """Decision output produced by Step 6 IF/ELSE readiness engine."""

    proceed_to_final_cleaning: bool
    analysis_readiness: str  # "ready", "partial", or "blocked"
    allowed_analyses: list[str]
    blocked_analyses: list[str]
    failed_requirements: list[str]
    correction_instructions: list[str]


def _build_correction_instructions(
    validation: ValidationResult,
    failed_requirements: list[str],
) -> list[str]:
    instructions: list[str] = []

    if validation.is_empty_file or validation.row_limit_status == "empty":
        instructions.append(
            "Upload a non-empty CSV file containing headers and at least 1 data row."
        )
        return instructions

    if validation.row_limit_status == "exceeded":
        instructions.append(
            f"Reduce the dataset to at most {MAX_ORIGINAL_ROWS:,} original rows "
            f"(current file has {validation.original_rows:,} rows) and re-upload."
        )

    if validation.column_conflicts:
        for conflict in validation.column_conflicts:
            instructions.append(
                f"Resolve column mapping conflict for '{conflict['target_column']}': "
                f"source columns {conflict['source_columns']} both map to '{conflict['target_column']}'. "
                "Keep only one unambiguous column."
            )
    elif validation.duplicate_columns:
        cols = ", ".join(validation.duplicate_columns)
        instructions.append(
            f"Remove or rename duplicate column(s) ({cols}) so each column header is unique."
        )

    blocking_missing = [
        c for c in validation.missing_columns
        if not (c == "order_status" and validation.assumed_order_status)
    ]
    if blocking_missing:
        cols = ", ".join(blocking_missing)
        instructions.append(f"Add the missing required column(s): {cols}.")
        for amb in validation.ambiguous_columns:
            if amb.get("possible_standard_column") in blocking_missing:
                instructions.append(
                    f"Column '{amb['original_column']}' is ambiguous and was not automatically "
                    f"mapped to '{amb['possible_standard_column']}'. {amb['notes']} "
                    f"Rename it to '{amb['possible_standard_column']}' only if its meaning matches."
                )

    if validation.date_history_status == "exceeds_maximum":
        instructions.append(
            f"Limit order_date history to at most {int(MAX_HISTORY_MONTHS)} calendar months / 3 years "
            f"(current span: {validation.history_months} months from "
            f"{validation.earliest_date} to {validation.latest_date})."
        )
    elif validation.date_history_status in ("invalid_dates", "insufficient_valid_dates"):
        instructions.append(
            "Fix all missing, invalid, or ambiguous order_date entries using unambiguous YYYY-MM-DD format."
        )

    for empty_entry in validation.empty_values:
        rows_preview = ", ".join(str(r) for r in empty_entry["rows"][:10])
        suffix = "..." if len(empty_entry["rows"]) > 10 else ""
        instructions.append(
            f"Fill {empty_entry['empty_count']} empty value(s) in '{empty_entry['column']}' "
            f"at CSV row(s): {rows_preview}{suffix}."
        )

    for inv in validation.invalid_values[:15]:
        instructions.append(
            f"Fix invalid value in '{inv['column']}' at CSV row {inv['row']} "
            f"({inv['value']!r}): {inv['reason']}"
        )
    if len(validation.invalid_values) > 15:
        instructions.append(
            f"...and {len(validation.invalid_values) - 15} additional invalid cell(s) listed in invalid_values."
        )

    if failed_requirements:
        instructions.append(
            "After correcting the issues above, please upload the updated CSV file for re-validation."
        )

    return instructions


def evaluate_readiness(validation: ValidationResult) -> ReadinessDecision:
    """Evaluate validation results using explicit IF/ELSE business rules."""
    failed_requirements: list[str] = []

    if validation.is_empty_file or validation.row_limit_status == "empty":
        failed_requirements.append("Dataset contains no data rows.")
    if validation.row_limit_status == "exceeded":
        failed_requirements.append(
            f"Original row count ({validation.original_rows:,}) exceeds maximum limit of {MAX_ORIGINAL_ROWS:,}."
        )
    if validation.column_conflicts:
        for conflict in validation.column_conflicts:
            failed_requirements.append(conflict["reason"])
    elif validation.duplicate_columns:
        failed_requirements.append(
            f"Duplicate column names detected: {', '.join(validation.duplicate_columns)}."
        )
    blocking_missing = [
        c for c in validation.missing_columns
        if not (c == "order_status" and validation.assumed_order_status)
    ]
    if blocking_missing:
        failed_requirements.append(
            f"Missing required columns: {', '.join(blocking_missing)}."
        )
    if validation.empty_values:
        empty_summary = ", ".join(
            f"{e['column']} ({e['empty_count']})" for e in validation.empty_values
        )
        failed_requirements.append(f"Empty values found in: {empty_summary}.")
    if validation.invalid_values:
        failed_requirements.append(
            f"Found {len(validation.invalid_values)} invalid value(s) across dataset cells."
        )
    if validation.date_history_status in (
        "exceeds_maximum",
        "invalid_dates",
        "insufficient_valid_dates",
    ):
        failed_requirements.append(
            f"Date history check failed with status '{validation.date_history_status}' "
            f"(history_months={validation.history_months})."
        )

    # IF all required conditions are satisfied (exact duplicate rows are safely cleaned in Step 7):
    if not failed_requirements:
        logger.info("Readiness engine: all conditions satisfied for '%s'.", validation.file_name)
        return ReadinessDecision(
            proceed_to_final_cleaning=True,
            analysis_readiness="ready",
            allowed_analyses=list(ANALYSIS_DEPENDENCIES.keys()),
            blocked_analyses=[],
            failed_requirements=[],
            correction_instructions=[],
        )

    # ELSE: determine which analyses are blocked vs which may still be possible.
    hard_global_blockers = (
        validation.is_empty_file
        or validation.row_limit_status in ("empty", "exceeded")
        or bool(validation.duplicate_columns)
        or bool(validation.column_conflicts)
        or "_row_structure" in validation.columns_with_issues
        or validation.date_history_status
        in (
            "exceeds_maximum",
            "invalid_dates",
            "insufficient_valid_dates",
        )
    )

    allowed_analyses: list[str] = []
    blocked_analyses: list[str] = []

    if hard_global_blockers:
        blocked_analyses = list(ANALYSIS_DEPENDENCIES.keys())
    else:
        for analysis_name, deps in ANALYSIS_DEPENDENCIES.items():
            if any(dep in validation.columns_with_issues for dep in deps):
                blocked_analyses.append(analysis_name)
            else:
                allowed_analyses.append(analysis_name)

    if allowed_analyses:
        analysis_readiness = "partial"
    else:
        analysis_readiness = "blocked"

    correction_instructions = _build_correction_instructions(
        validation, failed_requirements
    )

    logger.warning(
        "Readiness engine for '%s': status=%s, blocked=%s, allowed=%s.",
        validation.file_name,
        analysis_readiness,
        blocked_analyses,
        allowed_analyses,
    )

    return ReadinessDecision(
        proceed_to_final_cleaning=False,
        analysis_readiness=analysis_readiness,
        allowed_analyses=allowed_analyses,
        blocked_analyses=blocked_analyses,
        failed_requirements=failed_requirements,
        correction_instructions=correction_instructions,
    )
