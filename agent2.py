"""Main Controller for BusinessPulse Analytics — Business Agent 2.

Connects and executes all seven Business Analyst modules in sequence on the
validated noor_threads_sales.csv dataset (or a specified CSV), passes each
module's output to the next, validates module outputs and error handling,
prints a PASS/FAIL execution report, and displays final business analysis results.

Usage:
    python agent2.py
    python agent2.py test_datasets/noor_threads_sales.csv
"""

from __future__ import annotations

import json
import logging
import sys
import tempfile
from pathlib import Path
from typing import Any

import pandas as pd

from business_agent.ai_explainer import (
    answer_business_question,
    build_decision_center_explanation,
)
from business_agent.decision_tracker import (
    approve_and_save_decision,
    evaluate_all_decisions,
    get_decision,
)
from business_agent.kpi_calculator import calculate_kpis, load_validated_inputs
from business_agent.performance_detector import (
    DEFAULT_VISUALIZATIONS_DIR,
    detect_performance_issues,
)
from business_agent.recommendation_engine import generate_recommendations
from business_agent.root_cause_investigator import investigate_root_causes
from business_agent.what_if_simulator import run_multiple_scenarios, simulate_scenario
from config import DEFAULT_REPORTS_DIR, TEST_DATASETS_DIR
from data_agent.agent import run_data_agent

DEFAULT_DATASET_PATH: Path = TEST_DATASETS_DIR / "noor_threads_sales.csv"


# ---------------------------------------------------------------------------
# Dataset Intake (Agent 1 -> Agent 2)
# ---------------------------------------------------------------------------
def load_and_validate_source_dataset(
    csv_path: str | Path = DEFAULT_DATASET_PATH,
    reports_dir: str | Path = DEFAULT_REPORTS_DIR,
) -> tuple[pd.DataFrame, dict[str, Any], dict[str, Any]]:
    """Run Agent 1 on the target CSV and load the validated DataFrame and metadata."""
    path = Path(csv_path)
    if not path.exists():
        raise FileNotFoundError(f"Dataset not found: {path}")

    agent1_report = run_data_agent(path, reports_dir=reports_dir, write_outputs=True)
    if agent1_report.get("analysis_readiness") != "ready":
        raise ValueError(
            f"Agent 1 blocked dataset '{path.name}': "
            f"readiness={agent1_report.get('analysis_readiness')!r}, "
            f"missing={agent1_report.get('missing_columns')}"
        )
    df, metadata = load_validated_inputs(agent1_report)
    return df, metadata, agent1_report


# ---------------------------------------------------------------------------
# Module 01: KPI Calculation + Validation
# ---------------------------------------------------------------------------
def run_module_01_kpis(df: pd.DataFrame, metadata: dict[str, Any]) -> dict[str, Any]:
    return calculate_kpis(df, metadata)


def validate_module_01(kpi_result: dict[str, Any]) -> tuple[bool, str]:
    if not isinstance(kpi_result, dict) or kpi_result.get("status") != "success":
        return False, f"KPI calculation failed: {kpi_result.get('errors') if isinstance(kpi_result, dict) else 'invalid type'}"
    overall = kpi_result.get("overall_kpis", {})
    required_overall = {
        "gross_sales",
        "total_discounts",
        "net_revenue",
        "total_cost",
        "gross_profit",
        "profit_margin_pct",
        "total_orders",
        "total_units_sold",
        "average_order_value",
        "average_selling_price_per_unit",
    }
    if not required_overall.issubset(overall.keys()):
        return False, "Missing required keys in overall_kpis."
    if overall["net_revenue"] <= 0 or overall["total_orders"] <= 0:
        return False, f"Unexpected non-positive KPI totals: {overall}"
    if not kpi_result.get("product_kpis", {}).get("by_product") or not kpi_result.get("category_kpis") or not kpi_result.get("monthly_kpis"):
        return False, "Product, category, or monthly KPI breakdowns are empty."
    return True, (
        f"Net Revenue={overall['net_revenue']:,.2f}, Gross Profit={overall['gross_profit']:,.2f}, "
        f"Margin={overall['profit_margin_pct']}%, Orders={overall['total_orders']}"
    )


