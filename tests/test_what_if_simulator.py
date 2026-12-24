"""Automated tests for BusinessPulse Analytics Agent 2 - Module 4: What-If Simulator."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from business_agent.kpi_calculator import load_validated_inputs
from business_agent.what_if_simulator import run_multiple_scenarios, simulate_scenario
from config import DEFAULT_REPORTS_DIR

REQUIRED_REPORT_KEYS = {
    "status",
    "errors",
    "result_type",
    "scenario_name",
    "scope",
    "assumptions",
    "original_results",
    "simulated_results",
    "financial_differences",
    "business_wide_impact",
    "warnings_and_limitations",
}


def _sample_df() -> pd.DataFrame:
    # P1: qty=10, price=100, cost=50, disc=10% -> gross=1000, disc=100, rev=900, cost=500, profit=400
    # P2: qty=5,  price=200, cost=120, disc=20% -> gross=1000, disc=200, rev=800, cost=600, profit=200
    # Excluded row (cancelled): should never affect original or simulated results!
    # Total included: gross=2000, disc=300, rev=1700, cost=1100, profit=600, margin=35.29%
    return pd.DataFrame(
        [
            {"order_id": "O1", "order_date": "2026-01-10", "product_id": "P1", "product_name": "Alpha", "category": "CatA", "quantity": 10, "unit_price": 100.0, "unit_cost": 50.0, "discount": 10.0, "order_status": "completed"},
            {"order_id": "O2", "order_date": "2026-01-15", "product_id": "P2", "product_name": "Beta", "category": "CatB", "quantity": 5, "unit_price": 200.0, "unit_cost": 120.0, "discount": 20.0, "order_status": "delivered"},
            {"order_id": "O3", "order_date": "2026-01-20", "product_id": "P1", "product_name": "Alpha", "category": "CatA", "quantity": 99, "unit_price": 100.0, "unit_cost": 50.0, "discount": 0.0, "order_status": "cancelled"},
        ]
    )


def _meta(unit: str = "percentage") -> dict[str, Any]:
    return {
        "file_name": "sim_test.csv",
        "analysis_readiness": "ready",
        "final_quality_check_passed": True,
        "discount_metadata": {"source_column": "discount", "unit": unit},
    }


def test_1_price_increase_5_pct() -> tuple[str, bool]:
    # Price +5%: P1 rev=945, P2 rev=840 -> total rev=1785 (+85), cost=1100, profit=685 (+85, +14.17%)
    res = simulate_scenario(
        _sample_df(),
        _meta(),
        scenario_name="Price +5%",
        price_change_pct=5.0,
    )
    ok = (
        res["status"] == "success"
        and res["original_results"]["revenue"] == 1700.0
        and res["simulated_results"]["revenue"] == 1785.0
        and res["original_results"]["gross_profit"] == 600.0
        and res["simulated_results"]["gross_profit"] == 685.0
        and res["financial_differences"]["revenue_difference"] == 85.0
        and res["financial_differences"]["gross_profit_difference"] == 85.0
        and res["financial_differences"]["gross_profit_pct_change"] == 14.17
        and any("quantity is held constant" in a.lower() for a in res["assumptions"]["explicit_assumptions"])
    )
    return ("1. Price increases by 5%", ok)


def test_2_price_decrease_10_pct() -> tuple[str, bool]:
    # Price -10%: rev=1530 (-170), cost=1100, profit=430 (-170, -28.33%)
    res = simulate_scenario(
        _sample_df(),
        _meta(),
        scenario_name="Price -10%",
        price_change_pct=-10.0,
    )
    ok = (
        res["status"] == "success"
        and res["simulated_results"]["revenue"] == 1530.0
        and res["simulated_results"]["gross_profit"] == 430.0
        and res["financial_differences"]["revenue_difference"] == -170.0
        and res["financial_differences"]["gross_profit_difference"] == -170.0
        and res["financial_differences"]["gross_profit_pct_change"] == -28.33
    )
    return ("2. Price decreases by 10%", ok)


def test_3_discount_decreases() -> tuple[str, bool]:
    # Discount -50% (relative): P1 disc 10%->5% (rev 950), P2 disc 20%->10% (rev 900) -> total rev=1850 (+150), profit=750 (+150, +25%)
    res = simulate_scenario(
        _sample_df(),
        _meta(),
        scenario_name="Cut discounts by 50%",
        discount_change_pct=-50.0,
    )
    ok = (
        res["status"] == "success"
        and res["simulated_results"]["total_discounts"] == 150.0
        and res["simulated_results"]["revenue"] == 1850.0
        and res["simulated_results"]["gross_profit"] == 750.0
        and res["financial_differences"]["gross_profit_pct_change"] == 25.0
    )
    return ("3. Discount decreases by 50%", ok)


def test_4_discount_increases() -> tuple[str, bool]:
    # Discount +50% (relative): P1 disc 10%->15% (rev 850), P2 disc 20%->30% (rev 700) -> total rev=1550 (-150), profit=450 (-150, -25%)
    res = simulate_scenario(
        _sample_df(),
        _meta(),
        scenario_name="Increase discounts by 50%",
        discount_change_pct=50.0,
    )
    ok = (
        res["status"] == "success"
        and res["simulated_results"]["total_discounts"] == 450.0
        and res["simulated_results"]["revenue"] == 1550.0
        and res["simulated_results"]["gross_profit"] == 450.0
        and res["financial_differences"]["gross_profit_pct_change"] == -25.0
    )
    return ("4. Discount increases by 50%", ok)


def test_5_quantity_increases_15_pct() -> tuple[str, bool]:
    # Quantity +15%: rev=1700*1.15=1955 (+255), cost=1100*1.15=1265 (+165), profit=690 (+90, +15%)
    res = simulate_scenario(
        _sample_df(),
        _meta(),
        scenario_name="Quantity +15%",
        quantity_change_pct=15.0,
    )
    ok = (
        res["status"] == "success"
        and res["simulated_results"]["revenue"] == 1955.0
        and res["simulated_results"]["total_cost"] == 1265.0
        and res["simulated_results"]["gross_profit"] == 690.0
        and res["financial_differences"]["gross_profit_difference"] == 90.0
        and res["financial_differences"]["gross_profit_pct_change"] == 15.0
    )
    return ("5. Quantity increases by 15%", ok)


def test_6_unit_cost_increases() -> tuple[str, bool]:
    # Unit cost +10%: rev=1700 (unchanged), cost=1100*1.10=1210 (+110), profit=490 (-110, -18.33%)
    res = simulate_scenario(
        _sample_df(),
        _meta(),
        scenario_name="Unit cost +10%",
        unit_cost_change_pct=10.0,
    )
    ok = (
        res["status"] == "success"
        and res["simulated_results"]["revenue"] == 1700.0
        and res["simulated_results"]["total_cost"] == 1210.0
        and res["simulated_results"]["gross_profit"] == 490.0
        and res["financial_differences"]["gross_profit_difference"] == -110.0
        and res["financial_differences"]["gross_profit_pct_change"] == -18.33
    )
    return ("6. Unit cost increases by 10%", ok)


def test_7_single_product_simulation() -> tuple[str, bool]:
    # P1 only: price +10% -> P1 rev 900->990 (+90), P1 profit 400->490 (+90, +22.5%)
    # Business-wide: rev 1700->1790 (+90), profit 600->690 (+90, +15%)
    res = simulate_scenario(
        _sample_df(),
        _meta(),
        scenario_name="P1 Price +10%",
        price_change_pct=10.0,
        product_id="P1",
    )
    missing_prod = simulate_scenario(
        _sample_df(),
        _meta(),
        scenario_name="Unknown product",
        price_change_pct=5.0,
        product_id="P999",
    )
    ok = (
        res["status"] == "success"
        and res["scope"]["target"] == "product"
        and res["scope"]["product_id"] == "P1"
        and res["original_results"]["revenue"] == 900.0
        and res["simulated_results"]["revenue"] == 990.0
        and res["financial_differences"]["gross_profit_difference"] == 90.0
        and res["business_wide_impact"]["simulated_results"]["revenue"] == 1790.0
        and res["business_wide_impact"]["simulated_results"]["gross_profit"] == 690.0
        and missing_prod["status"] == "error"
        and any("does not exist" in e for e in missing_prod["errors"])
    )
    return ("7. Simulation for one product (and missing product error)", ok)


def test_8_entire_business_multi_lever() -> tuple[str, bool]:
    # Fixed-amount discount dataset: qty=2, price=100, cost=50, fixed disc=20 -> gross=200, rev=180, cost=100, profit=80
    # Simulate price +10% (gross=220) and discount -50% (fixed disc=10) -> rev=210, cost=100, profit=110 (+30, +37.5%)
    df_fixed = pd.DataFrame(
        [
            {"order_id": "O1", "order_date": "2026-01-10", "product_id": "P1", "product_name": "Alpha", "category": "CatA", "quantity": 2, "unit_price": 100.0, "unit_cost": 50.0, "discount": 20.0, "order_status": "completed"},
        ]
    )
    res = simulate_scenario(
        df_fixed,
        _meta(unit="fixed_amount"),
        scenario_name="Entire business price +10%, discount -50%",
        price_change_pct=10.0,
        discount_change_pct=-50.0,
    )
    ok = (
        res["status"] == "success"
        and res["scope"]["target"] == "entire_business"
        and res["business_wide_impact"] is None
        and res["simulated_results"]["revenue"] == 210.0
        and res["simulated_results"]["gross_profit"] == 110.0
        and res["financial_differences"]["gross_profit_pct_change"] == 37.5
    )
    return ("8. Simulation for entire business (with fixed-amount discount)", ok)


def test_9_invalid_input_and_discount_validation() -> tuple[str, bool]:
    df = _sample_df()
    # a) Price change < -100% (would make price negative)
    r1 = simulate_scenario(df, _meta(), price_change_pct=-120.0)
    # b) Percentage discount pushed > 100% (P2 has 20%, +500% -> 120% > 100%)
    r2 = simulate_scenario(df, _meta(), discount_change_pct=500.0)
    # c) Non-numeric parameter
    r3 = simulate_scenario(df, _meta(), quantity_change_pct="abc")  # type: ignore[arg-type]
    # d) Negative simulated discount via percentage_points (P1 has 10%, -15 pts -> -5%)
    r4 = simulate_scenario(df, _meta(), discount_change_pct=-15.0, discount_mode="percentage_points")

    ok = (
        r1["status"] == "error"
        and r2["status"] == "error"
        and any("exceeded 100%" in e for e in r2["errors"])
        and r3["status"] == "error"
        and r4["status"] == "error"
        and any("negative" in e.lower() for e in r4["errors"])
    )
    return ("9. Invalid input and discount range validation", ok)


def test_10_zero_revenue_and_zero_profit_cases() -> tuple[str, bool]:
    # Case A: zero revenue (unit_price=0)
    df_zero_rev = pd.DataFrame(
        [
            {"order_id": "O1", "order_date": "2026-01-10", "product_id": "P0", "product_name": "Free", "category": "Promo", "quantity": 5, "unit_price": 0.0, "unit_cost": 10.0, "discount": 0.0, "order_status": "completed"},
        ]
    )
    r_zero_rev = simulate_scenario(df_zero_rev, _meta(), price_change_pct=10.0)

    # Case B: zero original profit (price=50, cost=50, disc=0 -> profit=0)
    df_zero_prof = pd.DataFrame(
        [
            {"order_id": "O1", "order_date": "2026-01-10", "product_id": "P1", "product_name": "BreakEven", "category": "A", "quantity": 10, "unit_price": 50.0, "unit_cost": 50.0, "discount": 0.0, "order_status": "completed"},
        ]
    )
    r_zero_prof = simulate_scenario(df_zero_prof, _meta(), price_change_pct=10.0)

    ok = (
        r_zero_rev["status"] == "success"
        and r_zero_rev["original_results"]["revenue"] == 0.0
        and r_zero_rev["original_results"]["profit_margin_pct"] is None
        and r_zero_rev["financial_differences"]["revenue_pct_change"] is None
        and r_zero_prof["status"] == "success"
        and r_zero_prof["original_results"]["gross_profit"] == 0.0
        and r_zero_prof["simulated_results"]["gross_profit"] == 50.0
        and r_zero_prof["financial_differences"]["gross_profit_difference"] == 50.0
        and r_zero_prof["financial_differences"]["gross_profit_pct_change"] is None
    )
    return ("10. Zero revenue and zero-profit cases handled safely", ok)


def test_11_original_dataset_unchanged() -> tuple[str, bool]:
    df = _sample_df()
    snapshot = df.copy(deep=True)
    _ = simulate_scenario(
        df,
        _meta(),
        price_change_pct=20.0,
        discount_change_pct=-50.0,
        quantity_change_pct=15.0,
        unit_cost_change_pct=5.0,
    )
    try:
        pd.testing.assert_frame_equal(df, snapshot)
        return ("11. Original DataFrame remains completely unchanged", True)
    except AssertionError:
        return ("11. Original DataFrame remains completely unchanged", False)


def test_12_comparison_report_structure_and_noor_integration() -> tuple[str, bool]:
    res = simulate_scenario(_sample_df(), _meta(), scenario_name="Structure Check", price_change_pct=5.0)
    json.dumps(res)
    keys_ok = REQUIRED_REPORT_KEYS.issubset(res.keys())
    disclaimer_ok = any(
        "not predictions" in w.lower() for w in res["warnings_and_limitations"]
    )

    # Also test real integration with noor_threads_sales.csv if available
    noor_ok = True
    report_path = DEFAULT_REPORTS_DIR / "noor_threads_sales_validation_report.json"
    if report_path.exists():
        df, meta = load_validated_inputs(report_path)
        batch = run_multiple_scenarios(
            df,
            meta,
            [
                {"scenario_name": "Noor Price +5%", "price_change_pct": 5.0},
                {"scenario_name": "Noor P06 Discount -50%", "discount_change_pct": -50.0, "product_id": "P06"},
            ],
        )
        for item in batch:
            json.dumps(item)
            if item["status"] != "success":
                noor_ok = False
        if batch[0]["financial_differences"]["gross_profit_difference"] <= 0:
            noor_ok = False
        if batch[1]["scope"]["product_id"] != "P06":
            noor_ok = False

    return (
        "12. Comparison report structure, disclaimers & noor_threads integration",
        keys_ok and disclaimer_ok and noor_ok,
    )


def main() -> int:
    tests = [
        test_1_price_increase_5_pct,
        test_2_price_decrease_10_pct,
        test_3_discount_decreases,
        test_4_discount_increases,
        test_5_quantity_increases_15_pct,
        test_6_unit_cost_increases,
        test_7_single_product_simulation,
        test_8_entire_business_multi_lever,
        test_9_invalid_input_and_discount_validation,
        test_10_zero_revenue_and_zero_profit_cases,
        test_11_original_dataset_unchanged,
        test_12_comparison_report_structure_and_noor_integration,
    ]

    print("=" * 88)
    print("BusinessPulse Analytics - Agent 2 Module 4: What-If Simulator Test Suite")
    print("=" * 88)
    passed = 0
    for fn in tests:
        name, ok = fn()
        if ok:
            passed += 1
        print(f"{name:<74} : {'PASS' if ok else 'FAIL'}")

    print("-" * 88)
    total = len(tests)
    print(f"Summary: {passed}/{total} what-if simulation tests passed -> {'PASS' if passed == total else 'FAIL'}")
    print("=" * 88)
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
