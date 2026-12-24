"""Central Python Data Agent for BusinessPulse Analytics (Agent 1).

Coordinates the complete 8-step CSV cleaning, validation, readiness evaluation,
final quality verification, and report generation workflow.
"""

from __future__ import annotations

import logging
import sys
from dataclasses import replace
from pathlib import Path
from typing import Any

from config import DEFAULT_REPORTS_DIR
from data_agent.cleaning.data_cleaner import (
    FinalCleanResult,
    InitialCleanResult,
    final_clean,
    initial_clean,
)
from data_agent.reports.report_generator import (
    build_validation_report,
    write_report_artifacts,
)
from data_agent.validation.data_validator import ValidationResult, validate_dataset
from data_agent.validation.readiness_engine import ReadinessDecision, evaluate_readiness

logger = logging.getLogger(__name__)


def configure_logging(level: int | None = None) -> None:
    """Configure structured logging for the BusinessPulse Data Agent."""
    root = logging.getLogger()
    if not root.handlers:
        effective_level = level if level is not None else logging.INFO
        logging.basicConfig(
            level=effective_level,
            format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        )
    elif level is not None:
        root.setLevel(level)


def _step8_confirm_clean(final_validation: ValidationResult) -> bool:
    """Confirm all required conditions are satisfied on the final cleaned dataset."""
    blocking_missing = [
        c for c in final_validation.missing_columns
        if not (c == "order_status" and final_validation.assumed_order_status)
    ]
    return (
        final_validation.row_limit_status == "within_limit"
        and not blocking_missing
        and not final_validation.duplicate_columns
        and not final_validation.empty_values
        and not final_validation.invalid_values
        and final_validation.duplicate_rows_detected == 0
        and final_validation.date_history_status in ("valid", "below_minimum")
    )


MAX_EXCLUDED_ROW_SHARE = 0.20


def _faulty_row_numbers(validation: ValidationResult) -> set[int]:
    """CSV row numbers that contain an empty or invalid required value."""
    rows = {int(item["row"]) for item in validation.invalid_values}
    for item in validation.empty_values:
        rows.update(int(r) for r in item["rows"])
    return rows


def _exclude_rows(clean: InitialCleanResult, rows: set[int]) -> InitialCleanResult:
    """Return a copy of the clean result without the given CSV rows."""
    df = clean.working_df
    kept = df.loc[[i for i in df.index if int(i) + 2 not in rows]].reset_index(drop=True)
    duplicates = kept.duplicated(keep="first")
    note = (
        f"{len(rows)} of {len(df)} row(s) had missing or invalid values and were left out at your "
        "request. All figures below exclude them."
    )
    return replace(
        clean,
        working_df=kept,
        structural_row_errors=[],
        date_issues={"invalid": [], "ambiguous": [], "missing": []},
        empty_values=[],
        duplicate_rows_detected=int(duplicates.sum()),
        duplicate_row_numbers=[],
        notes=[*clean.notes, note],
        cleaning_log=[*clean.cleaning_log, note, f"Excluded CSV rows: {sorted(rows)}"],
    )


