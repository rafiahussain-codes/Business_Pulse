"""Screen 3: detected problems and good news."""

from __future__ import annotations

from typing import Any

import pandas as pd
import streamlit as st

from config import DEFAULT_CURRENCY
from ui.components import fmt_money, show_table
from ui.state import require_ready_agent2

SEVERITY_LABELS: dict[str, tuple[str, str]] = {
    "Critical": ("Urgent", "red"),
    "Warning": ("Needs attention", "orange"),
    "Informational": ("Good to know", "gray"),
}


def where(issue: dict[str, Any]) -> str:
    entity = str(issue.get("affected_entity") or "")
    return "" if issue.get("business_area") == "overall" else entity


def render_performance_detection() -> None:
    st.header("Problems & good news")
    if not require_ready_agent2():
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
            place = f": {where(issue)}" if where(issue) else ""
            st.markdown(f"**{issue['issue_name']}{place}** :{color}-badge[{label}]")
            st.write(issue["explanation"])
            if issue.get("money_impact_per_month") and "each month" not in issue["explanation"]:
                st.caption(f"Size: about {fmt_money(issue['money_impact_per_month'], currency)} a month.")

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
            show_table(minor, columns)
    if past:
        with st.expander(f"Earlier months with a dip ({len(past)})"):
            st.caption("Kept for reference. These are more than three months old and may be seasonal.")
            show_table(past, columns)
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
