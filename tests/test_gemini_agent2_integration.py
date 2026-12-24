"""Integration tests connecting Agent 2 outputs to the live Gemini API."""

from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from business_agent import (
    calculate_kpis,
    detect_performance_issues,
    generate_business_explanation,
    generate_recommendations,
    investigate_root_causes,
    load_validated_inputs,
)
from config import DEFAULT_REPORTS_DIR, TEST_DATASETS_DIR
from data_agent.agent import run_data_agent


def _get_noor_agent2_outputs():
    report_path = DEFAULT_REPORTS_DIR / "noor_threads_sales_validation_report.json"
    if not report_path.exists():
        a1 = run_data_agent(TEST_DATASETS_DIR / "noor_threads_sales.csv", reports_dir=DEFAULT_REPORTS_DIR)
        df, meta = load_validated_inputs(a1)
    else:
        df, meta = load_validated_inputs(report_path)

    kpi = calculate_kpis(df, meta)
    det = detect_performance_issues(kpi, validated_df=df)
    inv = investigate_root_causes(df, kpi, det)
    rec = generate_recommendations(df, meta, kpi, det, inv)
    return kpi, det, inv, rec


def test_1_live_agent2_to_gemini_explanation() -> None:
    kpi, det, inv, rec = _get_noor_agent2_outputs()
    res = generate_business_explanation(
        kpi_result=kpi,
        detection_report=det,
        investigation_report=inv,
        recommendation_report=rec,
        use_llm=True,
    )
    assert res["status"] == "success"
    assert res["explanation"] and len(res["explanation"]) > 50
    assert res["source"] == "gemini_verified", (
        f"Expected live Gemini verified output, got source={res['source']!r}, "
        f"gemini_status={res.get('gemini_status')!r}, detail={res.get('error_detail')!r}"
    )
    assert res["gemini_status"] == "success"
    # Verify actual calculated metrics are present in the evidence pack passed to Gemini.
    assert res["evidence_used"]["overall_kpis"]["net_revenue"] == 9447835.0
    assert res["evidence_used"]["overall_kpis"]["gross_profit"] == 3814055.0


def test_2_handles_api_errors_and_empty_responses_gracefully() -> None:
    kpi, det, inv, rec = _get_noor_agent2_outputs()

    # Empty response -> deterministic fallback
    res_empty = generate_business_explanation(
        kpi_result=kpi,
        detection_report=det,
        investigation_report=inv,
        recommendation_report=rec,
        use_llm=True,
        llm_caller=lambda _p: {"status": "error", "error_type": "empty_response", "message": "Empty.", "text": None},
    )
    assert res_empty["status"] == "success"
    assert res_empty["source"] == "deterministic_fallback"
    assert res_empty["gemini_status"] == "error"
    assert "9,447,835.00" in res_empty["explanation"]

    # Quota/network API error -> deterministic fallback
    res_err = generate_business_explanation(
        kpi_result=kpi,
        detection_report=det,
        investigation_report=inv,
        recommendation_report=rec,
        use_llm=True,
        llm_caller=lambda _p: {"status": "error", "error_type": "quota_error", "message": "Quota exceeded.", "text": None},
    )
    assert res_err["status"] == "success"
    assert res_err["source"] == "deterministic_fallback"
    assert "quota_error" in (res_err["error_detail"] or "")


def test_3_rejects_hallucinated_gemini_metrics() -> None:
    kpi, det, inv, rec = _get_noor_agent2_outputs()

    res_hallucinated = generate_business_explanation(
        kpi_result=kpi,
        detection_report=det,
        investigation_report=inv,
        recommendation_report=rec,
        use_llm=True,
        llm_caller=lambda _p: {
            "status": "success",
            "model": "mock",
            "text": "Revenue reached 999,888,777.00 and profit was 555,444,333.00.",
        },
    )
    assert res_hallucinated["status"] == "success"
    assert res_hallucinated["source"] == "deterministic_fallback"
    assert res_hallucinated["gemini_status"] == "rejected_ungrounded"
    assert "999,888,777" not in res_hallucinated["explanation"]
    assert "9,447,835.00" in res_hallucinated["explanation"]
