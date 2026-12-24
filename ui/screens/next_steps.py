"""Screen 6: recommendations, and saved decisions with their results."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

from business_agent import (
    DEFAULT_DECISIONS_STORE,
    approve_and_save_decision,
    evaluate_all_decisions,
)
from config import DEFAULT_CURRENCY
from ui.components import fmt_money, show_table
from ui.state import require_ready_agent2

KPI_LABELS: dict[str, str] = {
    "gross_profit": "Gross profit",
    "net_revenue": "Revenue",
    "profit_margin_pct": "Profit margin",
    "average_order_value": "Average order value",
    "total_discounts": "Total discounts",
}

OUTCOME_LABELS: dict[str, str] = {
    "succeeded": "Target reached",
    "failed": "Target not reached",
    "needs_more_time": "Too early to tell",
}


def _render_saved_decisions(evaluation: dict[str, Any]) -> None:
    st.subheader("Your saved decisions")
    evaluations = evaluation.get("evaluations", [])
    if not evaluations:
        st.write("None yet. Save a decision above, then upload a newer sales file later to see whether it worked.")
        return
    show_table(
        [
            {
                "title": e.get("decision_title"),
                "result": OUTCOME_LABELS.get(e.get("outcome", ""), "Could not be checked"),
                "baseline": e.get("baseline_value"),
                "target": e.get("target_value"),
                "actual": e.get("actual_value"),
                "days": e.get("days_elapsed"),
            }
            for e in evaluations
        ],
        {
            "title": "Decision",
            "result": "Result",
            "baseline": "Before",
            "target": "Target",
            "actual": "Now",
            "days": "Days since decision",
        },
    )
    st.caption("Totals are adjusted to the same number of days, so a short period is compared fairly with a long one.")
    with st.expander("Technical details"):
        st.dataframe(pd.DataFrame(evaluations).astype(str), width="stretch", hide_index=True)


def render_recommendations_and_decisions(decisions_store: Path = DEFAULT_DECISIONS_STORE) -> None:
    st.header("What to do next")
    if not require_ready_agent2():
        return

    kpi = st.session_state["kpi_result"]
    df, meta = st.session_state["validated_df"], st.session_state["validated_meta"]
    currency = st.session_state.get("currency_label", DEFAULT_CURRENCY)
    recommendations = st.session_state["recommendation_report"].get("recommendations", [])

    if not recommendations:
        st.success("No corrective action is needed right now.")
    else:
        st.caption(
            "Amounts are estimates that assume customers keep buying the same quantity. "
            "Suggestions can overlap, so do not add the amounts together."
        )
    for rec in recommendations:
        with st.container(border=True):
            st.markdown(f"**{rec['priority_rank']}. {rec['title']}**")
            impact = rec.get("estimated_profit_impact")
            if impact is not None and impact > 0:
                st.markdown(f"Could be worth up to **{fmt_money(impact, currency)}** in profit per month.")
            for step in rec["recommended_actions"]:
                st.markdown(f"- {step}")
            with st.expander("Why this is suggested"):
                for line in rec["supporting_evidence"]:
                    st.markdown(f"- {line}")
                st.caption(f"Priority: {rec['priority_tier']}. Confidence: {rec['confidence_level']}.")

    st.divider()
    st.subheader("Save a decision and check later if it worked")
    titles = [r["title"] for r in recommendations] or ["Improve gross profit"]
    end_date = pd.Timestamp(kpi["metadata"]["reporting_period"]["end_date"]).date()
    available = [k for k in KPI_LABELS if kpi["overall_kpis"].get(k) is not None]
    with st.form("approve_decision_form"):
        title = st.selectbox("What did you decide?", options=titles, accept_new_options=True)
        reason = st.text_input("Why?", value="Based on the suggestions above.")
        c1, c2, c3 = st.columns(3)
        target_kpi = c1.selectbox("Measure to watch", options=available, format_func=KPI_LABELS.get)
        target_change = c2.number_input(
            "Target change", value=5.0, step=1.0, help="In percent. For profit margin, in points."
        )
        decision_date = c3.date_input("Start date", value=end_date)
        submitted = st.form_submit_button("Save decision")

    if submitted:
        source = next((r["recommendation_id"] for r in recommendations if r["title"] == title), None)
        saved = approve_and_save_decision(
            decision_title=title or "",
            reason=reason,
            decision_date=decision_date.isoformat(),
            target_kpi=target_kpi,
            baseline_kpi_result=kpi,
            target_change_pct=float(target_change),
            target_direction="decrease" if target_change < 0 else "increase",
            scope="entire_business",
            min_evaluation_days=30,
            source_recommendation_id=source,
            store_path=decisions_store,
        )
        if saved.get("status") == "success":
            st.success("Decision saved.")
        else:
            st.error("; ".join(saved.get("errors", ["The decision could not be saved."])))

    evaluation = evaluate_all_decisions(kpi, store_path=decisions_store, future_validated_df=df, future_metadata=meta)
    st.session_state["decision_evaluation"] = evaluation
    _render_saved_decisions(evaluation)
