"""BusinessPulse Analytics — Streamlit Dashboard Frontend.

Connects CSV upload, Agent 1 (Data Validation & Cleaning), Agent 2 (Modules
01–07), and guarded Gemini AI Explanations without duplicating any backend
calculations or business rules.

Run:
    streamlit run app.py
"""

from __future__ import annotations

import hashlib
import tempfile
import uuid
from pathlib import Path
from typing import Any

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from business_agent import (
    DEFAULT_DECISIONS_STORE,
    answer_business_question,
    approve_and_save_decision,
    calculate_kpis,
    detect_performance_issues,
    evaluate_all_decisions,
    generate_business_explanation,
    generate_recommendations,
    investigate_root_causes,
    load_decisions,
    load_validated_inputs,
    simulate_scenario,
)
from config import DEFAULT_CURRENCY, DEFAULT_REPORTS_DIR
from data_agent.agent import run_data_agent

REVENUE_COLOR: str = "#257de0"
PROFIT_COLOR: str = "#00b894"
LOSS_COLOR: str = "#ec4647"


def _fmt_currency(value: float | None, currency: str) -> str:
    if value is None:
        return "Not available"
    return f"{currency} {value:,.2f}"


def _fmt_pct(value: float | None) -> str:
    if value is None:
        return "Not available"
    return f"{value:.2f}%"


NAV_SECTIONS: tuple[str, ...] = (
    "1. Upload your sales file",
    "2. Business overview",
    "3. Problems & good news",
    "4. Why it happened",
    "5. What-if calculator",
    "6. What to do next",
    "7. Summary & questions",
)


def _init_session_state() -> None:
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


