"""Automated tests for the BusinessPulse Analytics CSV Schema Validator."""

from __future__ import annotations

import io
import json
import sys
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from config import TEST_DATASETS_DIR
from data_agent.validation.csv_validator import (
    REQUIRED_COLUMNS,
    get_schema,
    validate_csv,
    validate_csv_json,
)

DATASETS_DIR = TEST_DATASETS_DIR

EXPECTED_JSON_KEYS = {
    "file_name",
    "valid",
    "total_rows",
    "missing_columns",
    "invalid_columns",
    "empty_values",
    "duplicate_rows",
    "analysis_status",
    "message",
}


def _format_invalid_values(report: dict[str, Any]) -> str:
    items: list[str] = []
    for col_entry in report["invalid_columns"]:
        col = col_entry["column"]
        details = ", ".join(
            f"row {err['row']}: {err['value']!r} ({err['reason']})"
            for err in col_entry["errors"]
        )
        items.append(f"{col} [{col_entry['invalid_count']}]: {details}")
    for empty_entry in report["empty_values"]:
        col = empty_entry["column"]
        rows = ", ".join(str(r) for r in empty_entry["rows"])
        items.append(f"{col} [empty x{empty_entry['empty_count']} at row(s) {rows}]")
    return " | ".join(items) if items else "None"


def run_dataset_scenarios() -> list[bool]:
    """Run all four sample CSV datasets through validate_csv and print results."""
    scenarios = [
        {
            "file": "valid_sales.csv",
            "expected_result": "PASS (valid=True, analysis_status='ready')",
            "verify": lambda r: (
                r["valid"] is True
                and r["analysis_status"] == "ready"
                and r["total_rows"] == 8
                and r["missing_columns"] == []
                and r["invalid_columns"] == []
                and r["empty_values"] == []
                and r["duplicate_rows"] == 0
            ),
        },
        {
            "file": "missing_column.csv",
            "expected_result": "FAIL (valid=False, analysis_status='blocked', missing=['unit_cost'])",
            "verify": lambda r: (
                r["valid"] is False
                and r["analysis_status"] == "blocked"
                and r["missing_columns"] == ["unit_cost"]
                and "Profit analysis cannot proceed" in r["message"]
            ),
        },
        {
            "file": "missing_multiple_columns.csv",
            "expected_result": "FAIL (valid=False, analysis_status='blocked', missing=['order_date', 'discount'])",
            "verify": lambda r: (
                r["valid"] is False
                and r["analysis_status"] == "blocked"
                and r["missing_columns"] == ["order_date", "discount"]
                and "Monthly performance analysis cannot proceed" in r["message"]
            ),
        },
        {
            "file": "invalid_data.csv",
            "expected_result": (
                "FAIL (valid=False, analysis_status='blocked', detects invalid dates, "
                "negative quantities, empty product_name, invalid unit_price)"
            ),
            "verify": _verify_invalid_data_report,
        },
    ]

    print("=" * 80)
    print("BusinessPulse Analytics - CSV Dataset Validation Results")
    print("=" * 80)

    results: list[bool] = []
    for scenario in scenarios:
        dataset_path = DATASETS_DIR / scenario["file"]
        report = validate_csv(dataset_path)
        json_text = validate_csv_json(dataset_path)
        parsed_json = json.loads(json_text)

        schema_contract_ok = set(parsed_json.keys()) == EXPECTED_JSON_KEYS
        passed = schema_contract_ok and scenario["verify"](report)
        results.append(passed)

        actual_result = (
            f"{'PASS' if report['valid'] else 'FAIL'} "
            f"(valid={report['valid']}, analysis_status={report['analysis_status']!r})"
        )
        missing_cols = report["missing_columns"] if report["missing_columns"] else "None"
        invalid_vals = _format_invalid_values(report)
        test_status = "PASS" if passed else "FAIL"

        print(f"Dataset name    : {scenario['file']}")
        print(f"Expected result : {scenario['expected_result']}")
        print(f"Actual result   : {actual_result}")
        print(f"Missing columns : {missing_cols}")
        print(f"Invalid values  : {invalid_vals}")
        print(f"Message         : {report['message']}")
        print(f"Test status     : {test_status}")
        print("-" * 80)

    return results