# ---------------------------------------------------------------------------
# Module 02: Performance Detection + Validation
# ---------------------------------------------------------------------------
def run_module_02_detection(
    kpi_result: dict[str, Any],
    df: pd.DataFrame,
    *,
    generate_charts: bool = True,
) -> dict[str, Any]:
    return detect_performance_issues(
        kpi_result,
        validated_df=df,
        generate_charts=generate_charts,
        charts_dir=DEFAULT_VISUALIZATIONS_DIR,
    )


def validate_module_02(detection_report: dict[str, Any]) -> tuple[bool, str]:
    if not isinstance(detection_report, dict) or detection_report.get("status") != "success":
        return False, "Performance detection failed."
    if "issues" not in detection_report or "issues_by_severity" not in detection_report:
        return False, "Missing issues or issues_by_severity in detection report."
    summary = detection_report.get("overall_performance_summary", {})
    total = detection_report.get("total_issues_detected", 0)
    if total != len(detection_report["issues"]):
        return False, "total_issues_detected does not match issues length."
    return True, (
        f"Status={summary.get('health_status')}, Total={total} "
        f"(Critical={summary.get('critical_count', 0)}, "
        f"Warning={summary.get('warning_count', 0)}, "
        f"Info={summary.get('informational_count', 0)})"
    )


# ---------------------------------------------------------------------------
# Module 03: Root-Cause Investigation + Validation
# ---------------------------------------------------------------------------
def run_module_03_root_cause(
    df: pd.DataFrame,
    kpi_result: dict[str, Any],
    detection_report: dict[str, Any],
    *,
    generate_charts: bool = True,
) -> dict[str, Any]:
    return investigate_root_causes(
        df,
        kpi_result,
        detection_report,
        generate_charts=generate_charts,
        charts_dir=DEFAULT_VISUALIZATIONS_DIR,
    )


def validate_module_03(
    investigation_report: dict[str, Any],
    detection_report: dict[str, Any],
) -> tuple[bool, str]:
    if not isinstance(investigation_report, dict) or investigation_report.get("status") != "success":
        return False, "Root-cause investigation failed."
    expected_count = sum(
        1 for i in detection_report.get("issues", []) if i.get("severity") in ("Critical", "Warning")
    )
    actual_count = len(investigation_report.get("investigations", []))
    if actual_count != expected_count:
        return False, f"Investigated {actual_count} issues, expected {expected_count} Critical/Warning issues."
    summary = investigation_report.get("overall_investigation_summary", {})
    return True, summary.get("summary", f"Investigated {actual_count} issues.")


# ---------------------------------------------------------------------------
# Module 04: What-If Simulation + Validation
# ---------------------------------------------------------------------------
def run_module_04_simulation(df: pd.DataFrame, metadata: dict[str, Any]) -> list[dict[str, Any]]:
    scenarios = [
        {"scenario_name": "Price +5% (Entire Business)", "price_change_pct": 5.0},
        {"scenario_name": "Reduce Discounts by 50% (Entire Business)", "discount_change_pct": -50.0},
        {"scenario_name": "Quantity +10% (Entire Business)", "quantity_change_pct": 10.0},
        {
            "scenario_name": "P13 Winter Jacket Price +5% & Discount -50%",
            "price_change_pct": 5.0,
            "discount_change_pct": -50.0,
            "product_id": "P13",
        },
    ]
    return run_multiple_scenarios(df, metadata, scenarios)


def validate_module_04(
    simulations: list[dict[str, Any]],
    kpi_result: dict[str, Any],
) -> tuple[bool, str]:
    if not simulations:
        return False, "No simulation results returned."
    expected_orig_rev = kpi_result["overall_kpis"]["net_revenue"]
    for sim in simulations:
        if sim.get("status") != "success":
            return False, f"Simulation '{sim.get('scenario_name')}' failed: {sim.get('errors')}"
        if sim.get("result_type") != "calculated_what_if_simulation_not_prediction":
            return False, "Simulation missing explicit non-prediction result_type."
        if sim["scope"]["target"] == "entire_business" and sim["original_results"]["revenue"] != expected_orig_rev:
            return False, "Simulation baseline revenue does not match Module 01 net_revenue."
    return True, f"Ran {len(simulations)} valid simulations matching Module 01 baseline."


