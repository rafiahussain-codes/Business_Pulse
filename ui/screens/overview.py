"""Screen 2: key figures, recent change and charts."""

from __future__ import annotations

from typing import Any

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from config import DEFAULT_CURRENCY
from ui.components import (
    PROFIT_COLOR,
    REVENUE_COLOR,
    fmt_currency,
    fmt_money,
    fmt_pct,
    month_label,
    period_label,
    show_chart,
    show_table,
)
from ui.state import require_ready_agent2

PRODUCT_COLUMNS: dict[str, str] = {
    "product_name": "Product",
    "category": "Category",
    "channel": "Channel",
    "month": "Month",
    "net_revenue": "Revenue",
    "gross_profit": "Profit",
    "profit_margin_pct": "Margin %",
    "units_sold": "Units",
    "delivered_orders": "Orders",
    "orders": "Orders",
    "total_orders": "Orders",
    "return_rate_pct": "Return rate %",
}


def _render_recent_comparison(recent: dict[str, Any] | None, currency: str) -> None:
    if not recent:
        st.info("There is not enough history yet to compare recent months with earlier ones.")
        return
    now, before = recent["recent"], recent["baseline"]
    st.subheader("How you are doing now")
    st.caption(
        f"Monthly average for {period_label(recent['recent_months'])}, compared with "
        f"{recent['basis_label']} ({period_label(recent['baseline_months'])})."
    )

    def change(key: str) -> str | None:
        if now[key] is None or not before[key] or before[key] <= 0:
            return None
        return f"{(now[key] / before[key] - 1) * 100:+.1f}%"

    c1, c2, c3 = st.columns(3)
    c1.metric("Revenue per month", fmt_money(now["net_revenue_per_month"], currency), change("net_revenue_per_month"))
    c2.metric("Gross profit per month", fmt_money(now["gross_profit_per_month"], currency), change("gross_profit_per_month"))
    has_margin = now["profit_margin_pct"] is not None and before["profit_margin_pct"] is not None
    c3.metric(
        "Profit margin",
        fmt_pct(now["profit_margin_pct"]),
        f"{now['profit_margin_pct'] - before['profit_margin_pct']:+.1f} points" if has_margin else None,
    )