def _verify_invalid_data_report(report: dict[str, Any]) -> bool:
    if report["valid"] is not False or report["analysis_status"] != "blocked":
        return False
    if report["missing_columns"] != []:
        return False

    invalid_map = {entry["column"]: entry for entry in report["invalid_columns"]}
    empty_map = {entry["column"]: entry for entry in report["empty_values"]}

    expected_invalid_counts = {
        "order_date": 2,
        "quantity": 2,
        "unit_price": 2,
    }
    if set(invalid_map.keys()) != set(expected_invalid_counts.keys()):
        return False

    for col, count in expected_invalid_counts.items():
        if invalid_map[col]["invalid_count"] != count:
            return False

    if "product_name" not in empty_map:
        return False
    if empty_map["product_name"]["empty_count"] != 2:
        return False
    if empty_map["product_name"]["rows"] != [4, 6]:
        return False

    return True


def run_edge_case_tests() -> list[tuple[str, bool]]:
    """Run targeted unit checks for business rules and edge cases."""
    checks: list[tuple[str, bool]] = []

    schema = get_schema()
    checks.append(
        (
            "schema_has_10_required_columns",
            len(REQUIRED_COLUMNS) == 10 and set(schema.keys()) == set(REQUIRED_COLUMNS),
        )
    )

    dup_csv = io.StringIO(
        "order_id,order_date,product_id,product_name,category,quantity,unit_price,unit_cost,discount,order_status\n"
        "ORD-1,2026-01-05,P-1,Mouse,Electronics,2,20.0,10.0,0,completed\n"
        "ORD-1,2026-01-05,P-1,Mouse,Electronics,2,20.0,10.0,0,completed\n"
    )
    dup_report = validate_csv(dup_csv, file_name="duplicates.csv")
    checks.append(
        (
            "duplicate_rows_blocked",
            dup_report["valid"] is False
            and dup_report["analysis_status"] == "blocked"
            and dup_report["duplicate_rows"] == 1,
        )
    )

    binary_csv = io.BytesIO(
        b"order_id,order_date,product_id,product_name,category,quantity,unit_price,unit_cost,discount,order_status\n"
        b"ORD-2,2026-01-06,P-2,Keyboard,Electronics,1,50.0,25.0,,delivered\n"
    )
    binary_report = validate_csv(binary_csv, file_name="missing_discount_cell.csv")
    checks.append(
        (
            "missing_cell_not_assumed_zero",
            binary_report["valid"] is False
            and binary_report["analysis_status"] == "blocked"
            and len(binary_report["empty_values"]) == 1
            and binary_report["empty_values"][0]["column"] == "discount",
        )
    )

    rules_csv = io.StringIO(
        "order_id,order_date,product_id,product_name,category,quantity,unit_price,unit_cost,discount,order_status\n"
        "ORD-3,2026-01-07,P-3,Cable,Electronics,1,15.0,5.0,120,unknown_state\n"
    )
    rules_report = validate_csv(rules_csv, file_name="bad_rules.csv")
    bad_cols = {entry["column"] for entry in rules_report["invalid_columns"]}
    checks.append(
        (
            "discount_and_status_rules_enforced",
            rules_report["valid"] is False
            and rules_report["analysis_status"] == "blocked"
            and bad_cols == {"discount", "order_status"},
        )
    )

    headers_only_csv = io.StringIO(
        "order_id,order_date,product_id,product_name,category,quantity,unit_price,unit_cost,discount,order_status\n"
    )
    headers_only_report = validate_csv(headers_only_csv, file_name="empty_rows.csv")
    checks.append(
        (
            "headers_only_csv_blocked",
            headers_only_report["valid"] is False
            and headers_only_report["analysis_status"] == "blocked"
            and headers_only_report["total_rows"] == 0,
        )
    )

    empty_file_csv = io.StringIO("")
    empty_file_report = validate_csv(empty_file_csv, file_name="zero_bytes.csv")
    checks.append(
        (
            "empty_file_blocked",
            empty_file_report["valid"] is False
            and empty_file_report["analysis_status"] == "blocked"
            and len(empty_file_report["missing_columns"]) == 10,
        )
    )

    print("Edge Case & Business Rule Unit Checks")
    print("-" * 80)
    for name, passed in checks:
        print(f"{name:<40} : {'PASS' if passed else 'FAIL'}")
    print("=" * 80)
    return checks


def test_all_validator_scenarios() -> None:
    assert main() == 0


def main() -> int:
    dataset_results = run_dataset_scenarios()
    edge_results = run_edge_case_tests()

    all_passed = all(dataset_results) and all(passed for _, passed in edge_results)
    total_tests = len(dataset_results) + len(edge_results)
    passed_count = sum(dataset_results) + sum(1 for _, ok in edge_results if ok)
    print(f"Summary: {passed_count}/{total_tests} checks passed -> {'PASS' if all_passed else 'FAIL'}")
    return 0 if all_passed else 1


if __name__ == "__main__":
    sys.exit(main())