# ---------------------------------------------------------------------------
# Module 05: Business Recommendations + Validation
# ---------------------------------------------------------------------------
def run_module_05_recommendations(
    df: pd.DataFrame,
    metadata: dict[str, Any],
    kpi_result: dict[str, Any],
    detection_report: dict[str, Any],
    investigation_report: dict[str, Any],
) -> dict[str, Any]:
    return generate_recommendations(
        df,
        metadata,
        kpi_result,
        detection_report,
        investigation_report,
    )


def validate_module_05(rec_report: dict[str, Any]) -> tuple[bool, str]:
    if not isinstance(rec_report, dict) or rec_report.get("status") != "success":
        return False, "Recommendation engine failed."
    recs = rec_report.get("recommendations", [])
    if not recs:
        return False, "Expected recommendations for detected issues, got 0."
    scores = [r["priority_score"] for r in recs]
    if scores != sorted(scores, reverse=True):
        return False, "Recommendations are not sorted by priority_score descending."
    if not all(r.get("supporting_evidence") for r in recs):
        return False, "One or more recommendations lack supporting_evidence."
    return True, f"Generated {len(recs)} prioritized recommendations (top: {recs[0]['title']})."


# ---------------------------------------------------------------------------
# Module 06: Decision Tracking + Validation
# ---------------------------------------------------------------------------
def run_module_06_decision_tracking(
    df: pd.DataFrame,
    metadata: dict[str, Any],
    kpi_result: dict[str, Any],
    rec_report: dict[str, Any],
    *,
    store_path: Path,
) -> dict[str, Any]:
    if store_path.exists():
        store_path.unlink()

    top_rec = rec_report["recommendations"][0]
    decision_date = kpi_result["metadata"]["reporting_period"]["end_date"]

    saved = approve_and_save_decision(
        decision_title=top_rec["title"],
        reason="Approved via Agent 2 controller based on Module 02–05 evidence.",
        decision_date=decision_date,
        target_kpi=top_rec["target_kpi"],
        baseline_kpi_result=kpi_result,
        target_change_pct=5.0,
        scope="entire_business",
        min_evaluation_days=30,
        source_recommendation_id=top_rec["recommendation_id"],
        store_path=store_path,
    )
    retrieved = (
        get_decision(saved["decision"]["decision_id"], store_path=store_path)
        if saved.get("status") == "success"
        else None
    )
    evaluation = evaluate_all_decisions(
        kpi_result,
        store_path=store_path,
        future_validated_df=df,
        future_metadata=metadata,
    )
    return {
        "saved": saved,
        "retrieved": retrieved,
        "evaluation": evaluation,
    }


def validate_module_06(tracking_bundle: dict[str, Any]) -> tuple[bool, str]:
    saved = tracking_bundle.get("saved", {})
    retrieved = tracking_bundle.get("retrieved")
    evaluation = tracking_bundle.get("evaluation", {})
    if saved.get("status") != "success" or retrieved is None:
        return False, f"Failed to approve/retrieve decision: {saved.get('errors')}"
    if evaluation.get("status") != "success" or evaluation.get("total_decisions") != 1:
        return False, "Decision evaluation failed or count mismatch."
    outcome = evaluation["evaluations"][0]["outcome"]
    if outcome not in ("succeeded", "failed", "needs_more_time"):
        return False, f"Invalid decision outcome: {outcome!r}"
    return True, (
        f"Saved & retrieved {retrieved['decision_id']} "
        f"(baseline={retrieved['baseline_value']:,.2f}, target={retrieved['target_value']:,.2f}, outcome={outcome})."
    )


# ---------------------------------------------------------------------------
# Module 07: AI Explanation + Validation
# ---------------------------------------------------------------------------
def run_module_07_explanation(
    kpi_result: dict[str, Any],
    detection_report: dict[str, Any],
    investigation_report: dict[str, Any],
    rec_report: dict[str, Any],
    tracking_bundle: dict[str, Any],
) -> dict[str, Any]:
    dc = build_decision_center_explanation(
        kpi_result=kpi_result,
        detection_report=detection_report,
        investigation_report=investigation_report,
        recommendation_report=rec_report,
        decision_evaluation_report=tracking_bundle["evaluation"],
    )
    qa_supported = answer_business_question(
        "Which products perform best and worst?",
        kpi_result=kpi_result,
        detection_report=detection_report,
        investigation_report=investigation_report,
        recommendation_report=rec_report,
        decision_evaluation_report=tracking_bundle["evaluation"],
    )
    qa_unsupported = answer_business_question(
        "What is our competitor's marketing spend?",
        kpi_result=kpi_result,
    )
    return {
        "decision_center_report": dc,
        "qa_supported": qa_supported,
        "qa_unsupported": qa_unsupported,
    }


