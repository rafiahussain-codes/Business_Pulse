"""Screen 7: plain-language summary and questions."""

from __future__ import annotations

import streamlit as st

from business_agent import (
    answer_business_question,
    generate_business_explanation,
)
from ui.state import require_ready_agent2


def render_ai_explanation() -> None:
    st.header("Summary & questions")
    if not require_ready_agent2():
        return

    kpi = st.session_state["kpi_result"]
    det = st.session_state["detection_report"]
    inv = st.session_state["investigation_report"]
    rec = st.session_state["recommendation_report"]
    dec_eval = st.session_state.get("decision_evaluation")

    use_gemini = st.session_state.get("use_gemini_toggle", False)

    if st.button("Refresh summary"):
        with st.spinner("Generating grounded business explanation..."):
            st.session_state["ai_explanation"] = generate_business_explanation(
                kpi_result=kpi,
                detection_report=det,
                investigation_report=inv,
                recommendation_report=rec,
                decision_evaluation_report=dec_eval,
                use_llm=use_gemini,
            )

    exp = st.session_state.get("ai_explanation")
    if exp is None or st.session_state.get("last_use_gemini") != use_gemini:
        exp = generate_business_explanation(
            kpi_result=kpi,
            detection_report=det,
            investigation_report=inv,
            recommendation_report=rec,
            decision_evaluation_report=dec_eval,
            use_llm=use_gemini,
        )
        st.session_state["ai_explanation"] = exp
        st.session_state["last_use_gemini"] = use_gemini

    source = exp.get("source", "deterministic")
    st.markdown(exp.get("explanation", "").replace("\n", "\n\n"))
    if source == "gemini_verified":
        st.caption("Written by Gemini AI. Every number was checked against the calculated results.")
    elif source == "deterministic_fallback":
        st.caption("Gemini AI could not be used this time, so this summary was written directly from the results.")
        with st.expander("Technical details"):
            st.write(exp.get("error_detail"))
    else:
        st.caption("Written directly from the calculated results, without AI.")

    st.divider()
    st.subheader("Ask a question")
    question = st.text_input(
        "Ask about revenue, profit, products, categories, causes or next steps",
        placeholder="e.g., How much revenue and profit did the business make?",
    )
    if st.button("Ask"):
        qa = answer_business_question(
            question,
            kpi_result=kpi,
            detection_report=det,
            investigation_report=inv,
            recommendation_report=rec,
            decision_evaluation_report=dec_eval,
            use_llm=use_gemini,
        )
        st.session_state["qa_result"] = qa

    qa_res = st.session_state.get("qa_result")
    if qa_res:
        if qa_res.get("status") != "success":
            st.error("; ".join(qa_res.get("errors", ["Invalid question."])))
        else:
            st.write(qa_res.get("answer"))
