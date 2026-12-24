"""Automated tests for BusinessPulse Analytics Agent 2 - Module 07: AI Explanation."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from business_agent.ai_explainer import (
    answer_business_question,
    build_decision_center_explanation,
)
from business_agent.kpi_calculator import calculate_kpis
from business_agent.performance_detector import detect_performance_issues
from business_agent.recommendation_engine import generate_recommendations
from business_agent.root_cause_investigator import investigate_root_causes


def _meta(name: str) -> dict[str, Any]:
    return {
        "file_name": name,
        "analysis_readiness": "ready",
        "final_quality_check_passed": True,
        "discount_metadata": {"source_column": "discount", "unit": "percentage"},
    }


def _sample_pipeline():
    df = pd.DataFrame(
        [
            {"order_id": "O1", "order_date": "2026-01-20", "product_id": "P1", "product_name": "Alpha", "category": "Tech", "quantity": 20, "unit_price": 100.0, "unit_cost": 40.0, "discount": 0.0, "order_status": "completed"},
            {"order_id": "O2", "order_date": "2026-02-20", "product_id": "P1", "product_name": "Alpha", "category": "Tech", "quantity": 10, "unit_price": 100.0, "unit_cost": 40.0, "discount": 0.0, "order_status": "completed"},
        ]
    )
    meta = _meta("explain.csv")
    kpi = calculate_kpis(df, meta)
    det = detect_performance_issues(kpi, validated_df=df)
    inv = investigate_root_causes(df, kpi, det)
    rec = generate_recommendations(df, meta, kpi, det, inv)
    return kpi, det, inv, rec


def test_1_four_question_decision_center() -> tuple[str, bool]:
    kpi, det, inv, rec = _sample_pipeline()
    exp = build_decision_center_explanation(
        kpi_result=kpi,
        detection_report=det,
        investigation_report=inv,
        recommendation_report=rec,
        decision_evaluation_report=None,
    )
    json.dumps(exp)
    dc = exp["decision_center"]
    ok = (
        exp["status"] == "success"
        and "3,000.00" in dc["what_happened"]["answer"]
        and "Lower sales quantity" in dc["why_might_it_have_happened"]["answer"]
        and "1. " in dc["what_should_i_do"]["answer"]
        and "Insufficient decision history" in dc["did_it_work"]["answer"]
    )
    return ("1. Builds all 4 Business Decision Center answers from evidence", ok)


def test_2_qa_grounded_and_refuses_unsupported_questions() -> tuple[str, bool]:
    kpi, det, inv, rec = _sample_pipeline()
    q_rev = answer_business_question("How much revenue and profit did we make?", kpi_result=kpi, detection_report=det)
    q_why = answer_business_question("Why did revenue decline?", kpi_result=kpi, investigation_report=inv)
    q_ext = answer_business_question("What is our competitor's Instagram ad budget?", kpi_result=kpi)

    ok = (
        q_rev["status"] == "success"
        and "3,000.00" in q_rev["answer"]
        and q_why["status"] == "success"
        and "Lower sales quantity" in q_why["answer"]
        and q_ext["status"] == "success"
        and "Insufficient evidence" in q_ext["answer"]
    )
    return ("2. Q&A answers supported questions & refuses unsupported ones", ok)


def test_3_llm_guardrail_blocks_invented_kpis() -> tuple[str, bool]:
    kpi, det, inv, rec = _sample_pipeline()
    # Hallucinating mock LLM invents 777777.00
    exp_bad = build_decision_center_explanation(
        kpi_result=kpi,
        detection_report=det,
        investigation_report=inv,
        recommendation_report=rec,
        use_llm=True,
        llm_client=lambda _p: "Revenue was 777777.00 and profit skyrocketed.",
    )
    dc = exp_bad["decision_center"]
    ok = (
        dc["what_happened"]["source"] == "deterministic_fallback"
        and "777777" not in dc["what_happened"]["answer"]
        and "3,000.00" in dc["what_happened"]["answer"]
    )
    return ("3. LLM guardrail rejects invented KPIs and falls back safely", ok)


def test_4_invalid_inputs_rejected() -> tuple[str, bool]:
    exp = build_decision_center_explanation(
        kpi_result={"status": "error"},
        detection_report={"status": "error"},
        investigation_report={"status": "error"},
        recommendation_report={"status": "error"},
    )
    q_empty = answer_business_question("", kpi_result={"status": "success"})
    ok = exp["status"] == "error" and len(exp["errors"]) == 4 and q_empty["status"] == "error"
    return ("4. Invalid reports and empty questions rejected cleanly", ok)


def main() -> int:
    tests = [
        test_1_four_question_decision_center,
        test_2_qa_grounded_and_refuses_unsupported_questions,
        test_3_llm_guardrail_blocks_invented_kpis,
        test_4_invalid_inputs_rejected,
    ]
    print("=" * 84)
    print("BusinessPulse Analytics - Agent 2 Module 07: AI Explanation Test Suite")
    print("=" * 84)
    passed = 0
    for fn in tests:
        name, ok = fn()
        if ok:
            passed += 1
        print(f"{name:<68} : {'PASS' if ok else 'FAIL'}")
    print("-" * 84)
    print(f"Summary: {passed}/{len(tests)} AI explanation tests passed -> {'PASS' if passed == len(tests) else 'FAIL'}")
    print("=" * 84)
    return 0 if passed == len(tests) else 1


if __name__ == "__main__":
    sys.exit(main())
