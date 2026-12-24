"""Automated test suite for the BusinessPulse Analytics Python Data Agent."""

from __future__ import annotations

import hashlib
import json
import logging
import sys
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from config import DEFAULT_REPORTS_DIR, TEST_DATASETS_DIR
from data_agent.agent import run_data_agent

DATASETS_DIR = TEST_DATASETS_DIR
REPORTS_DIR = DEFAULT_REPORTS_DIR

REQUIRED_REPORT_KEYS = {
    "file_name",
    "original_rows",
    "cleaned_rows",
    "required_columns_found",
    "missing_columns",
    "duplicate_columns",
    "duplicate_rows_detected",
    "duplicate_rows_removed",
    "empty_values",
    "invalid_values",
    "earliest_date",
    "latest_date",
    "history_months",
    "row_limit_status",
    "date_history_status",
    "analysis_readiness",
    "blocked_analyses",
    "correction_instructions",
}


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run_all_tests() -> int:
    # Suppress noisy log lines in test runner output; agent.py logs normally in production.
    logging.basicConfig(level=logging.CRITICAL, format="%(levelname)s: %(message)s")

    scenarios: list[dict[str, Any]] = [
        {
            "id": 1,
            "name": "Perfect valid CSV",
            "file": "agent_perfect_valid.csv",
            "expected": "PASS (analysis_readiness='ready', extra_columns preserved, repeated order_id allowed)",
            "check": lambda r: (
                r["analysis_readiness"] == "ready"
                and r["final_quality_check_passed"] is True
                and r["original_rows"] == 10
                and r["cleaned_rows"] == 10
                and r["duplicate_rows_detected"] == 0
                and r["missing_columns"] == []
                and r["extra_columns"] == ["region", "payment_method"]
                and r["blocked_analyses"] == []
                and r["artifacts"]["cleaned_csv"] is not None
                and Path(r["artifacts"]["cleaned_csv"]).exists()
            ),
        },
        {
            "id": 2,
            "name": "Duplicate rows",
            "file": "agent_duplicate_rows.csv",
            "expected": "DETECT & CLEAN (2 duplicate rows detected & removed, 10 -> 8 rows, analysis_readiness='ready')",
            "check": lambda r: (
                r["analysis_readiness"] == "ready"
                and r["final_quality_check_passed"] is True
                and r["original_rows"] == 10
                and r["cleaned_rows"] == 8
                and r["duplicate_rows_detected"] == 2
                and r["duplicate_rows_removed"] == 2
                and r["artifacts"]["cleaned_csv"] is not None
            ),
        },
        {
            "id": 3,
            "name": "Duplicate columns",
            "file": "agent_duplicate_columns.csv",
            "expected": "FAIL (analysis_readiness='blocked', duplicate_columns=['unit_price'])",
            "check": lambda r: (
                r["analysis_readiness"] == "blocked"
                and r["duplicate_columns"] == ["unit_price"]
                and r["artifacts"]["cleaned_csv"] is None
            ),
        },
        {
            "id": 4,
            "name": "Missing required columns",
            "file": "agent_missing_columns.csv",
            "expected": "FAIL (analysis_readiness='blocked', missing_columns=['order_date', 'quantity', 'unit_price'])",
            "check": lambda r: (
                r["analysis_readiness"] == "blocked"
                and r["missing_columns"] == ["order_date", "quantity", "unit_price"]
                and "revenue_analysis" in r["blocked_analyses"]
                and "profit_analysis" in r["blocked_analyses"]
                and "monthly_performance_analysis" in r["blocked_analyses"]
                and r["artifacts"]["cleaned_csv"] is None
            ),
        },
        {
            "id": 5,
            "name": "Three months of history (warning, not block)",
            "file": "agent_three_months.csv",
            "expected": "PASS with warning (analysis_readiness='ready', date_history_status='below_minimum', history_months=3.0)",
            "check": lambda r: (
                r["analysis_readiness"] == "ready"
                and r["date_history_status"] == "below_minimum"
                and r["history_months"] == 3.0
                and len(r.get("warnings", [])) >= 1
                and r["artifacts"]["cleaned_csv"] is not None
            ),
        },
        {
            "id": 6,
            "name": "Four months of history (warning, not block)",
            "file": "agent_four_months.csv",
            "expected": "PASS with warning (analysis_readiness='ready', date_history_status='below_minimum', history_months=4.0)",
            "check": lambda r: (
                r["analysis_readiness"] == "ready"
                and r["date_history_status"] == "below_minimum"
                and r["history_months"] == 4.0
                and len(r.get("warnings", [])) >= 1
                and r["artifacts"]["cleaned_csv"] is not None
            ),
        },
        {
            "id": 7,
            "name": "Six months of history",
            "file": "agent_six_months.csv",
            "expected": "PASS (analysis_readiness='ready', date_history_status='valid', history_months=6.0)",
            "check": lambda r: (
                r["analysis_readiness"] == "ready"
                and r["date_history_status"] == "valid"
                and r["history_months"] == 6.0
                and r["artifacts"]["cleaned_csv"] is not None
            ),
        },
        {
            "id": 8,
            "name": "Twelve months of history",
            "file": "agent_twelve_months.csv",
            "expected": "PASS (analysis_readiness='ready', date_history_status='valid', history_months=12.0)",
            "check": lambda r: (
                r["analysis_readiness"] == "ready"
                and r["date_history_status"] == "valid"
                and r["history_months"] == 12.0
                and r["artifacts"]["cleaned_csv"] is not None
            ),
        },
        {
            "id": 9,
            "name": "Three years of history",
            "file": "agent_three_years.csv",
            "expected": "PASS (analysis_readiness='ready', date_history_status='valid', history_months=36.0)",
            "check": lambda r: (
                r["analysis_readiness"] == "ready"
                and r["date_history_status"] == "valid"
                and r["history_months"] == 36.0
                and r["artifacts"]["cleaned_csv"] is not None
            ),
        },
        {
            "id": 10,
            "name": "More than three years",
            "file": "agent_over_three_years.csv",
            "expected": "FAIL (analysis_readiness='blocked', date_history_status='exceeds_maximum', history_months>36.0)",
            "check": lambda r: (
                r["analysis_readiness"] == "blocked"
                and r["date_history_status"] == "exceeds_maximum"
                and r["history_months"] is not None
                and r["history_months"] > 36.0
                and r["artifacts"]["cleaned_csv"] is None
            ),
        },
        {
            "id": 11,
            "name": "More than 5,000 rows",
            "file": "agent_over_5000_rows.csv",
            "expected": "FAIL (analysis_readiness='blocked', row_limit_status='exceeded', original_rows=5005)",
            "check": lambda r: (
                r["analysis_readiness"] == "blocked"
                and r["row_limit_status"] == "exceeded"
                and r["original_rows"] == 5005
                and r["artifacts"]["cleaned_csv"] is None
            ),
        },
        {
            "id": 12,
            "name": "Invalid and missing dates",
            "file": "agent_invalid_missing_dates.csv",
            "expected": "FAIL (analysis_readiness='blocked', date_history_status='invalid_dates', missing/invalid/ambiguous caught)",
            "check": lambda r: (
                r["analysis_readiness"] == "blocked"
                and r["date_history_status"] == "invalid_dates"
                and any(e["column"] == "order_date" for e in r["empty_values"])
                and len([inv for inv in r["invalid_values"] if inv["column"] == "order_date"]) == 3
                and r["artifacts"]["cleaned_csv"] is None
            ),
        },
        {
            "id": 13,
            "name": "Missing unit_cost (partial readiness)",
            "file": "agent_missing_unit_cost.csv",
            "expected": "PARTIAL (analysis_readiness='partial', profit_analysis blocked, revenue_analysis allowed)",
            "check": lambda r: (
                r["analysis_readiness"] == "partial"
                and r["missing_columns"] == ["unit_cost"]
                and "profit_analysis" in r["blocked_analyses"]
                and "revenue_analysis" in r["allowed_analyses"]
                and r["artifacts"]["cleaned_csv"] is not None  # revenue stays usable, deduplicated
            ),
        },
    ]

    print("=" * 95)
    print("BusinessPulse Analytics - Central Python Data Agent Test Suite (13 Scenarios)")
    print("=" * 95)

    passed_count = 0
    for sc in scenarios:
        csv_path = DATASETS_DIR / sc["file"]
        before_hash = _sha256(csv_path)

        report = run_data_agent(csv_path, reports_dir=REPORTS_DIR, write_outputs=True)

        after_hash = _sha256(csv_path)
        original_untouched = before_hash == after_hash

        json_report_path = Path(report["artifacts"]["json_report"])
        client_report_path = Path(report["artifacts"]["client_report"])
        loaded_json = json.loads(json_report_path.read_text(encoding="utf-8"))

        keys_ok = REQUIRED_REPORT_KEYS.issubset(loaded_json.keys())
        files_ok = json_report_path.exists() and client_report_path.exists()
        scenario_ok = sc["check"](report)

        passed = original_untouched and keys_ok and files_ok and scenario_ok
        if passed:
            passed_count += 1

        actual_summary = (
            f"readiness={report['analysis_readiness']!r}, "
            f"rows={report['original_rows']}->{report['cleaned_rows']}, "
            f"dup_det={report['duplicate_rows_detected']}, dup_rem={report['duplicate_rows_removed']}, "
            f"missing={report['missing_columns']}, dup_cols={report['duplicate_columns']}, "
            f"history={report['history_months']}m ({report['date_history_status']}), "
            f"row_limit={report['row_limit_status']}, blocked={report['blocked_analyses']}"
        )

        print(f"Test {sc['id']:02d} [{sc['name']}] ({sc['file']})")
        print(f"  Expected : {sc['expected']}")
        print(f"  Actual   : {actual_summary}")
        print(f"  Status   : {'PASS' if passed else 'FAIL'}")
        print("-" * 95)

    # Additional Agent 1 checks: status normalization & missing order_status warning
    import tempfile

    import pandas as pd

    extra_tests = []
    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        status_csv = tmp_dir / "status_norm.csv"
        pd.DataFrame(
            [
                {"order_id": "O1", "order_date": "2026-01-05", "product_id": "P1", "product_name": "Tee", "category": "Apparel", "quantity": 1, "unit_price": 100, "unit_cost": 50, "discount": 0, "order_status": "completed"},
                {"order_id": "O2", "order_date": "2026-02-05", "product_id": "P1", "product_name": "Tee", "category": "Apparel", "quantity": 1, "unit_price": 100, "unit_cost": 50, "discount": 0, "order_status": "canceled"},
                {"order_id": "O3", "order_date": "2026-03-05", "product_id": "P1", "product_name": "Tee", "category": "Apparel", "quantity": 1, "unit_price": 100, "unit_cost": 50, "discount": 0, "order_status": "shipped"},
                {"order_id": "O4", "order_date": "2026-07-05", "product_id": "P1", "product_name": "Tee", "category": "Apparel", "quantity": 1, "unit_price": 100, "unit_cost": 50, "discount": 0, "order_status": "custom_hold"},
            ]
        ).to_csv(status_csv, index=False)
        rep_status = run_data_agent(status_csv, reports_dir=tmp_dir, write_outputs=True)
        cleaned_s = pd.read_csv(rep_status["artifacts"]["cleaned_csv"])
        ok_14 = (
            rep_status["analysis_readiness"] == "ready"
            and list(cleaned_s["order_status"]) == ["Delivered", "Cancelled", "Pending", "Unknown"]
            and "custom_hold" in rep_status.get("unknown_status_values", [])
            and any("shipped" in w.lower() for w in rep_status.get("warnings", []))
            and any("unknown" in w.lower() for w in rep_status.get("warnings", []))
        )
        extra_tests.append((14, "Order status canonical normalization + warnings", ok_14))

        no_status_csv = tmp_dir / "missing_status.csv"
        pd.DataFrame(
            [
                {"order_id": "O1", "order_date": "2026-01-05", "product_id": "P1", "product_name": "Tee", "category": "Apparel", "quantity": 2, "unit_price": 100, "unit_cost": 50, "discount": 0},
                {"order_id": "O2", "order_date": "2026-07-05", "product_id": "P1", "product_name": "Tee", "category": "Apparel", "quantity": 1, "unit_price": 100, "unit_cost": 50, "discount": 0},
            ]
        ).to_csv(no_status_csv, index=False)
        rep_nostatus = run_data_agent(no_status_csv, reports_dir=tmp_dir, write_outputs=True)
        cleaned_ns = pd.read_csv(rep_nostatus["artifacts"]["cleaned_csv"])
        ok_15 = (
            rep_nostatus["analysis_readiness"] == "ready"
            and rep_nostatus.get("assumed_order_status") is True
            and set(cleaned_ns["order_status"]) == {"Delivered"}
            and any("order_status" in w.lower() for w in rep_nostatus.get("warnings", []))
        )
        extra_tests.append((15, "Missing order_status defaulted to Delivered with warning", ok_15))

    for tid, tname, ok in extra_tests:
        if ok:
            passed_count += 1
        print(f"Test {tid:02d} [{tname}] -> {'PASS' if ok else 'FAIL'}")

    total = len(scenarios) + len(extra_tests)
    print(f"Overall Result: {passed_count}/{total} tests passed -> {'PASS' if passed_count == total else 'FAIL'}")
    print("=" * 95)
    return 0 if passed_count == total else 1


def test_all_agent_scenarios() -> None:
    assert run_all_tests() == 0


def main() -> int:
    return run_all_tests()


if __name__ == "__main__":
    sys.exit(main())