def _process_uploaded_bytes(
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

        detection_report = detect_performance_issues(
            kpi_result,
            validated_df=df,
            currency=st.session_state.get("currency_label", DEFAULT_CURRENCY),
            generate_charts=False,
        )
        investigation_report = investigate_root_causes(
            df,
            kpi_result,
            detection_report,
            generate_charts=False,
        )
        recommendation_report = generate_recommendations(
            df,
            meta,
            kpi_result,
            detection_report,
            investigation_report,
            use_llm=False,
        )
        decision_evaluation = evaluate_all_decisions(
            kpi_result,
            store_path=decisions_store,
            future_validated_df=df,
            future_metadata=meta,
        )
        ai_explanation = generate_business_explanation(
            kpi_result=kpi_result,
            detection_report=detection_report,
            investigation_report=investigation_report,
            recommendation_report=recommendation_report,
            decision_evaluation_report=decision_evaluation,
            use_llm=use_gemini,
        )

        st.session_state["validated_df"] = df
        st.session_state["validated_meta"] = meta
        st.session_state["kpi_result"] = kpi_result
        st.session_state["detection_report"] = detection_report
        st.session_state["investigation_report"] = investigation_report
        st.session_state["recommendation_report"] = recommendation_report
        st.session_state["decision_evaluation"] = decision_evaluation
        st.session_state["ai_explanation"] = ai_explanation
    except Exception as exc:
        st.session_state["pipeline_error"] = f"Unexpected Agent 2 error: {exc}"


def _require_ready_agent2() -> bool:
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


def _money(value: float | None, currency: str) -> str:
    """Whole-number money for reading; exact values stay in the tables."""
    return "Not available" if value is None else f"{currency} {value:,.0f}"


def _month_label(month: str) -> str:
    return pd.Timestamp(f"{month}-01").strftime("%b %Y")


def _period_label(months: list[str]) -> str:
    first, last = _month_label(months[0]), _month_label(months[-1])
    return first if first == last else f"{first} to {last}"


def _show_table(rows: list[dict[str, Any]], columns: dict[str, str]) -> None:
    """Show only the named columns, under plain-language headings."""
    df = pd.DataFrame(rows)
    chosen: dict[str, str] = {}
    for column, label in columns.items():
        if column in df.columns and label not in chosen.values():
            chosen[column] = label
    df = df[list(chosen)].rename(columns=chosen)
    formats = {
        name: st.column_config.NumberColumn(format="localized")
        for name in df.columns
        if pd.api.types.is_numeric_dtype(df[name])
    }
    st.dataframe(df, width="stretch", hide_index=True, column_config=formats)


def _show_chart(fig: go.Figure, height: int = 340) -> None:
    fig.update_layout(
        height=height,
        margin={"l": 10, "r": 10, "t": 50, "b": 10},
        legend={"orientation": "h", "y": 1.08, "x": 0},
        hoverlabel={"namelength": -1},
        bargap=0.35,
    )
    fig.update_yaxes(gridcolor="rgba(128,128,128,0.18)", zerolinecolor="rgba(128,128,128,0.5)")
    st.plotly_chart(fig, width="stretch")


def _render_upload_and_validation() -> None:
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
                _process_uploaded_bytes(uploaded.name, raw_bytes, use_gemini=use_gemini, decisions_store=decisions_store)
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
                _process_uploaded_bytes(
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
        f"Monthly average for {_period_label(recent['recent_months'])}, compared with "
        f"{recent['basis_label']} ({_period_label(recent['baseline_months'])})."
    )

    def change(key: str) -> str | None:
        if now[key] is None or not before[key] or before[key] <= 0:
            return None
        return f"{(now[key] / before[key] - 1) * 100:+.1f}%"

    c1, c2, c3 = st.columns(3)
    c1.metric("Revenue per month", _money(now["net_revenue_per_month"], currency), change("net_revenue_per_month"))
    c2.metric("Gross profit per month", _money(now["gross_profit_per_month"], currency), change("gross_profit_per_month"))
    has_margin = now["profit_margin_pct"] is not None and before["profit_margin_pct"] is not None
    c3.metric(
        "Profit margin",
        _fmt_pct(now["profit_margin_pct"]),
        f"{now['profit_margin_pct'] - before['profit_margin_pct']:+.1f} points" if has_margin else None,
    )


def _render_kpis_and_charts() -> None:
    st.header("Business overview")
    if not _require_ready_agent2():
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
    r1[0].metric("Revenue", _money(o["net_revenue"], currency), help="What customers paid after discounts.")
    r1[1].metric(
        "Gross profit",
        _money(o["gross_profit"], currency),
        help="Revenue minus product cost. Delivery, advertising, payment fees and rent are not in your file, so they are not deducted.",
    )
    r1[2].metric("Profit margin", _fmt_pct(o["profit_margin_pct"]), help="Gross profit out of every 100 of revenue.")
    r2 = st.columns(3)
    r2[0].metric("Orders", f"{o['total_orders']:,}")
    r2[1].metric("Units sold", f"{o['total_units_sold']:,}")
    r2[2].metric("Average order", _money(o["average_order_value"], currency))
    if cost_available:
        st.caption("Gross profit does not include delivery, advertising, payment fees or other running costs.")

    with st.expander("How these numbers are calculated"):
        lines = [
            f"- Sales before discounts: **{_fmt_currency(o['gross_sales'], currency)}** (quantity x unit price)",
            f"- Discounts: **{_fmt_currency(o['total_discounts'], currency)}**",
            f"- Revenue: **{_fmt_currency(o['net_revenue'], currency)}** "
            + ("(your file's revenue column, which matches price x quantity - discount)"
               if meta.get("net_revenue_source") == "revenue_column" else "(quantity x unit price - discount)"),
            f"- Product cost: **{_fmt_currency(o['total_cost'], currency)}** (quantity x unit cost)",
            f"- Gross profit: **{_fmt_currency(o['gross_profit'], currency)}** (revenue - product cost)",
            f"- Rows counted: **{meta['row_summary']['included_rows']:,}** delivered, out of {meta['row_summary']['total_rows']:,}",
        ]
        rounding = o["gross_sales"] - o["total_discounts"] - o["net_revenue"]
        if abs(rounding) >= 0.01:
            lines.append(f"- Your file rounds each line's revenue, which adds up to a {abs(rounding):,.2f} difference.")
        st.markdown("\n".join(lines))

    monthly = kpi.get("monthly_kpis", [])
    if monthly:
        m_df = pd.DataFrame(monthly)
        labels = [_month_label(m) for m in m_df["month"]]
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
        _show_chart(fig)
        if cost_available:
            fig = go.Figure()
            fig.add_scatter(
                x=labels, y=m_df["profit_margin_pct"], mode="lines+markers", name="Margin",
                line={"color": REVENUE_COLOR, "width": 2}, marker={"size": 8}, hovertemplate="%{y:.1f}%<extra></extra>",
            )
            fig.update_layout(title="Profit margin by month (%)", hovermode="x unified", showlegend=False)
            fig.update_yaxes(rangemode="tozero", ticksuffix="%")
            _show_chart(fig, 280)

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
        _show_chart(fig, 60 + 34 * len(top) + 40)

    tabs = st.tabs(["Products", "Categories", "Channels", "Months", "Order status"])
    with tabs[0]:
        _show_table(products, PRODUCT_COLUMNS)
    with tabs[1]:
        _show_table(kpi.get("category_kpis", []), PRODUCT_COLUMNS)
    with tabs[2]:
        if kpi.get("channel_kpis"):
            _show_table(kpi["channel_kpis"], PRODUCT_COLUMNS)
        else:
            st.info("Your file has no sales channel column.")
    with tabs[3]:
        _show_table(monthly, PRODUCT_COLUMNS)
    with tabs[4]:
        _show_table(
            kpi.get("status_breakdown", []),
            {"status": "Status", "orders": "Orders", "units": "Units", "value": "Value", "share_of_rows_pct": "Share of rows %"},
        )


SEVERITY_LABELS: dict[str, tuple[str, str]] = {
    "Critical": ("Urgent", "red"),
    "Warning": ("Needs attention", "orange"),
    "Informational": ("Good to know", "gray"),
}


def _where(issue: dict[str, Any]) -> str:
    entity = str(issue.get("affected_entity") or "")
    return "" if issue.get("business_area") == "overall" else entity


def _render_performance_detection() -> None:
    st.header("Problems & good news")
    if not _require_ready_agent2():
        return

    det = st.session_state["detection_report"]
    currency = st.session_state.get("currency_label", DEFAULT_CURRENCY)
    issues = det.get("issues", [])
    active = [i for i in issues if i["severity"] in ("Critical", "Warning")]
    minor = [i for i in issues if i["severity"] == "Informational" and not i.get("is_past")]
    past = [i for i in issues if i.get("is_past")]

    urgent = sum(i["severity"] == "Critical" for i in active)
    if urgent:
        st.error(f"{urgent} urgent and {len(active) - urgent} other problem(s) need your attention.")
    elif active:
        st.warning(f"{len(active)} problem(s) need your attention. None are urgent.")
    else:
        st.success("No significant problems found.")
    if active:
        st.caption("Problems can overlap: the same lost profit may appear under more than one, so do not add the amounts together.")

    for issue in active:
        label, color = SEVERITY_LABELS[issue["severity"]]
        with st.container(border=True):
            place = f": {_where(issue)}" if _where(issue) else ""
            st.markdown(f"**{issue['issue_name']}{place}** :{color}-badge[{label}]")
            st.write(issue["explanation"])
            if issue.get("money_impact_per_month") and "each month" not in issue["explanation"]:
                st.caption(f"Size: about {_money(issue['money_impact_per_month'], currency)} a month.")

    st.subheader("Good news")
    good_news = det.get("good_news", [])
    for item in good_news:
        st.markdown(f"- **{item.get('indicator')}:** {item.get('detail')}")
    if not good_news:
        st.write("Nothing stands out yet.")

    columns = {
        "issue_name": "What",
        "affected_entity": "Where or when",
        "money_impact_per_month": f"Size per month ({currency})",
        "explanation": "Details",
    }
    if minor:
        with st.expander(f"Smaller points ({len(minor)})"):
            _show_table(minor, columns)
    if past:
        with st.expander(f"Earlier months with a dip ({len(past)})"):
            st.caption("Kept for reference. These are more than three months old and may be seasonal.")
            _show_table(past, columns)
    with st.expander("Technical details"):
        st.markdown("Every check, its rule and the values compared.")
        if issues:
            st.dataframe(
                pd.DataFrame(issues)[
                    ["issue_id", "severity", "issue_name", "affected_entity", "current_value", "previous_value", "detection_rule"]
                ],
                width="stretch",
                hide_index=True,
            )
        for skipped in det.get("skipped_checks", []):
            st.markdown(f"- Skipped: {skipped.get('reason') if isinstance(skipped, dict) else skipped}")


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
        f"Your margin went from **{before:.1f}%** ({_period_label(recent['baseline_months'])}) to "
        f"**{now:.1f}%** ({_period_label(recent['recent_months'])}). The bars add up to that change."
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
    _show_chart(fig, 260)
    with st.expander("How this is calculated"):
        st.write(
            "Using the products sold recently, earlier values are replaced with current ones in this order: product mix, "
            "price, discount, cost. Each step's change in margin is that factor's effect. A different order would "
            "shift the split slightly, but the total stays the same."
        )


def _render_root_cause_investigation() -> None:
    st.header("Why it happened")
    if not _require_ready_agent2():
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
        place = _where(issues.get(inv["issue_id"], {}))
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
                _show_table(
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


def _render_what_if_simulation() -> None:
    st.header("What-if calculator")
    if not _require_ready_agent2():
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
        column.metric(f"{label} per month", _money(after[key] / months, currency), f"{difference:+,.0f}")
    margins = before["profit_margin_pct"], after["profit_margin_pct"]
    columns[2].metric(
        "Profit margin", _fmt_pct(margins[1]), f"{margins[1] - margins[0]:+.1f} points" if None not in margins else None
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
    _show_table(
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


def _render_recommendations_and_decisions(decisions_store: Path = DEFAULT_DECISIONS_STORE) -> None:
    st.header("What to do next")
    if not _require_ready_agent2():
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
                st.markdown(f"Could be worth up to **{_money(impact, currency)}** in profit per month.")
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


def _render_ai_explanation() -> None:
    st.header("Summary & questions")
    if not _require_ready_agent2():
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


def main() -> None:
    st.set_page_config(
        page_title="BusinessPulse Analytics",
        page_icon="📊",
        layout="wide",
    )
    _init_session_state()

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
        _render_upload_and_validation()
    elif section == NAV_SECTIONS[1]:
        _render_kpis_and_charts()
    elif section == NAV_SECTIONS[2]:
        _render_performance_detection()
    elif section == NAV_SECTIONS[3]:
        _render_root_cause_investigation()
    elif section == NAV_SECTIONS[4]:
        _render_what_if_simulation()
    elif section == NAV_SECTIONS[5]:
        decisions_store = Path(st.session_state.get("decisions_store_path", DEFAULT_DECISIONS_STORE))
        _render_recommendations_and_decisions(decisions_store=decisions_store)
    elif section == NAV_SECTIONS[6]:
        _render_ai_explanation()


if __name__ == "__main__":
    main()
