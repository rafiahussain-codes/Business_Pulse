"""BusinessPulse Analytics web app (Streamlit).

This file sets up the page and the navigation. Screens are in ui/screens; all
calculations are in data_agent and business_agent.

Run:
    streamlit run app.py
"""

from __future__ import annotations

from pathlib import Path

import streamlit as st

from business_agent import (
    DEFAULT_DECISIONS_STORE,
)
from ui.screens.causes import render_root_cause_investigation
from ui.screens.next_steps import render_recommendations_and_decisions
from ui.screens.overview import render_kpis_and_charts
from ui.screens.problems import render_performance_detection
from ui.screens.summary import render_ai_explanation
from ui.screens.upload import render_upload_and_validation
from ui.screens.what_if import render_what_if_simulation
from ui.state import init_session_state

NAV_SECTIONS: tuple[str, ...] = (
    "1. Upload your sales file",
    "2. Business overview",
    "3. Problems & good news",
    "4. Why it happened",
    "5. What-if calculator",
    "6. What to do next",
    "7. Summary & questions",
)


def main() -> None:
    st.set_page_config(
        page_title="BusinessPulse Analytics",
        page_icon="📊",
        layout="wide",
    )
    init_session_state()

    with st.sidebar:
        st.title("BusinessPulse Analytics")
        st.caption("Find out what is helping or hurting your profit.")
        section = st.radio("Navigation", options=NAV_SECTIONS, index=0)
        st.divider()
        st.selectbox(
            "Currency",
            options=["PKR", "USD", "EUR", "GBP"],
            index=0,
            key="currency_label",
            help="Display currency label used across KPI cards and charts (does not convert values).",
        )
        st.toggle(
            "Use Gemini AI for summaries",
            value=False,
            key="use_gemini_toggle",
            help="Sends your calculated results (totals, product names, problems), not your order rows, to Google Gemini.",
        )
        a1 = st.session_state.get("agent1_report")
        if a1:
            st.caption(f"Loaded: **{a1.get('file_name')}**")

    if section == NAV_SECTIONS[0]:
        render_upload_and_validation()
    elif section == NAV_SECTIONS[1]:
        render_kpis_and_charts()
    elif section == NAV_SECTIONS[2]:
        render_performance_detection()
    elif section == NAV_SECTIONS[3]:
        render_root_cause_investigation()
    elif section == NAV_SECTIONS[4]:
        render_what_if_simulation()
    elif section == NAV_SECTIONS[5]:
        decisions_store = Path(st.session_state.get("decisions_store_path", DEFAULT_DECISIONS_STORE))
        render_recommendations_and_decisions(decisions_store=decisions_store)
    elif section == NAV_SECTIONS[6]:
        render_ai_explanation()


if __name__ == "__main__":
    main()
