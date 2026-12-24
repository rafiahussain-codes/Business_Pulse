"""Session state, and running both agents on an uploaded file."""

from __future__ import annotations

import tempfile
import uuid
from pathlib import Path
from typing import Any

import streamlit as st

from business_agent import (
    DEFAULT_DECISIONS_STORE,
    calculate_kpis,
    generate_business_explanation,
    load_validated_inputs,
)
from business_agent.agent import analyze_dataset
from config import DEFAULT_CURRENCY, DEFAULT_REPORTS_DIR
from data_agent.agent import run_data_agent


def init_session_state() -> None:
    defaults: dict[str, Any] = {
        "file_hash": None,
        "uploaded_file_name": None,
        "agent1_report": None,
        "validated_df": None,
        "validated_meta": None,
        "kpi_result": None,
        "detection_report": None,
        "investigation_report": None,
        "recommendation_report": None,
        "decision_evaluation": None,
        "ai_explanation": None,
        "last_simulation": None,
        "qa_result": None,
        "pipeline_error": None,
        "last_use_gemini": False,
        "currency_label": DEFAULT_CURRENCY,
        "decisions_store_path": DEFAULT_DECISIONS_STORE,
    }
    for key, val in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = val


def _clear_agent2_state() -> None:
    for key in (
        "validated_df",
        "validated_meta",
        "kpi_result",
        "detection_report",
        "investigation_report",
        "recommendation_report",
        "decision_evaluation",
        "ai_explanation",
        "last_simulation",
        "qa_result",
        "pipeline_error",
    ):
        st.session_state[key] = None


def process_uploaded_bytes(
    file_name: str,
    raw_bytes: bytes,
    *,
    use_gemini: bool,
    decisions_store: Path = DEFAULT_DECISIONS_STORE,
    exclude_faulty_rows: bool = False,
) -> None:
    """Run Agent 1 first; proceed to Agent 2 when ready or partial with revenue_analysis allowed."""
    _clear_agent2_state()
    st.session_state["uploaded_file_name"] = file_name
    # Unique folder per upload: two stores may both upload a file called 'sales.csv'.
    run_dir = DEFAULT_REPORTS_DIR / "runs" / uuid.uuid4().hex

    with tempfile.TemporaryDirectory() as tmp_dir:
        safe_name = Path(file_name).name or "uploaded.csv"
        tmp_csv = Path(tmp_dir) / safe_name
        tmp_csv.write_bytes(raw_bytes)

        agent1_report = run_data_agent(
            tmp_csv,
            reports_dir=run_dir,
            write_outputs=True,
            exclude_faulty_rows=exclude_faulty_rows,
        )

        st.session_state["agent1_report"] = agent1_report

        readiness = str(agent1_report.get("analysis_readiness", "blocked")).lower()
        allowed = agent1_report.get("allowed_analyses", [])
        can_run_full = (
            readiness == "ready" and agent1_report.get("final_quality_check_passed") is True
        )
        can_run_partial_revenue = (
            readiness == "partial" and "revenue_analysis" in allowed
        )

        if not (can_run_full or can_run_partial_revenue):
            return

        df, meta = load_validated_inputs(agent1_report)

    try:
        kpi_result = calculate_kpis(df, meta)
        if kpi_result.get("status") != "success":
            st.session_state["pipeline_error"] = "; ".join(kpi_result.get("errors", ["KPI calculation failed."]))
            return
        if kpi_result["overall_kpis"]["total_orders"] == 0:
            found = ", ".join(f"{s['status']} ({s['rows']})" for s in kpi_result["status_breakdown"])
            raw = ", ".join(agent1_report.get("unknown_status_values", [])[:8])
            st.session_state["kpi_result"] = None
            st.session_state["pipeline_error"] = (
                f"No delivered orders were found, so sales cannot be calculated. Statuses in your file: {found}."
                + (f" These were not recognised: {raw}." if raw else "")
                + " Use 'Delivered' or 'Completed' for finished orders and upload again."
            )
            return

        analysis = analyze_dataset(
            df,
            meta,
            kpi_result,
            currency=st.session_state.get("currency_label", DEFAULT_CURRENCY),
            decisions_store_path=decisions_store,
        )
        ai_explanation = generate_business_explanation(
            kpi_result=kpi_result,
            detection_report=analysis["detection_report"],
            investigation_report=analysis["investigation_report"],
            recommendation_report=analysis["recommendation_report"],
            decision_evaluation_report=analysis["decision_evaluation"],
            use_llm=use_gemini,
        )

        st.session_state["validated_df"] = df
        st.session_state["validated_meta"] = meta
        st.session_state["kpi_result"] = kpi_result
        st.session_state.update(analysis)
        st.session_state["ai_explanation"] = ai_explanation
    except Exception as exc:
        st.session_state["pipeline_error"] = f"Unexpected Agent 2 error: {exc}"


def require_ready_agent2() -> bool:
    """Guard for Agent 2 pages: stops rendering if no ready dataset is loaded."""
    a1 = st.session_state.get("agent1_report")
    if a1 is None:
        st.info("Upload a file in **1. Upload your sales file** to begin.")
        return False
    readiness = str(a1.get("analysis_readiness", "blocked")).lower()
    allowed = a1.get("allowed_analyses", [])
    if readiness != "ready" and not (readiness == "partial" and "revenue_analysis" in allowed):
        st.error(
            f"**{a1.get('file_name')}** cannot be analysed yet. "
            "Fix the points listed in section 1 and upload again."
        )
        return False
    if st.session_state.get("pipeline_error"):
        st.error(st.session_state["pipeline_error"])
        return False
    if st.session_state.get("kpi_result") is None:
        st.warning("Analysis results are not available yet.")
        return False
    return True
