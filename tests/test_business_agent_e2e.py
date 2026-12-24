"""End-to-End Test Suite covering Agent 1 + all 7 Agent 2 Business Analyst Modules."""

from __future__ import annotations

import json
import logging
import sys
import tempfile
from pathlib import Path

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from business_agent import (
    answer_business_question,
    approve_and_save_decision,
    run_business_agent,
)
from config import DEFAULT_REPORTS_DIR, TEST_DATASETS_DIR
from data_agent.agent import run_data_agent


def test_e2e_synthetic_two_period_lifecycle() -> tuple[str, bool]:
    """Run full Agent 1 -> Modules 01..07 lifecycle, approve a decision, then evaluate on a newer upload."""
    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        reports_dir = tmp_dir / "reports"
        store_path = tmp_dir / "decisions.json"

        # Upload 1: 7 months of sales with a Feb->Jul decline and high discount on P2
        csv1 = tmp_dir / "period1.csv"
        rows1 = [
            "order_id,order_date,product_id,product_name,category,quantity,unit_price,unit_cost,discount,order_status",
            "O1,2025-01-15,P1,Alpha,Tech,20,100,40,0,completed",
            "O2,2025-02-15,P1,Alpha,Tech,20,100,40,0,completed",
            "O3,2025-03-15,P1,Alpha,Tech,20,100,40,0,completed",
            "O4,2025-04-15,P1,Alpha,Tech,20,100,40,0,completed",
            "O5,2025-05-15,P1,Alpha,Tech,20,100,40,0,completed",
            "O6,2025-06-15,P1,Alpha,Tech,20,100,40,0,completed",
            "O7,2025-07-20,P1,Alpha,Tech,10,100,40,0,completed",
            "O8,2025-07-22,P2,LossSKU,Promo,10,40,50,20,completed",
        ]
        csv1.write_text("\n".join(rows1) + "\n", encoding="utf-8")

        a1_rep1 = run_data_agent(csv1, reports_dir=reports_dir, write_outputs=True)
        a2_rep1 = run_business_agent(
            a1_rep1,
            decisions_store_path=store_path,
            reports_dir=reports_dir,
            write_outputs=True,
        )

        # Approve a decision based on Run 1's baseline KPIs for P2 (negative profit -> target > 0)
        dec_save = approve_and_save_decision(
            decision_title="Reprice LossSKU and remove discount",
            reason="Fix negative gross profit flagged in Module 02 & 05.",
            decision_date="2025-07-25",
            target_kpi="gross_profit",
            baseline_kpi_result=a2_rep1["module_01_kpis"],
            target_value=100.0,
            scope="product",
            entity_id="P2",
            min_evaluation_days=30,
            store_path=store_path,
        )

        # Upload 2: 2 months later (through 2025-09-25) where P2 was repriced to 70, discount 0 -> profit = +200!
        csv2 = tmp_dir / "period2.csv"
        rows2 = rows1 + [
            "O9,2025-08-25,P1,Alpha,Tech,20,100,40,0,completed",
            "O10,2025-09-25,P2,LossSKU,Promo,10,70,50,0,completed",
        ]
        csv2.write_text("\n".join(rows2) + "\n", encoding="utf-8")

        a1_rep2 = run_data_agent(csv2, reports_dir=reports_dir, write_outputs=True)
        a2_rep2 = run_business_agent(
            a1_rep2,
            decisions_store_path=store_path,
            reports_dir=reports_dir,
            write_outputs=True,
        )

        json.dumps(a2_rep2)
        qa = answer_business_question(
            "Did it work?",
            kpi_result=a2_rep2["module_01_kpis"],
            decision_evaluation_report=a2_rep2["module_06_decision_tracking"],
        )

        ok = (
            a1_rep1["analysis_readiness"] == "ready"
            and a2_rep1["status"] == "success"
            and a2_rep1["module_02_detection"]["total_issues_detected"] > 0
            and a2_rep1["module_03_root_cause"]["metadata"]["issues_investigated"] > 0
            and len(a2_rep1["module_04_simulations"]) == 2
            and a2_rep1["module_05_recommendations"]["total_recommendations"] > 0
            and a2_rep1["module_06_decision_tracking"]["total_decisions"] == 0
            and dec_save["status"] == "success"
            and a2_rep2["status"] == "success"
            and a2_rep2["module_06_decision_tracking"]["outcomes"]["succeeded"] == 1
            and "succeeded" in a2_rep2["module_07_explanation"]["decision_center"]["did_it_work"]["answer"].lower()
            and "succeeded" in qa["answer"].lower()
            and Path(a2_rep2["report_path"]).exists()
        )
        return ("1. Full 7-module synthetic lifecycle (including 'Did it work?')", ok)