def validate_module_07(explanation_bundle: dict[str, Any]) -> tuple[bool, str]:
    dc_rep = explanation_bundle.get("decision_center_report", {})
    if dc_rep.get("status") != "success":
        return False, f"AI explanation failed: {dc_rep.get('errors')}"
    dc = dc_rep.get("decision_center", {})
    required_q = {"what_happened", "why_might_it_have_happened", "what_should_i_do", "did_it_work"}
    if not required_q.issubset(dc.keys()):
        return False, "Missing one or more of the 4 Decision Center questions."
    if any(not dc[k].get("answer") for k in required_q):
        return False, "One or more Decision Center answers are empty."
    if "Insufficient evidence" not in explanation_bundle["qa_unsupported"].get("answer", ""):
        return False, "Unsupported Q&A failed to refuse inventing evidence."
    return True, "All 4 Decision Center answers & grounded Q&A checks passed."


# ---------------------------------------------------------------------------
# Integrated Negative & Error-Handling Validation
# ---------------------------------------------------------------------------
def run_negative_and_error_checks(df: pd.DataFrame, metadata: dict[str, Any]) -> tuple[bool, str]:
    """Verify modules reject missing data, invalid inputs, and bad parameters cleanly."""
    try:
        # 1. Missing discount metadata -> Module 01 must refuse
        bad_kpi = calculate_kpis(df, {"file_name": "no_unit.csv", "analysis_readiness": "ready"})
        if bad_kpi.get("status") != "error":
            return False, "Module 01 did not reject missing discount metadata."

        # 2. Failed KPI input -> Module 02 & 03 must refuse
        bad_det = detect_performance_issues(bad_kpi)
        bad_inv = investigate_root_causes(df, bad_kpi, bad_det)
        if bad_det.get("status") != "error" or bad_inv.get("status") != "error":
            return False, "Module 02 or 03 did not reject failed upstream KPI result."

        # 3. Invalid simulation parameter & unknown product -> Module 04 must refuse
        bad_sim_pct = simulate_scenario(df, metadata, price_change_pct=-150.0)
        bad_sim_prod = simulate_scenario(df, metadata, price_change_pct=5.0, product_id="INVALID_SKU")
        if bad_sim_pct.get("status") != "error" or bad_sim_prod.get("status") != "error":
            return False, "Module 04 did not reject invalid percentage or unknown product."

        # 4. Invalid decision input -> Module 06 must refuse
        with tempfile.TemporaryDirectory() as tmp:
            bad_dec = approve_and_save_decision(
                decision_title="",
                reason="",
                decision_date="invalid-date",
                target_kpi="unknown_kpi",
                baseline_kpi_result=bad_kpi,
                store_path=Path(tmp) / "bad.json",
            )
            if bad_dec.get("status") != "error":
                return False, "Module 06 did not reject invalid decision inputs."

        # 5. Empty question -> Module 07 must refuse
        bad_qa = answer_business_question("", kpi_result={"status": "success"})
        if bad_qa.get("status") != "error":
            return False, "Module 07 did not reject empty question."
    except Exception as exc:
        return False, f"Unhandled exception during negative checks: {exc}"

    return True, "Missing metadata, invalid inputs, unknown SKUs, and bad dates rejected safely."


