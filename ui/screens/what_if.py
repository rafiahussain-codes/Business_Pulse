"""Screen 5: try a change before making it."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from business_agent import (
    simulate_scenario,
)
from config import DEFAULT_CURRENCY
from ui.components import fmt_money, fmt_pct
from ui.state import require_ready_agent2


def render_what_if_simulation() -> None:
    st.header("What-if calculator")
    if not require_ready_agent2():
        return
    kpi = st.session_state["kpi_result"]
    if not kpi["metadata"].get("cost_available", True):
        st.info("This calculator needs product costs. Add a unit cost column to your file and upload it again.")
        return

    meta = st.session_state["validated_meta"]
    currency = st.session_state.get("currency_label", DEFAULT_CURRENCY)
    scopes: dict[str, str | None] = {"Whole business": None}
    for product in kpi.get("product_kpis", {}).get("by_product", []):
        scopes[f"{product['product_name']} ({product['product_id']})"] = product["product_id"]

    st.write("Change one or more values to see how your past sales would have looked.")
    with st.form("what_if_form"):
        scope = st.selectbox("Apply to", options=list(scopes))
        c1, c2 = st.columns(2)
        price = c1.number_input("Selling price change (%)", -100.0, 500.0, 5.0, 1.0)
        quantity = c1.number_input("Units sold change (%)", -100.0, 500.0, 0.0, 1.0)
        discount = c2.number_input(
            "Discount change (%)", -100.0, 500.0, 0.0, 5.0, help="-50 means every discount is cut in half."
        )
        cost = c2.number_input("Product cost change (%)", -100.0, 500.0, 0.0, 1.0)
        submitted = st.form_submit_button("Calculate")

    if submitted or st.session_state.get("last_simulation") is None:
        st.session_state["last_simulation"] = simulate_scenario(
            st.session_state["validated_df"],
            meta,
            scenario_name=f"What-if: {scope}",
            price_change_pct=float(price),
            discount_change_pct=float(discount),
            quantity_change_pct=float(quantity),
            unit_cost_change_pct=float(cost),
            product_id=scopes[scope],
        )
    sim = st.session_state["last_simulation"]
    if sim.get("status") != "success":
        st.error("; ".join(sim.get("errors", ["The calculation failed."])))
        return

    before, after = sim["original_results"], sim["simulated_results"]
    months = max(1, len(kpi.get("monthly_kpis", [])))
    st.subheader(f"Result for {sim['scenario_name'].removeprefix('What-if: ')}")
    st.caption(f"Monthly average over the {months} month(s) in your file.")
    columns = st.columns(3)
    for column, label, key in ((columns[0], "Revenue", "revenue"), (columns[1], "Gross profit", "gross_profit")):
        difference = (after[key] - before[key]) / months
        column.metric(f"{label} per month", fmt_money(after[key] / months, currency), f"{difference:+,.0f}")
    margins = before["profit_margin_pct"], after["profit_margin_pct"]
    columns[2].metric(
        "Profit margin", fmt_pct(margins[1]), f"{margins[1] - margins[0]:+.1f} points" if None not in margins else None
    )

    used = sim["assumptions"]
    if used["quantity_change_pct"] == 0 and 0 < before["gross_profit"] < after["gross_profit"]:
        room = (1 - before["gross_profit"] / after["gross_profit"]) * 100
        st.info(f"This change pays off only if you lose less than **{room:.1f}%** of units sold because of it.")
    st.caption("This is arithmetic on past sales, not a forecast. It does not guess how customers will react.")
    with st.expander("Technical details"):
        st.dataframe(pd.DataFrame([before, after], index=["Before", "After"]).T, width="stretch")
        for note in sim.get("warnings_and_limitations", []):
            st.markdown(f"- {note}")