def run_data_agent(
    csv_path: str | Path,
    reports_dir: str | Path = DEFAULT_REPORTS_DIR,
    *,
    write_outputs: bool = True,
    exclude_faulty_rows: bool = False,
) -> dict[str, Any]:
    """Execute the complete 8-step BusinessPulse Analytics Data Agent workflow.

    Args:
        csv_path: Path to the uploaded CSV file (never overwritten).
        reports_dir: Directory where JSON reports, client reports, and cleaned
            CSV outputs are written.
        write_outputs: Whether to persist report and cleaned CSV files to disk.
        exclude_faulty_rows: Leave out rows with missing or invalid values instead of
            blocking, when they are at most MAX_EXCLUDED_ROW_SHARE of the file.

    Returns:
        Structured validation & readiness report dictionary.
    """
    configure_logging()
    source_path = Path(csv_path)
    out_dir = Path(reports_dir)
    if write_outputs:
        out_dir.mkdir(parents=True, exist_ok=True)

    logger.info("=== Starting BusinessPulse Data Agent for '%s' ===", source_path.name)

    # Step 1: Initial cleaning on working copy (original file preserved).
    clean_result: InitialCleanResult = initial_clean(source_path)

    # Steps 2-5: File limits, required columns, data validation, date history.
    validation: ValidationResult = validate_dataset(clean_result)

    faulty_rows = _faulty_row_numbers(validation)
    can_exclude = (
        0 < len(faulty_rows) <= clean_result.original_rows * MAX_EXCLUDED_ROW_SHARE
        and len(faulty_rows) < clean_result.original_rows
    )
    excluded_rows = 0
    if exclude_faulty_rows and can_exclude:
        excluded_rows = len(faulty_rows)
        clean_result = _exclude_rows(clean_result, faulty_rows)
        validation = validate_dataset(clean_result)

    # Step 6: IF/ELSE decision engine.
    decision: ReadinessDecision = evaluate_readiness(validation)

    cleaned_rows = 0
    duplicate_rows_removed = 0
    cleaning_log = list(clean_result.cleaning_log)
    final_quality_check_passed = False
    cleaned_csv_path: str | None = None

    stem = source_path.stem

    if decision.proceed_to_final_cleaning:
        # Step 7: Final cleaning on working copy.
        final_result: FinalCleanResult = final_clean(clean_result)
        cleaned_rows = final_result.cleaned_rows
        duplicate_rows_removed = final_result.duplicate_rows_removed
        cleaning_log = final_result.cleaning_log

        # Step 8: Final quality check on cleaned dataset.
        final_validation = validate_dataset(
            clean_result,
            df_override=final_result.cleaned_df,
            row_count_override=cleaned_rows,
        )
        final_quality_check_passed = _step8_confirm_clean(final_validation)

        if final_quality_check_passed:
            analysis_readiness = "ready"
            blocked_analyses: list[str] = []
            allowed_analyses = list(decision.allowed_analyses)
            correction_instructions: list[str] = []

            if write_outputs:
                cleaned_file = out_dir / f"{stem}_cleaned.csv"
                final_result.cleaned_df.to_csv(cleaned_file, index=False, encoding="utf-8")
                cleaned_csv_path = str(cleaned_file)
                cleaning_log.append(f"Saved cleaned CSV to '{cleaned_file}'.")
        else:
            logger.error(
                "Step 8 final quality check failed for '%s'. Marking blocked.",
                source_path.name,
            )
            analysis_readiness = "blocked"
            blocked_analyses = list(decision.allowed_analyses)
            allowed_analyses = []
            correction_instructions = [
                "Final quality verification failed after cleaning. Please review data and re-upload."
            ]
    else:
        analysis_readiness = decision.analysis_readiness
        blocked_analyses = decision.blocked_analyses
        allowed_analyses = decision.allowed_analyses
        correction_instructions = decision.correction_instructions
        if analysis_readiness == "partial" and "revenue_analysis" in allowed_analyses:
            # Revenue is still usable: clean it exactly like a ready file (duplicates included).
            final_result = final_clean(clean_result)
            cleaned_rows = final_result.cleaned_rows
            duplicate_rows_removed = final_result.duplicate_rows_removed
            cleaning_log = final_result.cleaning_log
            if write_outputs:
                cleaned_file = out_dir / f"{stem}_cleaned.csv"
                final_result.cleaned_df.to_csv(cleaned_file, index=False, encoding="utf-8")
                cleaned_csv_path = str(cleaned_file)

    report = build_validation_report(
        validation=validation,
        decision=decision,
        cleaned_rows=cleaned_rows,
        duplicate_rows_removed=duplicate_rows_removed,
        analysis_readiness=analysis_readiness,
        allowed_analyses=allowed_analyses,
        blocked_analyses=blocked_analyses,
        correction_instructions=correction_instructions,
        cleaning_log=cleaning_log,
        final_quality_check_passed=final_quality_check_passed,
    )

    report["faulty_row_count"] = 0 if excluded_rows else len(faulty_rows)
    report["can_exclude_faulty_rows"] = can_exclude and not excluded_rows
    report["excluded_row_count"] = excluded_rows

    report = write_report_artifacts(
        report,
        stem=stem,
        out_dir=out_dir,
        cleaned_csv_path=cleaned_csv_path,
        write_outputs=write_outputs,
    )

    logger.info(
        "=== Finished Data Agent for '%s': readiness=%s ===",
        source_path.name,
        analysis_readiness,
    )
    return report


def main(argv: list[str] | None = None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    if not args:
        print("Usage: python main.py <path_to_csv> [reports_dir]")
        return 1

    csv_file = Path(args[0])
    out_dir = Path(args[1]) if len(args) > 1 else DEFAULT_REPORTS_DIR
    report = run_data_agent(csv_file, reports_dir=out_dir)
    print(report["client_report_text"])
    return 0 if report["analysis_readiness"] == "ready" else 2


if __name__ == "__main__":
    sys.exit(main())