# ---------------------------------------------------------------------------
# Main Pipeline Controller & Console Report
# ---------------------------------------------------------------------------
def run_agent2_pipeline(
    csv_path: str | Path = DEFAULT_DATASET_PATH,
    *,
    reports_dir: str | Path = DEFAULT_REPORTS_DIR,
    generate_charts: bool = True,
) -> dict[str, Any]:
    """Execute and validate all 7 modules of Business Agent 2 in sequence."""
    module_statuses: list[dict[str, Any]] = []
    results: dict[str, Any] = {}

    def _record(step_name: str, passed: bool, detail: str) -> None:
        module_statuses.append({"module": step_name, "status": "PASS" if passed else "FAIL", "detail": detail})

    try:
        df, metadata, agent1_report = load_and_validate_source_dataset(csv_path, reports_dir=reports_dir)
        _record(
            "Agent 1 Intake & Mapping",
            True,
            f"Loaded {agent1_report['file_name']} ({agent1_report['cleaned_rows']} rows, readiness={agent1_report['analysis_readiness']}).",
        )
        results["agent1"] = agent1_report
    except Exception as exc:
        _record("Agent 1 Intake & Mapping", False, str(exc))
        return {"overall_status": "FAIL", "module_statuses": module_statuses, "results": results}

    # Module 01
    try:
        m1 = run_module_01_kpis(df, metadata)
        ok, detail = validate_module_01(m1)
        _record("Module 01: KPI Calculation", ok, detail)
        results["module_01"] = m1
        if not ok:
            return {"overall_status": "FAIL", "module_statuses": module_statuses, "results": results}
    except Exception as exc:
        _record("Module 01: KPI Calculation", False, f"Exception: {exc}")
        return {"overall_status": "FAIL", "module_statuses": module_statuses, "results": results}

    # Module 02
    try:
        m2 = run_module_02_detection(m1, df, generate_charts=generate_charts)
        ok, detail = validate_module_02(m2)
        _record("Module 02: Performance Detection", ok, detail)
        results["module_02"] = m2
        if not ok:
            return {"overall_status": "FAIL", "module_statuses": module_statuses, "results": results}
    except Exception as exc:
        _record("Module 02: Performance Detection", False, f"Exception: {exc}")
        return {"overall_status": "FAIL", "module_statuses": module_statuses, "results": results}

    # Module 03
    try:
        m3 = run_module_03_root_cause(df, m1, m2, generate_charts=generate_charts)
        ok, detail = validate_module_03(m3, m2)
        _record("Module 03: Root-Cause Investigation", ok, detail)
        results["module_03"] = m3
        if not ok:
            return {"overall_status": "FAIL", "module_statuses": module_statuses, "results": results}
    except Exception as exc:
        _record("Module 03: Root-Cause Investigation", False, f"Exception: {exc}")
        return {"overall_status": "FAIL", "module_statuses": module_statuses, "results": results}

    # Module 04
    try:
        m4 = run_module_04_simulation(df, metadata)
        ok, detail = validate_module_04(m4, m1)
        _record("Module 04: What-If Simulation", ok, detail)
        results["module_04"] = m4
    except Exception as exc:
        _record("Module 04: What-If Simulation", False, f"Exception: {exc}")
        return {"overall_status": "FAIL", "module_statuses": module_statuses, "results": results}

    # Module 05
    try:
        m5 = run_module_05_recommendations(df, metadata, m1, m2, m3)
        ok, detail = validate_module_05(m5)
        _record("Module 05: Business Recommendations", ok, detail)
        results["module_05"] = m5
    except Exception as exc:
        _record("Module 05: Business Recommendations", False, f"Exception: {exc}")
        return {"overall_status": "FAIL", "module_statuses": module_statuses, "results": results}

    # Module 06
    try:
        dec_store = Path(reports_dir) / "agent2_decisions_ledger.json"
        m6 = run_module_06_decision_tracking(df, metadata, m1, m5, store_path=dec_store)
        ok, detail = validate_module_06(m6)
        _record("Module 06: Decision Tracking", ok, detail)
        results["module_06"] = m6
    except Exception as exc:
        _record("Module 06: Decision Tracking", False, f"Exception: {exc}")
        return {"overall_status": "FAIL", "module_statuses": module_statuses, "results": results}

    # Module 07
    try:
        m7 = run_module_07_explanation(m1, m2, m3, m5, m6)
        ok, detail = validate_module_07(m7)
        _record("Module 07: AI Explanation", ok, detail)
        results["module_07"] = m7
    except Exception as exc:
        _record("Module 07: AI Explanation", False, f"Exception: {exc}")
        return {"overall_status": "FAIL", "module_statuses": module_statuses, "results": results}

    # Integrated Negative & Error-Handling Checks
    neg_ok, neg_detail = run_negative_and_error_checks(df, metadata)
    _record("Integrated Validation & Error Checks", neg_ok, neg_detail)

    all_passed = all(item["status"] == "PASS" for item in module_statuses)

    # Persist combined Agent 2 output report
    out_dir = Path(reports_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = Path(csv_path).stem
    out_file = out_dir / f"{stem}_agent2_full_report.json"
    out_file.write_text(
        json.dumps(
            {
                "overall_status": "PASS" if all_passed else "FAIL",
                "module_statuses": module_statuses,
                "results": results,
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    return {
        "overall_status": "PASS" if all_passed else "FAIL",
        "module_statuses": module_statuses,
        "results": results,
        "report_path": str(out_file),
    }


def print_execution_report(pipeline_output: dict[str, Any]) -> None:
    """Print the PASS/FAIL module execution report and final business analysis summary."""
    print("=" * 92)
    print("BusinessPulse Analytics - Agent 2 (Business Analyst) Execution & Validation Report")
    print("=" * 92)
    for item in pipeline_output["module_statuses"]:
        print(f"{item['module']:<38} | {item['status']:<4} | {item['detail']}")
    print("-" * 92)
    print(f"OVERALL AGENT 2 STATUS: {pipeline_output['overall_status']}")
    print("=" * 92)

    results = pipeline_output.get("results", {})
    if "module_01" not in results:
        return

    m1 = results["module_01"]
    m2 = results.get("module_02", {})
    m4 = results.get("module_04", [])
    m5 = results.get("module_05", {})
    m7 = results.get("module_07", {}).get("decision_center_report", {}).get("decision_center", {})

    o = m1["overall_kpis"]
    period = m1["metadata"]["reporting_period"]
    print("\nFINAL BUSINESS ANALYSIS RESULTS")
    print("-" * 92)
    print(
        f"Reporting Period : {period['start_date']} to {period['end_date']} "
        f"({period['months_covered']} months)"
    )
    print(
        f"Actual Financials: Gross Sales={o['gross_sales']:,.2f} | Discounts={o['total_discounts']:,.2f} | "
        f"Net Revenue={o['net_revenue']:,.2f} | Cost={o['total_cost']:,.2f} | "
        f"Gross Profit={o['gross_profit']:,.2f} ({o['profit_margin_pct']}%)"
    )
    print(
        f"Orders & Volume  : {o['total_orders']} unique orders | {o['total_units_sold']} units | "
        f"AOV={o['average_order_value']:,.2f} | ASP={o['average_selling_price_per_unit']:,.2f}"
    )

    if m2:
        s = m2["overall_performance_summary"]
        print(f"Health Summary   : {s['health_status']} ({s['summary']})")

    if m4:
        print("\nWhat-If Simulation Estimates (Arithmetic Scenarios, Not Predictions):")
        for sim in m4:
            d = sim["financial_differences"]
            print(
                f"  - {sim['scenario_name']}: "
                f"Rev {sim['original_results']['revenue']:,.2f} -> {sim['simulated_results']['revenue']:,.2f} "
                f"({d['revenue_difference']:+,.2f}), "
                f"Profit {sim['original_results']['gross_profit']:,.2f} -> {sim['simulated_results']['gross_profit']:,.2f} "
                f"({d['gross_profit_difference']:+,.2f}, {d['gross_profit_pct_change']}%)"
            )

    if m5.get("recommendations"):
        print("\nTop 3 Recommendations:")
        for rec in m5["recommendations"][:3]:
            print(
                f"  {rec['priority_rank']}. [{rec['priority_tier']}] {rec['title']} "
                f"(est. profit impact: {rec['estimated_profit_impact']:+,.2f})"
                if rec["estimated_profit_impact"] is not None
                else f"  {rec['priority_rank']}. [{rec['priority_tier']}] {rec['title']}"
            )

    if m7:
        print("\nBusiness Decision Center (Module 07):")
        print(f"  1. What happened?            : {m7['what_happened']['answer']}")
        print(f"  2. Why might it happen?      : {m7['why_might_it_have_happened']['answer']}")
        print(f"  3. What should I do?         : {m7['what_should_i_do']['answer']}")
        print(f"  4. Did it work?              : {m7['did_it_work']['answer']}")

    if pipeline_output.get("report_path"):
        print(f"\nFull JSON Report Saved To: {pipeline_output['report_path']}")
    print("=" * 92)


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s: %(message)s")
    args = argv if argv is not None else sys.argv[1:]
    csv_path = Path(args[0]) if args else DEFAULT_DATASET_PATH
    output = run_agent2_pipeline(csv_path)
    print_execution_report(output)
    return 0 if output["overall_status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
