"""Screen 1: upload a sales file and see how it was read."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pandas as pd
import streamlit as st

from business_agent import (
    DEFAULT_DECISIONS_STORE,
)
from ui.state import process_uploaded_bytes


def render_upload_and_validation() -> None:
    st.header("Upload your sales file")
    st.caption("A CSV export of your orders, with one row per product sold. 6 to 36 months of history, up to 5,000 rows.")

    uploaded = st.file_uploader("Sales file (CSV)", type=["csv"])
    with st.expander("Which columns do I need?"):
        st.markdown(
            "**Needed:** order number, order date, product ID or SKU, product name, quantity, unit price.\n\n"
            "**Needed to see profit:** unit cost (what you pay for one item).\n\n"
            "**Recommended:** discount, order status, category, sales channel.\n\n"
            "Common names such as `SKU`, `Qty` or `Selling Price` are recognised automatically."
        )

    use_gemini = st.session_state.get("use_gemini_toggle", False)
    decisions_store = Path(st.session_state.get("decisions_store_path", DEFAULT_DECISIONS_STORE))

    if uploaded is not None:
        raw_bytes = uploaded.getvalue()
        file_hash = hashlib.sha256(raw_bytes).hexdigest()
        if st.session_state.get("file_hash") != file_hash:
            st.session_state["file_hash"] = file_hash
            st.session_state["raw_bytes"] = raw_bytes
            with st.spinner("Checking and analysing your file..."):
                process_uploaded_bytes(uploaded.name, raw_bytes, use_gemini=use_gemini, decisions_store=decisions_store)
            st.session_state["last_use_gemini"] = use_gemini

    a1 = st.session_state.get("agent1_report")
    if a1 is None:
        st.info("No file uploaded yet.")
        return

    readiness = str(a1.get("analysis_readiness", "blocked")).lower()
    pipeline_error = st.session_state.get("pipeline_error")
    has_results = st.session_state.get("kpi_result") is not None
    if pipeline_error:
        st.error(pipeline_error)
    elif has_results and readiness == "ready":
        st.success(f"**{a1['file_name']}** is ready. Open **2. Business overview** to see your results.")
    elif has_results:
        st.warning(
            f"**{a1['file_name']}** can show sales, but not profit, because product costs are missing or incomplete."
        )
    else:
        st.error(f"**{a1['file_name']}** cannot be analysed yet. Fix the points below and upload it again.")

    if a1.get("can_exclude_faulty_rows"):
        count = a1["faulty_row_count"]
        share = count / a1["original_rows"] * 100
        st.info(f"{count:,} of {a1['original_rows']:,} rows ({share:.1f}%) have missing or invalid values.")
        if st.button(f"Continue without these {count:,} rows"):
            with st.spinner("Analysing the remaining rows..."):
                process_uploaded_bytes(
                    a1["file_name"],
                    st.session_state["raw_bytes"],
                    use_gemini=use_gemini,
                    decisions_store=decisions_store,
                    exclude_faulty_rows=True,
                )
            st.rerun()

    if a1.get("correction_instructions"):
        st.subheader("What to fix")
        for instruction in a1["correction_instructions"]:
            st.markdown(f"- {instruction}")

    if a1.get("warnings"):
        st.subheader("How your file was read")
        for warning in a1["warnings"]:
            st.markdown(f"- {warning}")

    c1, c2, c3 = st.columns(3)
    c1.metric("Rows in file", f"{a1.get('original_rows', 0):,}")
    c2.metric("Repeated rows removed", f"{a1.get('duplicate_rows_removed', 0):,}")
    c3.metric("Rows left out", f"{a1.get('excluded_row_count', 0):,}")
    if a1.get("earliest_date"):
        st.caption(f"Orders from {a1['earliest_date']} to {a1['latest_date']} ({a1['history_months']} months).")

    with st.expander("Technical details"):
        discount = a1.get("discount_metadata", {})
        st.markdown(
            f"- Readiness: `{readiness}`\n"
            f"- Allowed analyses: {', '.join(a1.get('allowed_analyses', [])) or 'none'}\n"
            f"- Discount read as: `{discount.get('unit')}` from `{discount.get('source_column')}`\n"
            f"- Extra columns kept: {', '.join(a1.get('extra_columns', [])) or 'none'}"
        )
        if a1.get("mapping_report"):
            st.markdown("**Column matching**")
            st.dataframe(pd.DataFrame(a1["mapping_report"]), width="stretch", hide_index=True)
        if a1.get("invalid_values"):
            st.markdown("**Invalid values**")
            st.dataframe(pd.DataFrame(a1["invalid_values"]).astype(str), width="stretch", hide_index=True)
        if a1.get("cleaning_log"):
            st.markdown("**Cleaning log**")
            st.text("\n".join(a1["cleaning_log"]))