def test_e2e_noor_threads_real_dataset() -> tuple[str, bool]:
    noor_csv = TEST_DATASETS_DIR / "noor_threads_sales.csv"
    if not noor_csv.exists():
        return ("2. Full 7-module noor_threads_sales.csv E2E (skipped)", True)

    with tempfile.TemporaryDirectory() as tmp:
        store_path = Path(tmp) / "noor_decisions.json"
        a1_rep = run_data_agent(noor_csv, reports_dir=DEFAULT_REPORTS_DIR, write_outputs=True)
        a2_rep = run_business_agent(
            a1_rep,
            decisions_store_path=store_path,
            reports_dir=DEFAULT_REPORTS_DIR,
            generate_charts=False,
            write_outputs=True,
        )
        json.dumps(a2_rep)
        dc = a2_rep["module_07_explanation"]["decision_center"]
        ok = (
            a2_rep["status"] == "success"
            and a2_rep["module_01_kpis"]["overall_kpis"]["net_revenue"] == 9447835.0
            and a2_rep["module_01_kpis"]["overall_kpis"]["gross_profit"] == 3814055.0
            and a2_rep["module_02_detection"]["status"] == "success"
            and a2_rep["module_03_root_cause"]["status"] == "success"
            and all(s["status"] == "success" for s in a2_rep["module_04_simulations"])
            and a2_rep["module_05_recommendations"]["status"] == "success"
            and a2_rep["module_06_decision_tracking"]["status"] == "success"
            and all(k in dc for k in ("what_happened", "why_might_it_have_happened", "what_should_i_do", "did_it_work"))
            and Path(a2_rep["report_path"]).exists()
        )
        return ("2. Full 7-module E2E on real noor_threads_sales.csv dataset", ok)


def test_e2e_sitara_wear_real_dataset() -> tuple[str, bool]:
    sitara_csv = TEST_DATASETS_DIR / "sitara_wear_sales.csv"
    if not sitara_csv.exists():
        return ("3. Full 7-module sitara_wear_sales.csv E2E (skipped)", True)

    with tempfile.TemporaryDirectory() as tmp:
        store_path = Path(tmp) / "sitara_decisions.json"
        a1_rep = run_data_agent(sitara_csv, reports_dir=DEFAULT_REPORTS_DIR, write_outputs=True)
        a2_rep = run_business_agent(
            a1_rep,
            decisions_store_path=store_path,
            reports_dir=DEFAULT_REPORTS_DIR,
            generate_charts=False,
            write_outputs=True,
        )
        json.dumps(a2_rep)
        k1 = a2_rep["module_01_kpis"]
        ov = k1["overall_kpis"]
        status_map = {r["status"]: r for r in k1["status_breakdown"]}
        ok = (
            a1_rep["analysis_readiness"] == "ready"
            and a2_rep["status"] == "success"
            and ov["total_orders"] == 2045
            and status_map["Returned"]["orders"] == 161
            and status_map["Cancelled"]["orders"] == 122
            and ov["net_revenue"] == 8585033.0
            and ov["gross_profit"] == 3555323.0
            and round(ov["profit_margin_pct"], 1) == 41.4
            and len(k1["channel_kpis"]) == 3
            and a2_rep["module_02_detection"]["status"] == "success"
            and a2_rep["module_03_root_cause"]["status"] == "success"
            and a2_rep["module_05_recommendations"]["status"] == "success"
            and a2_rep["module_07_explanation"]["status"] == "success"
        )
        return ("3. Full 7-module E2E on real sitara_wear_sales.csv dataset", ok)


def main() -> int:
    logging.basicConfig(level=logging.CRITICAL)
    tests = [
        test_e2e_synthetic_two_period_lifecycle,
        test_e2e_noor_threads_real_dataset,
        test_e2e_sitara_wear_real_dataset,
    ]
    print("=" * 84)
    print("BusinessPulse Analytics - Agent 2 Full 7-Module End-to-End Test Suite")
    print("=" * 84)
    passed = 0
    for fn in tests:
        name, ok = fn()
        if ok:
            passed += 1
        print(f"{name:<68} : {'PASS' if ok else 'FAIL'}")
    print("-" * 84)
    print(f"Summary: {passed}/{len(tests)} E2E tests passed -> {'PASS' if passed == len(tests) else 'FAIL'}")
    print("=" * 84)
    return 0 if passed == len(tests) else 1


if __name__ == "__main__":
    sys.exit(main())
