"""Automated tests for BusinessPulse Analytics Agent 2 - Module 3: Root-Cause Investigator."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from business_agent.kpi_calculator import calculate_kpis, load_validated_inputs
from business_agent.performance_detector import (
    DEFAULT_VISUALIZATIONS_DIR,
    detect_performance_issues,
)
from business_agent.root_cause_investigator import investigate_root_causes
from config import DEFAULT_REPORTS_DIR

REQUIRED_INVESTIGATION_KEYS = {
    "issue_id",
    "original_detected_problem",
    "affected_metric",
    "current_period",
    "previous_period",
    "actual_change",
    "main_contributing_products",
    "main_contributing_categories",
    "relevant_quantity_changes",
    "relevant_price_changes",
    "relevant_cost_changes",
    "relevant_discount_changes",
    "evidence",
    "possible_contributing_factors",
    "confidence_level",
    "missing_information_or_limitations",
}


def _meta(name: str, unit: str = "percentage") -> dict[str, Any]:
    return {
        "file_name": name,
        "analysis_readiness": "ready",
        "final_quality_check_passed": True,
        "discount_metadata": {"source_column": "discount", "unit": unit},
    }


def _schema_ok(report: dict[str, Any]) -> bool:
    json.dumps(report)  # Must be JSON-serializable
    for inv in report["investigations"]:
        if not REQUIRED_INVESTIGATION_KEYS.issubset(inv.keys()):
            return False
    return True


def _run_pipeline(
    df: pd.DataFrame,
    name: str,
    *,
    include_informational: bool = False,
) -> dict[str, Any]:
    kpi = calculate_kpis(df, _meta(name))
    det = detect_performance_issues(kpi, validated_df=df)
    return investigate_root_causes(df, kpi, det, include_informational=include_informational)


def test_1_revenue_decline_lower_quantity() -> tuple[str, bool]:
    df = pd.DataFrame(
        [
            {"order_id": "O1", "order_date": "2026-01-25", "product_id": "P1", "product_name": "Widget", "category": "Tech", "quantity": 20, "unit_price": 100.0, "unit_cost": 40.0, "discount": 0.0, "order_status": "completed"},
            {"order_id": "O2", "order_date": "2026-02-25", "product_id": "P1", "product_name": "Widget", "category": "Tech", "quantity": 12, "unit_price": 100.0, "unit_cost": 40.0, "discount": 0.0, "order_status": "completed"},
        ]
    )
    rep = _run_pipeline(df, "qty_drop.csv")
    rev_invs = [i for i in rep["investigations"] if i["original_detected_problem"] == "Overall Revenue Declining"]
    ok = (
        rep["status"] == "success"
        and _schema_ok(rep)
        and len(rev_invs) == 1
        and rev_invs[0]["relevant_quantity_changes"]["percentage_change"] == -40.0
        and rev_invs[0]["relevant_price_changes"]["percentage_change"] == 0.0
        and any("Lower sales quantity" in f for f in rev_invs[0]["possible_contributing_factors"])
    )
    return ("1. Revenue decline associated with lower sales quantity", ok)


def test_2_revenue_decline_lower_price() -> tuple[str, bool]:
    df = pd.DataFrame(
        [
            {"order_id": "O1", "order_date": "2026-01-25", "product_id": "P1", "product_name": "Widget", "category": "Tech", "quantity": 20, "unit_price": 100.0, "unit_cost": 40.0, "discount": 0.0, "order_status": "completed"},
            {"order_id": "O2", "order_date": "2026-02-25", "product_id": "P1", "product_name": "Widget", "category": "Tech", "quantity": 20, "unit_price": 75.0, "unit_cost": 40.0, "discount": 0.0, "order_status": "completed"},
        ]
    )
    rep = _run_pipeline(df, "price_drop.csv")
    rev_invs = [i for i in rep["investigations"] if i["original_detected_problem"] == "Overall Revenue Declining"]
    ok = (
        rep["status"] == "success"
        and _schema_ok(rep)
        and len(rev_invs) == 1
        and rev_invs[0]["relevant_price_changes"]["percentage_change"] == -25.0
        and rev_invs[0]["relevant_quantity_changes"]["percentage_change"] == 0.0
        and any("Lower average selling prices" in f for f in rev_invs[0]["possible_contributing_factors"])
    )
    return ("2. Revenue decline associated with lower selling prices", ok)


def test_3_profit_decline_higher_unit_cost() -> tuple[str, bool]:
    df = pd.DataFrame(
        [
            {"order_id": "O1", "order_date": "2026-01-25", "product_id": "P1", "product_name": "Widget", "category": "Tech", "quantity": 20, "unit_price": 100.0, "unit_cost": 40.0, "discount": 0.0, "order_status": "completed"},
            {"order_id": "O2", "order_date": "2026-02-25", "product_id": "P1", "product_name": "Widget", "category": "Tech", "quantity": 20, "unit_price": 100.0, "unit_cost": 70.0, "discount": 0.0, "order_status": "completed"},
        ]
    )
    rep = _run_pipeline(df, "cost_rise.csv")
    prof_invs = [i for i in rep["investigations"] if i["original_detected_problem"] == "Overall Profit Declining"]
    ok = (
        rep["status"] == "success"
        and _schema_ok(rep)
        and len(prof_invs) == 1
        and prof_invs[0]["relevant_cost_changes"]["percentage_change"] == 75.0
        and any("Higher unit costs" in f for f in prof_invs[0]["possible_contributing_factors"])
    )
    return ("3. Profit decline associated with higher unit costs", ok)


def test_4_profit_decline_increased_discounts() -> tuple[str, bool]:
    df = pd.DataFrame(
        [
            {"order_id": "O1", "order_date": "2026-01-25", "product_id": "P1", "product_name": "Widget", "category": "Tech", "quantity": 20, "unit_price": 100.0, "unit_cost": 40.0, "discount": 0.0, "order_status": "completed"},
            {"order_id": "O2", "order_date": "2026-02-25", "product_id": "P1", "product_name": "Widget", "category": "Tech", "quantity": 20, "unit_price": 100.0, "unit_cost": 40.0, "discount": 25.0, "order_status": "completed"},
        ]
    )
    rep = _run_pipeline(df, "disc_rise.csv")
    prof_invs = [i for i in rep["investigations"] if i["original_detected_problem"] == "Overall Profit Declining"]
    ok = (
        rep["status"] == "success"
        and _schema_ok(rep)
        and len(prof_invs) == 1
        and prof_invs[0]["relevant_discount_changes"]["rate_pct"]["delta"] == 25.0
        and any("Increased discounting" in f for f in prof_invs[0]["possible_contributing_factors"])
    )
    return ("4. Profit decline associated with increased discounts", ok)


def test_5_single_product_dominates_category_decline() -> tuple[str, bool]:
    # Category Tech drops from 2000 -> 1050 (-950); P1 drops -900 (94.74% share), P2 drops -50 (5.26% share)
    df = pd.DataFrame(
        [
            {"order_id": "O1", "order_date": "2026-01-25", "product_id": "P1", "product_name": "Hero", "category": "Tech", "quantity": 10, "unit_price": 100.0, "unit_cost": 40.0, "discount": 0.0, "order_status": "completed"},
            {"order_id": "O2", "order_date": "2026-01-25", "product_id": "P2", "product_name": "Side", "category": "Tech", "quantity": 10, "unit_price": 100.0, "unit_cost": 40.0, "discount": 0.0, "order_status": "completed"},
            {"order_id": "O3", "order_date": "2026-02-25", "product_id": "P1", "product_name": "Hero", "category": "Tech", "quantity": 1, "unit_price": 100.0, "unit_cost": 40.0, "discount": 0.0, "order_status": "completed"},
            {"order_id": "O4", "order_date": "2026-02-25", "product_id": "P2", "product_name": "Side", "category": "Tech", "quantity": 10, "unit_price": 95.0, "unit_cost": 40.0, "discount": 0.0, "order_status": "completed"},
        ]
    )
    rep = _run_pipeline(df, "single_prod_cat.csv")
    cat_invs = [i for i in rep["investigations"] if i["original_detected_problem"] == "Category Revenue Declining"]
    ok = (
        rep["status"] == "success"
        and _schema_ok(rep)
        and len(cat_invs) == 1
        and cat_invs[0]["main_contributing_products"][0]["product_id"] == "P1"
        and cat_invs[0]["main_contributing_products"][0]["contribution_share_pct"] >= 90.0
        and any("concentrated in a single product" in f for f in cat_invs[0]["possible_contributing_factors"])
    )
    return ("5. Single product contributing most to a category decline", ok)


def test_6_multiple_products_contributing_to_decline() -> tuple[str, bool]:
    # P1 drops -400 (50% share) and P2 drops -400 (50% share)
    df = pd.DataFrame(
        [
            {"order_id": "O1", "order_date": "2026-01-25", "product_id": "P1", "product_name": "Alpha", "category": "Tech", "quantity": 10, "unit_price": 100.0, "unit_cost": 40.0, "discount": 0.0, "order_status": "completed"},
            {"order_id": "O2", "order_date": "2026-01-25", "product_id": "P2", "product_name": "Beta", "category": "Tech", "quantity": 10, "unit_price": 100.0, "unit_cost": 40.0, "discount": 0.0, "order_status": "completed"},
            {"order_id": "O3", "order_date": "2026-02-25", "product_id": "P1", "product_name": "Alpha", "category": "Tech", "quantity": 6, "unit_price": 100.0, "unit_cost": 40.0, "discount": 0.0, "order_status": "completed"},
            {"order_id": "O4", "order_date": "2026-02-25", "product_id": "P2", "product_name": "Beta", "category": "Tech", "quantity": 6, "unit_price": 100.0, "unit_cost": 40.0, "discount": 0.0, "order_status": "completed"},
        ]
    )
    rep = _run_pipeline(df, "multi_prod.csv")
    rev_invs = [i for i in rep["investigations"] if i["original_detected_problem"] == "Overall Revenue Declining"]
    ok = (
        rep["status"] == "success"
        and _schema_ok(rep)
        and len(rev_invs) == 1
        and len(rev_invs[0]["main_contributing_products"]) == 2
        and any("spread across multiple products" in f for f in rev_invs[0]["possible_contributing_factors"])
    )
    return ("6. Multiple products contributing to a decline", ok)


def test_7_no_meaningful_change() -> tuple[str, bool]:
    # Stable performance -> Module 2 detects 0 Critical/Warning -> Module 3 investigates 0 (never invents problems)
    df = pd.DataFrame(
        [
            {"order_id": "O1", "order_date": "2026-01-25", "product_id": "P1", "product_name": "Alpha", "category": "A", "quantity": 10, "unit_price": 100.0, "unit_cost": 40.0, "discount": 5.0, "order_status": "completed"},
            {"order_id": "O2", "order_date": "2026-01-25", "product_id": "P2", "product_name": "Beta", "category": "B", "quantity": 10, "unit_price": 100.0, "unit_cost": 40.0, "discount": 5.0, "order_status": "completed"},
            {"order_id": "O3", "order_date": "2026-02-25", "product_id": "P1", "product_name": "Alpha", "category": "A", "quantity": 10, "unit_price": 100.0, "unit_cost": 40.0, "discount": 5.0, "order_status": "completed"},
            {"order_id": "O4", "order_date": "2026-02-25", "product_id": "P2", "product_name": "Beta", "category": "B", "quantity": 10, "unit_price": 100.0, "unit_cost": 40.0, "discount": 5.0, "order_status": "completed"},
        ]
    )
    rep = _run_pipeline(df, "stable.csv")
    ok = (
        rep["status"] == "success"
        and _schema_ok(rep)
        and rep["metadata"]["issues_investigated"] == 0
        and rep["investigations"] == []
    )
    return ("7. No meaningful change -> 0 investigations (never invents issues)", ok)


def test_8_insufficient_historical_data() -> tuple[str, bool]:
    # 1 month only, with a loss-making product (>= 5 orders so sample size passes)
    rows = [
        {"order_id": "O1", "order_date": "2026-01-25", "product_id": "P1", "product_name": "Good", "category": "A", "quantity": 10, "unit_price": 100.0, "unit_cost": 40.0, "discount": 0.0, "order_status": "completed"},
    ] + [
        {"order_id": f"O2-{k}", "order_date": "2026-01-26", "product_id": "P2", "product_name": "Loss", "category": "B", "quantity": 1, "unit_price": 30.0, "unit_cost": 50.0, "discount": 0.0, "order_status": "completed"}
        for k in range(5)
    ]
    df = pd.DataFrame(rows)
    rep = _run_pipeline(df, "one_month.csv")
    neg_invs = [i for i in rep["investigations"] if i["original_detected_problem"] == "Negative Product Profit"]
    ok = (
        rep["status"] == "success"
        and _schema_ok(rep)
        and len(neg_invs) == 1
        and neg_invs[0]["previous_period"] is None
        and any("1 month(s)" in lim for lim in neg_invs[0]["missing_information_or_limitations"])
        and any("Unit cost exceeds net selling price" in f for f in neg_invs[0]["possible_contributing_factors"])
    )
    return ("8. Insufficient historical data handled cleanly with limitations", ok)


def test_9_missing_or_invalid_values_rejected() -> tuple[str, bool]:
    df = pd.DataFrame(
        [
            {"order_id": "O1", "order_date": "2026-01-25", "product_id": "P1", "product_name": "Widget", "category": "Tech", "quantity": 10, "unit_price": 100.0, "unit_cost": 40.0, "discount": 0.0, "order_status": "completed"},
            {"order_id": "O2", "order_date": "2026-02-25", "product_id": "P1", "product_name": "Widget", "category": "Tech", "quantity": 5, "unit_price": 100.0, "unit_cost": 40.0, "discount": 0.0, "order_status": "completed"},
        ]
    )
    kpi = calculate_kpis(df, _meta("valid.csv"))
    det = detect_performance_issues(kpi, validated_df=df)

    # Corrupt validated_df with NaN before calling Module 3 -> must refuse, never invent 0
    bad_df = df.copy()
    bad_df.loc[0, "unit_price"] = np.nan
    rep = investigate_root_causes(bad_df, kpi, det)
    ok = (
        rep["status"] == "error"
        and any("unit_price" in e for e in rep["errors"])
        and rep["investigations"] == []
    )
    return ("9. Missing/invalid values rejected without inventing data", ok)


def test_10_cannot_establish_cause() -> tuple[str, bool]:
    # 1 month only with a very-low-sales product (5 orders = 1% share -> Informational) with healthy margin & 0% discount ->
    # internal sales data cannot establish WHY sales volume is low -> "Insufficient data to determine."
    rows = [
        {"order_id": "O1", "order_date": "2026-01-25", "product_id": "P1", "product_name": "BigA", "category": "A", "quantity": 50, "unit_price": 100.0, "unit_cost": 40.0, "discount": 0.0, "order_status": "completed"},
        {"order_id": "O2", "order_date": "2026-01-25", "product_id": "P2", "product_name": "BigB", "category": "B", "quantity": 50, "unit_price": 100.0, "unit_cost": 40.0, "discount": 0.0, "order_status": "completed"},
    ] + [
        {"order_id": f"O3-{k}", "order_date": "2026-01-25", "product_id": "P3", "product_name": "Tiny", "category": "C", "quantity": 1, "unit_price": 20.0, "unit_cost": 10.0, "discount": 0.0, "order_status": "completed"}
        for k in range(5)
    ]
    df = pd.DataFrame(rows)
    rep = _run_pipeline(df, "unknown_cause.csv", include_informational=True)
    low_invs = [i for i in rep["investigations"] if i["original_detected_problem"] == "Very Low Product Sales"]
    ok = (
        rep["status"] == "success"
        and _schema_ok(rep)
        and len(low_invs) == 1
        and low_invs[0]["confidence_level"] == "Insufficient"
        and "Insufficient data to determine." in low_invs[0]["possible_contributing_factors"]
    )
    return ("10. Unestablished cause explicitly returns 'Insufficient data to determine.'", ok)


def test_11_charts_and_noor_threads_integration() -> tuple[str, bool]:
    report_path = DEFAULT_REPORTS_DIR / "noor_threads_sales_validation_report.json"
    if not report_path.exists():
        return ("11. Charts & noor_threads_sales.csv integration (skipped)", True)

    df, meta = load_validated_inputs(report_path)
    kpi = calculate_kpis(df, meta)
    det = detect_performance_issues(kpi, validated_df=df)
    rep = investigate_root_causes(
        df,
        kpi,
        det,
        generate_charts=True,
        charts_dir=DEFAULT_VISUALIZATIONS_DIR,
    )
    expected_charts = {
        "product_contribution_revenue",
        "category_contribution_profit",
        "quantity_vs_revenue_changes",
        "discount_vs_profit",
        "product_profit_margin",
    }
    charts_ok = expected_charts.issubset(rep["charts"].keys()) and all(
        Path(p).exists() and Path(p).stat().st_size > 0 for p in rep["charts"].values()
    )
    ok = (
        rep["status"] == "success"
        and _schema_ok(rep)
        and rep["metadata"]["issues_investigated"] > 0
        and charts_ok
    )
    return ("11. Investigation charts & noor_threads_sales.csv integration", ok)


def main() -> int:
    tests = [
        test_1_revenue_decline_lower_quantity,
        test_2_revenue_decline_lower_price,
        test_3_profit_decline_higher_unit_cost,
        test_4_profit_decline_increased_discounts,
        test_5_single_product_dominates_category_decline,
        test_6_multiple_products_contributing_to_decline,
        test_7_no_meaningful_change,
        test_8_insufficient_historical_data,
        test_9_missing_or_invalid_values_rejected,
        test_10_cannot_establish_cause,
        test_11_charts_and_noor_threads_integration,
    ]

    print("=" * 90)
    print("BusinessPulse Analytics - Agent 2 Module 3: Root-Cause Investigator Test Suite")
    print("=" * 90)
    passed = 0
    for fn in tests:
        name, ok = fn()
        if ok:
            passed += 1
        print(f"{name:<76} : {'PASS' if ok else 'FAIL'}")

    print("-" * 90)
    total = len(tests)
    print(f"Summary: {passed}/{total} root-cause tests passed -> {'PASS' if passed == total else 'FAIL'}")
    print("=" * 90)
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