def render_kpis_and_charts() -> None:
    st.header("Business overview")
    if not require_ready_agent2():
        return

    kpi = st.session_state["kpi_result"]
    o, meta = kpi["overall_kpis"], kpi["metadata"]
    period = meta["reporting_period"]
    currency = st.session_state.get("currency_label", DEFAULT_CURRENCY)
    cost_available = meta.get("cost_available", True)

    _render_recent_comparison(st.session_state["detection_report"].get("recent_performance"), currency)

    st.subheader("Whole period")
    st.caption(f"{period['start_date']} to {period['end_date']}. Delivered orders only, unless stated otherwise.")
    r1 = st.columns(3)
    r1[0].metric("Revenue", fmt_money(o["net_revenue"], currency), help="What customers paid after discounts.")
    r1[1].metric(
        "Gross profit",
        fmt_money(o["gross_profit"], currency),
        help="Revenue minus product cost. Delivery, advertising, payment fees and rent are not in your file, so they are not deducted.",
    )
    r1[2].metric("Profit margin", fmt_pct(o["profit_margin_pct"]), help="Gross profit out of every 100 of revenue.")
    r2 = st.columns(3)
    r2[0].metric("Orders", f"{o['total_orders']:,}")
    r2[1].metric("Units sold", f"{o['total_units_sold']:,}")
    r2[2].metric("Average order", fmt_money(o["average_order_value"], currency))
    if cost_available:
        st.caption("Gross profit does not include delivery, advertising, payment fees or other running costs.")

    with st.expander("How these numbers are calculated"):
        lines = [
            f"- Sales before discounts: **{fmt_currency(o['gross_sales'], currency)}** (quantity x unit price)",
            f"- Discounts: **{fmt_currency(o['total_discounts'], currency)}**",
            f"- Revenue: **{fmt_currency(o['net_revenue'], currency)}** "
            + ("(your file's revenue column, which matches price x quantity - discount)"
               if meta.get("net_revenue_source") == "revenue_column" else "(quantity x unit price - discount)"),
            f"- Product cost: **{fmt_currency(o['total_cost'], currency)}** (quantity x unit cost)",
            f"- Gross profit: **{fmt_currency(o['gross_profit'], currency)}** (revenue - product cost)",
            f"- Rows counted: **{meta['row_summary']['included_rows']:,}** delivered, out of {meta['row_summary']['total_rows']:,}",
        ]
        rounding = o["gross_sales"] - o["total_discounts"] - o["net_revenue"]
        if abs(rounding) >= 0.01:
            lines.append(f"- Your file rounds each line's revenue, which adds up to a {abs(rounding):,.2f} difference.")
        st.markdown("\n".join(lines))

    monthly = kpi.get("monthly_kpis", [])
    if monthly:
        m_df = pd.DataFrame(monthly)
        labels = [month_label(m) for m in m_df["month"]]
        fig = go.Figure()
        fig.add_scatter(
            x=labels, y=m_df["net_revenue"], name="Revenue", mode="lines+markers",
            line={"color": REVENUE_COLOR, "width": 2}, marker={"size": 8}, hovertemplate="%{y:,.0f}",
        )
        if cost_available:
            fig.add_scatter(
                x=labels, y=m_df["gross_profit"], name="Gross profit", mode="lines+markers",
                line={"color": PROFIT_COLOR, "width": 2}, marker={"size": 8}, hovertemplate="%{y:,.0f}",
            )
        fig.update_layout(title=f"Revenue and gross profit by month ({currency})", hovermode="x unified")
        fig.update_yaxes(rangemode="tozero")
        show_chart(fig)
        if cost_available:
            fig = go.Figure()
            fig.add_scatter(
                x=labels, y=m_df["profit_margin_pct"], mode="lines+markers", name="Margin",
                line={"color": REVENUE_COLOR, "width": 2}, marker={"size": 8}, hovertemplate="%{y:.1f}%<extra></extra>",
            )
            fig.update_layout(title="Profit margin by month (%)", hovermode="x unified", showlegend=False)
            fig.update_yaxes(rangemode="tozero", ticksuffix="%")
            show_chart(fig, 280)

    products = kpi.get("product_kpis", {}).get("by_product", [])
    if products:
        metric = "gross_profit" if cost_available else "net_revenue"
        top = pd.DataFrame(products).nlargest(10, metric).iloc[::-1]
        fig = go.Figure(
            go.Bar(
                x=top[metric], y=top["product_name"], orientation="h", marker={"color": REVENUE_COLOR, "cornerradius": 4},
                text=[f"{v:,.0f}" for v in top[metric]], textposition="outside", cliponaxis=False,
                hovertemplate="%{y}: %{x:,.0f}<extra></extra>",
            )
        )
        name = "gross profit" if cost_available else "revenue"
        fig.update_layout(title=f"Products that bring the most {name} ({currency})")
        fig.update_xaxes(showticklabels=False, showgrid=False)
        show_chart(fig, 60 + 34 * len(top) + 40)

    tabs = st.tabs(["Products", "Categories", "Channels", "Months", "Order status"])
    with tabs[0]:
        show_table(products, PRODUCT_COLUMNS)
    with tabs[1]:
        show_table(kpi.get("category_kpis", []), PRODUCT_COLUMNS)
    with tabs[2]:
        if kpi.get("channel_kpis"):
            show_table(kpi["channel_kpis"], PRODUCT_COLUMNS)
        else:
            st.info("Your file has no sales channel column.")
    with tabs[3]:
        show_table(monthly, PRODUCT_COLUMNS)
    with tabs[4]:
        show_table(
            kpi.get("status_breakdown", []),
            {"status": "Status", "orders": "Orders", "units": "Units", "value": "Value", "share_of_rows_pct": "Share of rows %"},
        )
