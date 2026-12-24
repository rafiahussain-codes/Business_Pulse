"""Automated tests for BusinessPulse Analytics Agent 2 - Module 06: Decision Tracker."""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path
from typing import Any

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from business_agent.decision_tracker import (
    approve_and_save_decision,
    evaluate_all_decisions,
    evaluate_decision,
    get_decision,
)
from business_agent.kpi_calculator import calculate_kpis


def _meta(name: str) -> dict[str, Any]:
    return {
        "file_name": name,
        "analysis_readiness": "ready",
        "final_quality_check_passed": True,
        "discount_metadata": {"source_column": "discount", "unit": "percentage"},
    }


def _baseline_df() -> pd.DataFrame:
    # P1: net_revenue = 900, gross_profit = 400, margin = 44.44%
    return pd.DataFrame(
        [
            {"order_id": "O1", "order_date": "2026-01-15", "product_id": "P1", "product_name": "Alpha", "category": "Tech", "quantity": 10, "unit_price": 100.0, "unit_cost": 50.0, "discount": 10.0, "order_status": "completed"},
        ]
    )


def test_1_approve_save_and_succeeded_outcome() -> tuple[str, bool]:
    with tempfile.TemporaryDirectory() as tmp:
        store = Path(tmp) / "decisions.json"
        base_kpi = calculate_kpis(_baseline_df(), _meta("base.csv"))

        saved = approve_and_save_decision(
            decision_title="Cut P1 discount to 5%",
            reason="Improve P1 gross profit by at least 10%.",
            decision_date="2026-01-20",
            target_kpi="gross_profit",
            baseline_kpi_result=base_kpi,
            target_change_pct=10.0,  # 400 -> 440
            scope="product",
            entity_id="P1",
            min_evaluation_days=30,
            store_path=store,
        )
        # Future dataset 40 days later: P1 profit = 450 (>= 440 -> succeeded!)
        future_df = pd.DataFrame(
            [
                {"order_id": "O2", "order_date": "2026-03-01", "product_id": "P1", "product_name": "Alpha", "category": "Tech", "quantity": 10, "unit_price": 100.0, "unit_cost": 50.0, "discount": 5.0, "order_status": "completed"},
            ]
        )
        future_kpi = calculate_kpis(future_df, _meta("future.csv"))
        ev = evaluate_decision(saved["decision"], future_kpi)
        json.dumps(ev)

        fetched = get_decision("DEC-001", store_path=store)
        ok = (
            saved["status"] == "success"
            and fetched is not None
            and fetched["baseline_value"] == 400.0
            and fetched["target_value"] == 440.0
            and ev["outcome"] == "succeeded"
            and ev["actual_value"] == 450.0
            and ev["change_from_baseline"] == 50.0
        )
        return ("1. Approve/save decision and evaluate 'succeeded' outcome", ok)


def test_2_failed_outcome() -> tuple[str, bool]:
    with tempfile.TemporaryDirectory() as tmp:
        store = Path(tmp) / "decisions.json"
        base_kpi = calculate_kpis(_baseline_df(), _meta("base.csv"))
        saved = approve_and_save_decision(
            decision_title="Grow net revenue to 1000",
            reason="Target +100 revenue lift.",
            decision_date="2026-01-20",
            target_kpi="net_revenue",
            baseline_kpi_result=base_kpi,
            target_value=1000.0,
            min_evaluation_days=30,
            store_path=store,
        )
        # Future 45 days later: revenue dropped to 700 (< 1000 -> failed)
        future_df = pd.DataFrame(
            [
                {"order_id": "O2", "order_date": "2026-03-06", "product_id": "P1", "product_name": "Alpha", "category": "Tech", "quantity": 7, "unit_price": 100.0, "unit_cost": 50.0, "discount": 0.0, "order_status": "completed"},
            ]
        )
        future_kpi = calculate_kpis(future_df, _meta("future.csv"))
        ev = evaluate_decision(saved["decision"], future_kpi)
        ok = ev["status"] == "success" and ev["outcome"] == "failed" and ev["actual_value"] == 700.0
        return ("2. Evaluate 'failed' outcome when target missed after window", ok)


def test_3_needs_more_time_outcome() -> tuple[str, bool]:
    with tempfile.TemporaryDirectory() as tmp:
        store = Path(tmp) / "decisions.json"
        base_kpi = calculate_kpis(_baseline_df(), _meta("base.csv"))
        saved = approve_and_save_decision(
            decision_title="Lift profit margin to 50%",
            reason="Test pricing adjustment.",
            decision_date="2026-01-20",
            target_kpi="profit_margin_pct",
            baseline_kpi_result=base_kpi,
            target_value=50.0,
            min_evaluation_days=30,
            store_path=store,
        )
        # Only 10 days after decision_date -> needs_more_time
        early_df = pd.DataFrame(
            [
                {"order_id": "O2", "order_date": "2026-01-30", "product_id": "P1", "product_name": "Alpha", "category": "Tech", "quantity": 10, "unit_price": 110.0, "unit_cost": 50.0, "discount": 0.0, "order_status": "completed"},
            ]
        )
        early_kpi = calculate_kpis(early_df, _meta("early.csv"))
        ev = evaluate_decision(saved["decision"], early_kpi)
        ok = ev["status"] == "success" and ev["outcome"] == "needs_more_time" and ev["days_elapsed"] == 10
        return ("3. Evaluate 'needs_more_time' when evaluation window not elapsed", ok)


def test_4_validation_and_evaluate_all() -> tuple[str, bool]:
    with tempfile.TemporaryDirectory() as tmp:
        store = Path(tmp) / "decisions.json"
        base_kpi = calculate_kpis(_baseline_df(), _meta("base.csv"))

        # Invalid decision date & unsupported KPI rejected
        bad = approve_and_save_decision(
            decision_title="",
            reason="",
            decision_date="bad-date",
            target_kpi="fake_metric",
            baseline_kpi_result=base_kpi,
            store_path=store,
        )
        # Empty ledger evaluate_all returns 0 cleanly
        empty_eval = evaluate_all_decisions(base_kpi, store_path=store)

        ok = (
            bad["status"] == "error"
            and len(bad["errors"]) >= 4
            and empty_eval["status"] == "success"
            and empty_eval["total_decisions"] == 0
        )
        return ("4. Input validation and empty ledger handling", ok)


def main() -> int:
    tests = [
        test_1_approve_save_and_succeeded_outcome,
        test_2_failed_outcome,
        test_3_needs_more_time_outcome,
        test_4_validation_and_evaluate_all,
    ]
    print("=" * 84)
    print("BusinessPulse Analytics - Agent 2 Module 06: Decision Tracker Test Suite")
    print("=" * 84)
    passed = 0
    for fn in tests:
        name, ok = fn()
        if ok:
            passed += 1
        print(f"{name:<68} : {'PASS' if ok else 'FAIL'}")
    print("-" * 84)
    print(f"Summary: {passed}/{len(tests)} decision tracker tests passed -> {'PASS' if passed == len(tests) else 'FAIL'}")
    print("=" * 84)
    return 0 if passed == len(tests) else 1


if __name__ == "__main__":
    sys.exit(main())
