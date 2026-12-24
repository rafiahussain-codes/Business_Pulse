"""Central Business Analyst Coordinator for BusinessPulse Analytics (Agent 2).

Orchestrates Modules 01–07 on validated Agent 1 outputs without duplicating
calculations or modifying Agent 1 files:
  - Module 01: KPI Calculation
  - Module 02: Performance Detection
  - Module 03: Root-Cause Investigation
  - Module 04: What-If Simulation
  - Module 05: Business Recommendations
  - Module 06: Decision Tracking
  - Module 07: AI Explanation (Business Decision Center + Q&A)
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any, Callable

import pandas as pd

from business_agent.ai_explainer import build_decision_center_explanation
from business_agent.decision_tracker import (
    DEFAULT_DECISIONS_STORE,
    evaluate_all_decisions,
)
from business_agent.kpi_calculator import calculate_kpis, load_validated_inputs
from business_agent.performance_detector import detect_performance_issues
from business_agent.recommendation_engine import generate_recommendations
from business_agent.root_cause_investigator import investigate_root_causes
from business_agent.what_if_simulator import run_multiple_scenarios
from config import DEFAULT_CURRENCY, DEFAULT_REPORTS_DIR, DEFAULT_VISUALIZATIONS_DIR

logger = logging.getLogger(__name__)


def analyze_dataset(
    df: pd.DataFrame,
    metadata: dict[str, Any],
    kpi_result: dict[str, Any],
    *,
    currency: str = DEFAULT_CURRENCY,
    decisions_store_path: str | Path = DEFAULT_DECISIONS_STORE,
    generate_charts: bool = False,
    charts_dir: str | Path = DEFAULT_VISUALIZATIONS_DIR,
    use_llm: bool = False,
    llm_client: Callable[[str], str] | None = None,
) -> dict[str, dict[str, Any]]:
    """Run detection, root cause, recommendations and decision tracking on calculated KPIs."""
    # Module 02: Performance Detection
    detection_report = detect_performance_issues(
        kpi_result,
        validated_df=df,
        currency=currency,
        generate_charts=generate_charts,
        charts_dir=charts_dir,
    )

    # Module 03: Root-Cause Investigation
    investigation_report = investigate_root_causes(
        df,
        kpi_result,
        detection_report,
        generate_charts=generate_charts,
        charts_dir=charts_dir,
    )

    # Module 05: Business Recommendations
    recommendation_report = generate_recommendations(
        df,
        metadata,
        kpi_result,
        detection_report,
        investigation_report,
        use_llm=use_llm,
        llm_client=llm_client,
    )

    # Module 06: Decision Tracking (evaluate any previously approved decisions)
    decision_evaluation = evaluate_all_decisions(
        kpi_result,
        store_path=decisions_store_path,
        future_validated_df=df,
        future_metadata=metadata,
    )

    return {
        "detection_report": detection_report,
        "investigation_report": investigation_report,
        "recommendation_report": recommendation_report,
        "decision_evaluation": decision_evaluation,
    }


def run_business_agent(
    validation_report: dict[str, Any] | str | Path,
    *,
    scenarios: list[dict[str, Any]] | None = None,
    decisions_store_path: str | Path = DEFAULT_DECISIONS_STORE,
    reports_dir: str | Path = DEFAULT_REPORTS_DIR,
    generate_charts: bool = False,
    charts_dir: str | Path = DEFAULT_VISUALIZATIONS_DIR,
    use_llm: bool = False,
    llm_client: Callable[[str], str] | None = None,
    write_outputs: bool = True,
) -> dict[str, Any]:
    """Execute the full 7-module Business Analyst Agent workflow on an Agent 1 ready dataset."""
    try:
        df, metadata = load_validated_inputs(validation_report)
    except Exception as exc:
        logger.error("Agent 2 intake rejected dataset: %s", exc)
        return {
            "status": "error",
            "errors": [str(exc)],
            "file_name": (
                validation_report.get("file_name")
                if isinstance(validation_report, dict)
                else str(validation_report)
            ),
        }

    file_name = metadata.get("file_name", "dataset.csv")
    stem = Path(file_name).stem

    # Module 01: KPI Calculation
    kpi_result = calculate_kpis(df, metadata)
    if kpi_result.get("status") != "success":
        return {"status": "error", "errors": kpi_result.get("errors", []), "file_name": file_name}

    # Modules 02, 03, 05 and 06
    analysis = analyze_dataset(
        df,
        metadata,
        kpi_result,
        decisions_store_path=decisions_store_path,
        generate_charts=generate_charts,
        charts_dir=charts_dir,
        use_llm=use_llm,
        llm_client=llm_client,
    )

    # Module 04: What-If Simulation (default + user-specified scenarios)
    default_scenarios = scenarios if scenarios is not None else [
        {"scenario_name": "Increase Selling Price by 5%", "price_change_pct": 5.0},
        {"scenario_name": "Increase Sales Quantity by 10%", "quantity_change_pct": 10.0},
    ]
    simulation_results = run_multiple_scenarios(df, metadata, default_scenarios)

    # Module 07: AI Explanation (4-Question Business Decision Center)
    explanation_report = build_decision_center_explanation(
        kpi_result=kpi_result,
        detection_report=analysis["detection_report"],
        investigation_report=analysis["investigation_report"],
        recommendation_report=analysis["recommendation_report"],
        decision_evaluation_report=analysis["decision_evaluation"],
        use_llm=use_llm,
        llm_client=llm_client,
    )

    bundle: dict[str, Any] = {
        "status": "success",
        "errors": [],
        "file_name": file_name,
        "module_01_kpis": kpi_result,
        "module_02_detection": analysis["detection_report"],
        "module_03_root_cause": analysis["investigation_report"],
        "module_04_simulations": simulation_results,
        "module_05_recommendations": analysis["recommendation_report"],
        "module_06_decision_tracking": analysis["decision_evaluation"],
        "module_07_explanation": explanation_report,
    }

    if write_outputs:
        out_dir = Path(reports_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        out_file = out_dir / f"{stem}_business_analysis_report.json"
        out_file.write_text(json.dumps(bundle, indent=2), encoding="utf-8")
        bundle["report_path"] = str(out_file)
    else:
        bundle["report_path"] = None

    logger.info("Agent 2 full 7-module analysis completed for '%s'.", file_name)
    return bundle
