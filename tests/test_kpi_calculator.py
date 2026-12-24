"""Automated tests for BusinessPulse Analytics Agent 2 - Module 1: KPI Calculator."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from business_agent.kpi_calculator import calculate_kpis, load_validated_inputs
from config import DEFAULT_REPORTS_DIR


def _sample_percentage_df() -> pd.DataFrame:
    return pd.DataFrame(
        [
            # Included: completed & delivered (ORD-1 has 2 line items!)
            {
                "order_id": "ORD-1",
                "order_date": "2025-06-05",
                "product_id": "P-1",
                "product_name": "Mouse",
                "category": "Electronics",
                "quantity": 2,
                "unit_price": 50.0,
                "unit_cost": 20.0,
                "discount": 10.0,  # 10% of 100 = 10 -> net 90, cost 40, profit 50
                "order_status": "completed",
            },
            {
                "order_id": "ORD-1",
                "order_date": "2025-06-05",
                "product_id": "P-2",
                "product_name": "Cable",
                "category": "Electronics",
                "quantity": 3,
                "unit_price": 10.0,
                "unit_cost": 4.0,
                "discount": 0.0,  # gross 30, disc 0, net 30, cost 12, profit 18
                "order_status": "completed",
            },
            {
                "order_id": "ORD-2",
                "order_date": "2025-07-10",
                "product_id": "P-3",
                "product_name": "Shirt",
                "category": "Apparel",
                "quantity": 1,
                "unit_price": 80.0,
                "unit_cost": 30.0,
                "discount": 25.0,  # 25% of 80 = 20 -> net 60, cost 30, profit 30
                "order_status": "delivered",
            },
            # Excluded: pending, processing, cancelled
            {
                "order_id": "ORD-3",
                "order_date": "2025-07-12",
                "product_id": "P-1",
                "product_name": "Mouse",
                "category": "Electronics",
                "quantity": 5,
                "unit_price": 50.0,
                "unit_cost": 20.0,
                "discount": 0.0,
                "order_status": "pending",
            },
            {
                "order_id": "ORD-4",
                "order_date": "2025-07-14",
                "product_id": "P-2",
                "product_name": "Cable",
                "category": "Electronics",
                "quantity": 2,
                "unit_price": 10.0,
                "unit_cost": 4.0,
                "discount": 0.0,
                "order_status": "cancelled",
            },
            # Separately tracked: shipped, returned, refunded
            {
                "order_id": "ORD-5",
                "order_date": "2025-07-15",
                "product_id": "P-3",
                "product_name": "Shirt",
                "category": "Apparel",
                "quantity": 2,
                "unit_price": 80.0,
                "unit_cost": 30.0,
                "discount": 0.0,
                "order_status": "shipped",
            },
            {
                "order_id": "ORD-6",
                "order_date": "2025-07-18",
                "product_id": "P-3",
                "product_name": "Shirt",
                "category": "Apparel",
                "quantity": 1,
                "unit_price": 80.0,
                "unit_cost": 30.0,
                "discount": 10.0,
                "order_status": "returned",
            },
            {
                "order_id": "ORD-7",
                "order_date": "2025-07-20",
                "product_id": "P-1",
                "product_name": "Mouse",
                "category": "Electronics",
                "quantity": 1,
                "unit_price": 50.0,
                "unit_cost": 20.0,
                "discount": 0.0,
                "order_status": "refunded",
            },
        ]
    )


def test_percentage_discount_and_status_rules() -> tuple[str, bool]:
    df = _sample_percentage_df()
    meta = {
        "file_name": "pct_test.csv",
        "analysis_readiness": "ready",
        "final_quality_check_passed": True,
        "discount_metadata": {"source_column": "discount_pct", "unit": "percentage"},
    }
    res = calculate_kpis(df, meta, top_n=2)
    json.dumps(res)  # Must be JSON-serializable

    o = res["overall_kpis"]
    rs = res["metadata"]["row_summary"]
    sep = res["separate_status_summary"]
    monthly = res["monthly_kpis"]

    # Hand calculations for included rows (ORD-1 x2, ORD-2 x1):
    # gross_sales = 100 + 30 + 80 = 210
    # total_discounts = 10 + 0 + 20 = 30
    # net_revenue = 90 + 30 + 60 = 180
    # total_cost = 40 + 12 + 30 = 82
    # gross_profit = 180 - 82 = 98
    # profit_margin_pct = round(98/180 * 100, 2) = 54.44
    # total_orders = 2 (ORD-1, ORD-2)
    # total_units_sold = 2 + 3 + 1 = 6
    # AOV = 180 / 2 = 90.0
    # ASP = 180 / 6 = 30.0
    ok = (
        res["status"] == "success"
        and o["gross_sales"] == 210.0
        and o["total_discounts"] == 30.0
        and o["net_revenue"] == 180.0
        and o["total_cost"] == 82.0
        and o["gross_profit"] == 98.0
        and o["profit_margin_pct"] == 54.44
        and o["total_orders"] == 2
        and o["total_units_sold"] == 6
        and o["average_order_value"] == 90.0
        and o["average_selling_price_per_unit"] == 30.0
        and rs["total_rows"] == 8
        and rs["included_rows"] == 3
        and rs["excluded_rows"] == 2
        and rs["separately_tracked_rows"] == 3
        and sep["shipped"]["row_count"] == 1
        and sep["shipped"]["net_revenue"] == 160.0
        and sep["returned"]["row_count"] == 1
        and sep["returned"]["net_revenue"] == 72.0
        and sep["refunded"]["row_count"] == 1
        and sep["refunded"]["net_revenue"] == 50.0
        and len(monthly) == 2
        and monthly[0]["month"] == "2025-06"
        and monthly[0]["net_revenue"] == 120.0
        and monthly[0]["orders"] == 1
        and monthly[1]["month"] == "2025-07"
        and monthly[1]["net_revenue"] == 60.0
        and monthly[1]["discount_amount"] == 20.0
        and res["product_kpis"]["best_performing_products"][0]["product_id"] == "P-1"
        and res["product_kpis"]["lowest_performing_products"][0]["product_id"] == "P-2"
        and res["category_kpis"][0]["category"] == "Electronics"
        and res["category_kpis"][0]["net_revenue"] == 120.0
    )
    return ("percentage_discount_and_order_status_rules", ok)


def test_fixed_amount_discount_once_per_line() -> tuple[str, bool]:
    df = pd.DataFrame(
        [
            {
                "order_id": "ORD-F1",
                "order_date": "2025-08-01",
                "product_id": "P-1",
                "product_name": "Jacket",
                "category": "Winter",
                "quantity": 3,
                "unit_price": 100.0,
                "unit_cost": 40.0,
                "discount": 50.0,  # Fixed 50 once per line -> gross 300, disc 50, net 250, cost 120, profit 130
                "order_status": "completed",
            }
        ]
    )
    meta = {
        "file_name": "fixed_disc.csv",
        "analysis_readiness": "ready",
        "final_quality_check_passed": True,
        "discount_metadata": {"source_column": "Discount Amount", "unit": "fixed_amount"},
    }
    res = calculate_kpis(df, meta)
    o = res["overall_kpis"]
    ok = (
        res["status"] == "success"
        and o["gross_sales"] == 300.0
        and o["total_discounts"] == 50.0
        and o["net_revenue"] == 250.0
        and o["total_cost"] == 120.0
        and o["gross_profit"] == 130.0
        and o["profit_margin_pct"] == 52.0
    )
    return ("fixed_amount_discount_subtracted_once_per_line", ok)


def test_zero_division_and_all_excluded_safe() -> tuple[str, bool]:
    # Case A: net_revenue == 0 (free item) -> profit_margin_pct is None, no ZeroDivisionError
    df_free = pd.DataFrame(
        [
            {
                "order_id": "ORD-Z1",
                "order_date": "2025-08-01",
                "product_id": "P-0",
                "product_name": "Promo Sample",
                "category": "Promo",
                "quantity": 2,
                "unit_price": 0.0,
                "unit_cost": 5.0,
                "discount": 0.0,
                "order_status": "delivered",
            }
        ]
    )
    meta = {
        "file_name": "free.csv",
        "analysis_readiness": "ready",
        "discount_metadata": {"unit": "percentage"},
    }
    res_free = calculate_kpis(df_free, meta)

    # Case B: all rows pending -> 0 included rows -> None for margin/AOV/ASP + warning
    df_pending = df_free.copy()
    df_pending["order_status"] = "pending"
    res_pending = calculate_kpis(df_pending, meta)

    ok = (
        res_free["status"] == "success"
        and res_free["overall_kpis"]["net_revenue"] == 0.0
        and res_free["overall_kpis"]["gross_profit"] == -10.0
        and res_free["overall_kpis"]["profit_margin_pct"] is None
        and res_free["overall_kpis"]["average_order_value"] == 0.0
        and res_pending["status"] == "success"
        and res_pending["metadata"]["row_summary"]["included_rows"] == 0
        and res_pending["overall_kpis"]["profit_margin_pct"] is None
        and res_pending["overall_kpis"]["average_order_value"] is None
        and res_pending["overall_kpis"]["average_selling_price_per_unit"] is None
        and len(res_pending["warnings"]) >= 1
    )
    return ("zero_values_and_division_by_zero_safe", ok)


def test_missing_metadata_and_missing_values_rejected() -> tuple[str, bool]:
    df = _sample_percentage_df()

    # 1. Missing discount unit metadata -> must NOT guess
    res_no_unit = calculate_kpis(df, {"file_name": "no_meta.csv", "analysis_readiness": "ready"})

    # 2. Non-ready dataset -> blocked
    res_not_ready = calculate_kpis(
        df,
        {
            "file_name": "blocked.csv",
            "analysis_readiness": "blocked",
            "discount_metadata": {"unit": "percentage"},
        },
    )

    # 3. Missing numeric value (NaN) -> must NOT invent 0
    df_nan = df.copy()
    df_nan.loc[0, "unit_price"] = np.nan
    res_nan = calculate_kpis(
        df_nan,
        {
            "file_name": "nan.csv",
            "analysis_readiness": "ready",
            "discount_metadata": {"unit": "percentage"},
        },
    )

    ok = (
        res_no_unit["status"] == "error"
        and any("discount unit" in e.lower() for e in res_no_unit["errors"])
        and res_not_ready["status"] == "error"
        and any("not ready" in e.lower() for e in res_not_ready["errors"])
        and res_nan["status"] == "error"
        and any("unit_price" in e for e in res_nan["errors"])
    )
    return ("missing_metadata_and_nan_values_rejected", ok)


def test_integration_with_agent1_reports() -> tuple[str, bool]:
    # Test against Agent 1's actual persisted reports for percentage, fixed_amount, and real data.
    ok = True
    for report_name, expected_unit in [
        ("agent_perfect_valid_validation_report.json", "percentage"),
        ("agent_aliases_valid_validation_report.json", "fixed_amount"),
        ("noor_threads_sales_validation_report.json", "percentage"),
    ]:
        report_path = DEFAULT_REPORTS_DIR / report_name
        if not report_path.exists():
            continue
        df, meta = load_validated_inputs(report_path)
        res = calculate_kpis(df, meta)
        json.dumps(res)
        if res["status"] != "success":
            ok = False
        if res["metadata"]["discount_unit"] != expected_unit:
            ok = False
        if res["overall_kpis"]["total_orders"] <= 0:
            ok = False
    return ("integration_with_agent1_validated_outputs", ok)


def test_sitara_wear_and_missing_cost_and_status_table() -> tuple[str, bool]:
    # 1. Verify sitara_wear_sales.csv exact KPIs, status breakdown, and channel KPIs
    from config import TEST_DATASETS_DIR
    from data_agent.agent import run_data_agent

    sitara_csv = TEST_DATASETS_DIR / "sitara_wear_sales.csv"
    ok_sitara = True
    if sitara_csv.exists():
        rep = run_data_agent(sitara_csv, reports_dir=DEFAULT_REPORTS_DIR, write_outputs=True)
        df_s, meta_s = load_validated_inputs(rep)
        kpi_s = calculate_kpis(df_s, meta_s)
        ov = kpi_s["overall_kpis"]
        sb = {r["status"]: r for r in kpi_s["status_breakdown"]}
        ch = {r["channel"]: r for r in kpi_s["channel_kpis"]}
        ok_sitara = (
            kpi_s["status"] == "success"
            and kpi_s["metadata"]["net_revenue_source"] == "revenue_column"
            and sb["Delivered"]["orders"] == 2045
            and sb["Delivered"]["rows"] == 2500
            and sb["Delivered"]["units"] == 3232
            and sb["Returned"]["orders"] == 161
            and sb["Cancelled"]["orders"] == 122
            and ov["net_revenue"] == 8585033.0
            and ov["total_cost"] == 5029710.0
            and ov["gross_profit"] == 3555323.0
            and round(ov["profit_margin_pct"], 1) == 41.4
            and ch["Website"]["net_revenue"] == 4458051.0
            and ch["Marketplace"]["return_rate_pct"] == 15.97
        )

    # 2. Missing unit_cost -> revenue computed cleanly, profit/cost/margin are None
    df_nocost = _sample_percentage_df().drop(columns=["unit_cost"])
    meta_nocost = {
        "file_name": "no_cost.csv",
        "analysis_readiness": "partial",
        "allowed_analyses": ["revenue_analysis", "monthly_analysis"],
        "discount_metadata": {"source_column": "discount_pct", "unit": "percentage"},
    }
    res_nocost = calculate_kpis(df_nocost, meta_nocost)
    ov_nc = res_nocost["overall_kpis"]
    ok_nocost = (
        res_nocost["status"] == "success"
        and res_nocost["metadata"]["cost_available"] is False
        and ov_nc["net_revenue"] == 180.0
        and ov_nc["total_cost"] is None
        and ov_nc["gross_profit"] is None
        and ov_nc["profit_margin_pct"] is None
    )
    return ("sitara_wear_kpis_status_channel_and_missing_cost", ok_sitara and ok_nocost)


def main() -> int:
    tests = [
        test_percentage_discount_and_status_rules,
        test_fixed_amount_discount_once_per_line,
        test_zero_division_and_all_excluded_safe,
        test_missing_metadata_and_missing_values_rejected,
        test_integration_with_agent1_reports,
        test_sitara_wear_and_missing_cost_and_status_table,
    ]

    print("=" * 82)
    print("BusinessPulse Analytics - Agent 2 Module 1: KPI Calculator Test Suite")
    print("=" * 82)
    passed = 0
    for fn in tests:
        name, ok = fn()
        if ok:
            passed += 1
        print(f"{name:<58} : {'PASS' if ok else 'FAIL'}")

    print("-" * 82)
    total = len(tests)
    print(f"Summary: {passed}/{total} KPI calculator tests passed -> {'PASS' if passed == total else 'FAIL'}")
    print("=" * 82)
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
