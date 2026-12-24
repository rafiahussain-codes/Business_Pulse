"""Report generation utilities for BusinessPulse Analytics Data Agent."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from data_agent.validation.data_validator import ValidationResult
from data_agent.validation.readiness_engine import ReadinessDecision


def format_client_report(report: dict[str, Any]) -> str:
    """Build a human-readable client-facing validation and readiness report."""
    lines: list[str] = [
        "=" * 78,
        "BusinessPulse Analytics - Dataset Validation & Readiness Report",
        "=" * 78,
        f"File Name            : {report['file_name']}",
        f"Analysis Readiness   : {report['analysis_readiness'].upper()}",
        f"Original Rows        : {report['original_rows']}",
        f"Cleaned Rows         : {report['cleaned_rows']}",
        f"Row Limit Status     : {report['row_limit_status']}",
        f"Duplicates Detected  : {report['duplicate_rows_detected']}",
        f"Duplicates Removed   : {report['duplicate_rows_removed']}",
        f"Date History Status  : {report['date_history_status']}",
        (
            f"Date Range           : {report['earliest_date']} to {report['latest_date']} "
            f"({report['history_months']} months)"
            if report["earliest_date"] and report["latest_date"]
            else "Date Range           : N/A"
        ),
        "",
        "Column Check:",
        f"  Required Found ({len(report['required_columns_found'])}/10) : {', '.join(report['required_columns_found']) or 'None'}",
        f"  Missing Columns      : {', '.join(report['missing_columns']) or 'None'}",
        f"  Duplicate Columns    : {', '.join(report['duplicate_columns']) or 'None'}",
        f"  Extra Columns        : {', '.join(report['extra_columns']) or 'None'}",
        (
            f"  Discount Unit        : {report['discount_metadata'].get('unit')} "
            f"(from {report['discount_metadata'].get('source_column')!r})"
            if report.get("discount_metadata", {}).get("unit")
            else "  Discount Unit        : N/A"
        ),
        "",
        "Column Alias Mapping Report:",
    ]

    if report.get("mapping_report"):
        for m in report["mapping_report"]:
            std = m["standard_column"] or "-"
            lines.append(
                f"  - {m['original_column']!r} -> norm={m['normalized_column']!r} "
                f"-> std={std!r} [{m['mapping_status']}]"
            )
    else:
        lines.append("  None")

    lines.extend([
        "",
        "Analysis Availability:",
        f"  Allowed Analyses     : {', '.join(report['allowed_analyses']) or 'None'}",
        f"  Blocked Analyses     : {', '.join(report['blocked_analyses']) or 'None'}",
    ])

    if report["empty_values"]:
        lines.append("")
        lines.append("Missing / Empty Values:")
        for item in report["empty_values"]:
            rows_str = ", ".join(str(r) for r in item["rows"][:20])
            more = "..." if len(item["rows"]) > 20 else ""
            lines.append(
                f"  - {item['column']}: {item['empty_count']} empty value(s) at row(s) {rows_str}{more}"
            )

    if report["invalid_values"]:
        lines.append("")
        lines.append("Invalid Records:")
        for inv in report["invalid_values"][:30]:
            lines.append(
                f"  - Row {inv['row']} | {inv['column']} = {inv['value']!r} -> {inv['reason']}"
            )
        if len(report["invalid_values"]) > 30:
            lines.append(
                f"  ... ({len(report['invalid_values']) - 30} additional invalid record(s) omitted; see JSON report)"
            )

    if report.get("warnings"):
        lines.append("")
        lines.append("Warnings:")
        for w in report["warnings"]:
            lines.append(f"  ! {w}")

    if report["correction_instructions"]:
        lines.append("")
        lines.append("Client Correction Instructions:")
        for idx, step in enumerate(report["correction_instructions"], start=1):
            lines.append(f"  {idx}. {step}")
    else:
        lines.append("")
        lines.append("Result Summary:")
        lines.append(
            "  All schema, data quality, row limit, and date history checks passed. "
            "Your cleaned dataset is ready for business analysis."
        )

    if report.get("cleaning_log"):
        lines.append("")
        lines.append("Cleaning Log:")
        for entry in report["cleaning_log"]:
            lines.append(f"  * {entry}")

    lines.append("=" * 78)
    return "\n".join(lines)


def build_validation_report(
    *,
    validation: ValidationResult,
    decision: ReadinessDecision,
    cleaned_rows: int,
    duplicate_rows_removed: int,
    analysis_readiness: str,
    allowed_analyses: list[str],
    blocked_analyses: list[str],
    correction_instructions: list[str],
    cleaning_log: list[str],
    final_quality_check_passed: bool,
) -> dict[str, Any]:
    """Assemble the structured JSON-serializable report dictionary."""
    return {
        "file_name": validation.file_name,
        "original_rows": validation.original_rows,
        "cleaned_rows": cleaned_rows,
        "required_columns_found": validation.required_columns_found,
        "missing_columns": validation.missing_columns,
        "duplicate_columns": validation.duplicate_columns,
        "duplicate_rows_detected": validation.duplicate_rows_detected,
        "duplicate_rows_removed": duplicate_rows_removed,
        "empty_values": validation.empty_values,
        "invalid_values": validation.invalid_values,
        "earliest_date": validation.earliest_date,
        "latest_date": validation.latest_date,
        "history_months": validation.history_months,
        "row_limit_status": validation.row_limit_status,
        "date_history_status": validation.date_history_status,
        "analysis_readiness": analysis_readiness,
        "blocked_analyses": blocked_analyses,
        "correction_instructions": correction_instructions,
        "extra_columns": validation.extra_columns,
        "warnings": validation.warnings,
        "assumed_order_status": validation.assumed_order_status,
        "unknown_status_values": validation.unknown_status_values or [],
        "mapping_report": validation.mapping_report,
        "column_conflicts": validation.column_conflicts,
        "ambiguous_columns": validation.ambiguous_columns,
        "discount_metadata": validation.discount_metadata,
        "allowed_analyses": allowed_analyses,
        "failed_requirements": decision.failed_requirements,
        "cleaning_log": cleaning_log,
        "final_quality_check_passed": final_quality_check_passed,
    }


def write_report_artifacts(
    report: dict[str, Any],
    *,
    stem: str,
    out_dir: Path,
    cleaned_csv_path: str | None,
    write_outputs: bool,
) -> dict[str, Any]:
    """Format client report text and optionally write JSON/client report files."""
    client_report_text = format_client_report(report)

    if write_outputs:
        out_dir.mkdir(parents=True, exist_ok=True)
        json_file = out_dir / f"{stem}_validation_report.json"
        client_file = out_dir / f"{stem}_client_report.txt"
        report["artifacts"] = {
            "json_report": str(json_file),
            "client_report": str(client_file),
            "cleaned_csv": cleaned_csv_path,
        }
        json_file.write_text(json.dumps(report, indent=2), encoding="utf-8")
        client_file.write_text(client_report_text, encoding="utf-8")
    else:
        report["artifacts"] = {
            "json_report": None,
            "client_report": None,
            "cleaned_csv": None,
        }

    report["client_report_text"] = client_report_text
    return report
