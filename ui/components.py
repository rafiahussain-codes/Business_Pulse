"""Shared colours, number formats, tables and charts."""

from __future__ import annotations

from typing import Any

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

REVENUE_COLOR: str = "#257de0"

PROFIT_COLOR: str = "#00b894"

LOSS_COLOR: str = "#ec4647"


def fmt_currency(value: float | None, currency: str) -> str:
    if value is None:
        return "Not available"
    return f"{currency} {value:,.2f}"


def fmt_pct(value: float | None) -> str:
    if value is None:
        return "Not available"
    return f"{value:.2f}%"


def fmt_money(value: float | None, currency: str) -> str:
    """Whole-number money for reading; exact values stay in the tables."""
    return "Not available" if value is None else f"{currency} {value:,.0f}"


def month_label(month: str) -> str:
    return pd.Timestamp(f"{month}-01").strftime("%b %Y")


def period_label(months: list[str]) -> str:
    first, last = month_label(months[0]), month_label(months[-1])
    return first if first == last else f"{first} to {last}"


def show_table(rows: list[dict[str, Any]], columns: dict[str, str]) -> None:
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


def show_chart(fig: go.Figure, height: int = 340) -> None:
    fig.update_layout(
        height=height,
        margin={"l": 10, "r": 10, "t": 50, "b": 10},
        legend={"orientation": "h", "y": 1.08, "x": 0},
        hoverlabel={"namelength": -1},
        bargap=0.35,
    )
    fig.update_yaxes(gridcolor="rgba(128,128,128,0.18)", zerolinecolor="rgba(128,128,128,0.5)")
    st.plotly_chart(fig, width="stretch")
