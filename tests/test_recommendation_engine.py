"""Automated tests for BusinessPulse Analytics Agent 2 - Module 05: Recommendations."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from business_agent.kpi_calculator import calculate_kpis, load_validated_inputs
from business_agent.performance_detector import detect_performance_issues
from business_agent.recommendation_engine import (
    generate_recommendations,
    verify_llm_text_grounded,
)
from business_agent.root_cause_investigator import investigate_root_causes
from config import DEFAULT_REPORTS_DIR


def _meta(name: str) -> dict[str, Any]:
    return {
        "file_name": name,
        "analysis_readiness": "ready",
        "final_quality_check_passed": True,
        "discount_metadata": {"source_column": "discount", "unit": "percentage"},
    }


def _problem_df() -> pd.DataFrame:
    # P1: drops in Feb (-40% qty) + healthy margin
    # P2: negative profit (-150 across 5 orders) with 25% discount (>= 5 orders passes small-sample guard)
    rows = [
        {"order_id": "O1", "order_date": "2026-01-20", "product_id": "P1", "product_name": "Core", "category": "Tech", "quantity": 20, "unit_price": 100.0, "unit_cost": 40.0, "discount": 0.0, "order_status": "completed"},
        {"order_id": "O3", "order_date": "2026-02-20", "product_id": "P1", "product_name": "Core", "category": "Tech", "quantity": 12, "unit_price": 100.0, "unit_cost": 40.0, "discount": 0.0, "order_status": "completed"},
    ] + [
        {"order_id": f"L{k}", "order_date": "2026-01-22" if k < 3 else "2026-02-22", "product_id": "P2", "product_name": "LossItem", "category": "Promo", "quantity": 4, "unit_price": 50.0, "unit_cost": 45.0, "discount": 25.0, "order_status": "completed"}
        for k in range(5)
    ]
    return pd.DataFrame(rows)


def test_1_generates_prioritized_recommendations() -> tuple[str, bool]:
    df = _problem_df()
    meta = _meta("rec_test.csv")
    kpi = calculate_kpis(df, meta)
    det = detect_performance_issues(kpi, validated_df=df)
    inv = investigate_root_causes(df, kpi, det)
    rec = generate_recommendations(df, meta, kpi, det, inv)
    json.dumps(rec)

    recs = rec["recommendations"]
    scores = [r["priority_score"] for r in recs]
    ok = (
        rec["status"] == "success"
        and len(recs) >= 2
        and scores == sorted(scores, reverse=True)
        and recs[0]["priority_rank"] == 1
        and all(r["supporting_evidence"] for r in recs)
        and any("Negative Profit" in r["title"] for r in recs)
    )
    return ("1. Generates impact-prioritized evidence-based recommendations", ok)


def test_2_healthy_business_zero_recommendations() -> tuple[str, bool]:
    df = pd.DataFrame(
        [
            {"order_id": "O1", "order_date": "2026-01-20", "product_id": "P1", "product_name": "Alpha", "category": "A", "quantity": 10, "unit_price": 100.0, "unit_cost": 40.0, "discount": 5.0, "order_status": "completed"},
            {"order_id": "O2", "order_date": "2026-01-22", "product_id": "P2", "product_name": "Beta", "category": "B", "quantity": 10, "unit_price": 100.0, "unit_cost": 40.0, "discount": 5.0, "order_status": "completed"},
            {"order_id": "O3", "order_date": "2026-02-20", "product_id": "P1", "product_name": "Alpha", "category": "A", "quantity": 11, "unit_price": 100.0, "unit_cost": 40.0, "discount": 5.0, "order_status": "completed"},
            {"order_id": "O4", "order_date": "2026-02-22", "product_id": "P2", "product_name": "Beta", "category": "B", "quantity": 11, "unit_price": 100.0, "unit_cost": 40.0, "discount": 5.0, "order_status": "completed"},
        ]
    )
    meta = _meta("healthy.csv")
    kpi = calculate_kpis(df, meta)
    det = detect_performance_issues(kpi, validated_df=df)
    inv = investigate_root_causes(df, kpi, det)
    rec = generate_recommendations(df, meta, kpi, det, inv)
    ok = rec["status"] == "success" and rec["total_recommendations"] == 0
    return ("2. Healthy business produces 0 corrective recommendations", ok)


def test_3_llm_guardrail_accepts_grounded_and_rejects_hallucinated() -> tuple[str, bool]:
    df = _problem_df()
    meta = _meta("llm_guard.csv")
    kpi = calculate_kpis(df, meta)
    det = detect_performance_issues(kpi, validated_df=df)
    inv = investigate_root_causes(df, kpi, det)

    # Valid grounded mock LLM (uses no invented numbers)
    res_good = generate_recommendations(
        df,
        meta,
        kpi,
        det,
        inv,
        use_llm=True,
        llm_client=lambda _prompt: "Review the affected product pricing and discounts based on the calculated evidence.",
    )
    # Hallucinating mock LLM (invents 999999.99)
    res_bad = generate_recommendations(
        df,
        meta,
        kpi,
        det,
        inv,
        use_llm=True,
        llm_client=lambda _prompt: "This action will guarantee 999999.99 in profit next week.",
    )

    ok = (
        all(r["explanation_source"] == "llm_verified" for r in res_good["recommendations"])
        and all(r["explanation_source"] == "deterministic_fallback" for r in res_bad["recommendations"])
        and verify_llm_text_grounded("Revenue changed by 150.00.", {"estimated_revenue_impact": 150.0}) is True
        and verify_llm_text_grounded("Revenue changed by 88888.00.", {"estimated_revenue_impact": 150.0}) is False
    )
    return ("3. LLM guardrail accepts grounded text & blocks hallucinated numbers", ok)


def test_4_invalid_inputs_rejected() -> tuple[str, bool]:
    res = generate_recommendations(
        pd.DataFrame(),
        {},
        {"status": "error"},
        {"status": "error"},
        {"status": "error"},
    )
    ok = res["status"] == "error" and len(res["errors"]) >= 3
    return ("4. Invalid upstream reports rejected cleanly", ok)


def test_5_noor_threads_integration() -> tuple[str, bool]:
    report_path = DEFAULT_REPORTS_DIR / "noor_threads_sales_validation_report.json"
    if not report_path.exists():
        return ("5. noor_threads_sales.csv integration (skipped)", True)
    df, meta = load_validated_inputs(report_path)
    kpi = calculate_kpis(df, meta)
    det = detect_performance_issues(kpi, validated_df=df)
    inv = investigate_root_causes(df, kpi, det)
    rec = generate_recommendations(df, meta, kpi, det, inv)
    json.dumps(rec)
    ok = rec["status"] == "success" and rec["total_recommendations"] >= 1
    return ("5. End-to-end noor_threads_sales.csv recommendations", ok)


def main() -> int:
    tests = [
        test_1_generates_prioritized_recommendations,
        test_2_healthy_business_zero_recommendations,
        test_3_llm_guardrail_accepts_grounded_and_rejects_hallucinated,
        test_4_invalid_inputs_rejected,
        test_5_noor_threads_integration,
    ]
    print("=" * 84)
    print("BusinessPulse Analytics - Agent 2 Module 05: Recommendations Test Suite")
    print("=" * 84)
    passed = 0
    for fn in tests:
        name, ok = fn()
        if ok:
            passed += 1
        print(f"{name:<68} : {'PASS' if ok else 'FAIL'}")
    print("-" * 84)
    print(f"Summary: {passed}/{len(tests)} recommendation tests passed -> {'PASS' if passed == len(tests) else 'FAIL'}")
    print("=" * 84)
    return 0 if passed == len(tests) else 1


if __name__ == "__main__":
    sys.exit(main())
