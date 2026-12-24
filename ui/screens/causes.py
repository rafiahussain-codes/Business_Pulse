"""Screen 4: why results changed."""

from __future__ import annotations

from typing import Any

import plotly.graph_objects as go
import streamlit as st

from ui.components import (
    LOSS_COLOR,
    REVENUE_COLOR,
    period_label,
    show_chart,
    show_table,
)
from ui.screens.problems import where
from ui.state import require_ready_agent2

DRIVER_NAMES: dict[str, str] = {
    "product_mix": "Which products sold",
    "selling_price": "Selling prices",
    "discounts": "Discounts",
    "unit_cost": "Product costs",
}


def _render_margin_drivers(recent: dict[str, Any] | None) -> None:
    if not recent or not recent.get("margin_drivers"):
        return
    before, now = recent["baseline"]["profit_margin_pct"], recent["recent"]["profit_margin_pct"]
    if before is None or now is None:
        return
    st.subheader("What changed your profit margin")
    st.write(
        f"Your margin went from **{before:.1f}%** ({period_label(recent['baseline_months'])}) to "
        f"**{now:.1f}%** ({period_label(recent['recent_months'])}). The bars add up to that change."
    )
    drivers = recent["margin_drivers"][::-1]
    values = [d["margin_effect_points"] for d in drivers]
    fig = go.Figure(
        go.Bar(
            x=values, y=[DRIVER_NAMES[d["driver"]] for d in drivers], orientation="h",
            marker={"color": [LOSS_COLOR if v < 0 else REVENUE_COLOR for v in values], "cornerradius": 4},
            text=[f"{v:+.1f}" for v in values], textposition="outside", cliponaxis=False,
            hovertemplate="%{y}: %{x:+.2f} points<extra></extra>",
        )
    )
    fig.update_layout(title="Effect on margin (percentage points)")
    fig.update_xaxes(showticklabels=False, showgrid=False, zeroline=True, zerolinecolor="rgba(128,128,128,0.5)")
    span = max(1.0, max(abs(v) for v in values)) * 1.25
    fig.update_xaxes(range=[-span, span])
    show_chart(fig, 260)
    with st.expander("How this is calculated"):
        st.write(
            "Using the products sold recently, earlier values are replaced with current ones in this order: product mix, "
            "price, discount, cost. Each step's change in margin is that factor's effect. A different order would "
            "shift the split slightly, but the total stays the same."
        )


def render_root_cause_investigation() -> None:
    st.header("Why it happened")
    if not require_ready_agent2():
        return

    _render_margin_drivers(st.session_state["detection_report"].get("recent_performance"))

    # The chart above already explains each margin driver.
    drivers = {i["issue_id"] for i in st.session_state["detection_report"]["issues"] if i.get("driver")}
    investigations = [
        i for i in st.session_state["investigation_report"].get("investigations", []) if i["issue_id"] not in drivers
    ]
    st.subheader("Each problem in detail")
    if not investigations:
        st.success("There are no significant problems to explain.")
        return
    issues = {i["issue_id"]: i for i in st.session_state["detection_report"]["issues"]}
    for inv in investigations:
        place = where(issues.get(inv["issue_id"], {}))
        with st.expander(f"{inv['original_detected_problem']}{': ' + place if place else ''}"):
            st.markdown("**Likely reasons**")
            for factor in inv["possible_contributing_factors"]:
                st.markdown(
                    "- The sales file does not contain enough information to say why."
                    if factor.startswith("Insufficient data") else f"- {factor}"
                )
            if inv.get("evidence"):
                st.markdown("**What the data shows**")
                for line in inv["evidence"]:
                    st.markdown(f"- {line}")
            if inv.get("main_contributing_products"):
                st.markdown("**Products involved**")
                show_table(
                    inv["main_contributing_products"],
                    {
                        "product_name": "Product",
                        "previous": "Before",
                        "previous_value": "Before",
                        "current": "Now",
                        "current_value": "Now",
                        "delta": "Change",
                        "net_revenue": "Revenue",
                        "gross_profit": "Profit",
                        "profit_margin_pct": "Margin %",
                        "discount_rate_pct": "Discount %",
                    },
                )
            st.caption(f"Confidence: {inv['confidence_level']}. " + " ".join(inv["missing_information_or_limitations"]))
