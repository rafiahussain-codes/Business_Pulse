"""Draws the root-cause charts as PNG files."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")  # Draw to files without a screen; must run before pyplot is imported
import matplotlib.pyplot as plt
import numpy as np

from business_agent.investigation.sql_metrics import (
    sql_segment_contributions,
    sql_static_segment_breakdown,
)
from business_agent.safe_math import safe_pct_change
from config import DEFAULT_VISUALIZATIONS_DIR


def generate_investigation_charts(
    conn: sqlite3.Connection,
    investigations: list[dict[str, Any]],
    available_months: list[str],
    output_dir: str | Path = DEFAULT_VISUALIZATIONS_DIR,
    *,
    file_prefix: str = "",
) -> dict[str, str]:
    """Generate factual investigation PNG charts in reports/visualizations/."""
    out_path = Path(output_dir)
    out_path.mkdir(parents=True, exist_ok=True)
    prefix = f"{file_prefix}_" if file_prefix else ""
    saved: dict[str, str] = {}

    # 1. Product contribution to revenue change (latest vs previous month if >= 2 months)
    if len(available_months) >= 2:
        prev_m, curr_m = available_months[-2], available_months[-1]
        prod_rev = sql_segment_contributions(
            conn, prev_m, curr_m, level="product", metric="net_revenue", top_n=10
        )
        if prod_rev:
            labels = [f"{p['product_id']} - {p['product_name'][:16]}" for p in prod_rev]
            deltas = [p["delta"] for p in prod_rev]
            colors = ["#d62728" if d < 0 else "#2ca02c" for d in deltas]
            y = np.arange(len(labels))
            fig, ax = plt.subplots(figsize=(10, max(4.2, len(labels) * 0.42)))
            ax.barh(y, deltas, color=colors)
            ax.axvline(0, color="#333333", linewidth=0.9)
            ax.set_yticks(y)
            ax.set_yticklabels(labels)
            ax.invert_yaxis()
            ax.set_title(f"Product Contribution to Revenue Change ({prev_m} -> {curr_m})")
            ax.set_xlabel("Net Revenue Delta")
            ax.grid(True, axis="x", linestyle="--", alpha=0.4)
            fig.tight_layout()
            p1 = out_path / f"{prefix}rc_product_contribution_revenue.png"
            fig.savefig(p1, dpi=140)
            plt.close(fig)
            saved["product_contribution_revenue"] = str(p1)

        # 2. Category contribution to profit change
        cat_prof = sql_segment_contributions(
            conn, prev_m, curr_m, level="category", metric="gross_profit", top_n=10
        )
        if cat_prof:
            labels = [c["category"] for c in cat_prof]
            deltas = [c["delta"] for c in cat_prof]
            colors = ["#d62728" if d < 0 else "#2ca02c" for d in deltas]
            x = np.arange(len(labels))
            fig, ax = plt.subplots(figsize=(9, 4.8))
            ax.bar(x, deltas, color=colors)
            ax.axhline(0, color="#333333", linewidth=0.9)
            ax.set_xticks(x)
            ax.set_xticklabels(labels, rotation=25, ha="right")
            ax.set_title(f"Category Contribution to Profit Change ({prev_m} -> {curr_m})")
            ax.set_ylabel("Gross Profit Delta")
            ax.grid(True, axis="y", linestyle="--", alpha=0.4)
            fig.tight_layout()
            p2 = out_path / f"{prefix}rc_category_contribution_profit.png"
            fig.savefig(p2, dpi=140)
            plt.close(fig)
            saved["category_contribution_profit"] = str(p2)

        # 3. Quantity vs Revenue % changes by product
        if prod_rev:
            labels = [f"{p['product_id']}" for p in prod_rev]
            qty_pcts = [safe_pct_change(p["current_units"], p["previous_units"]) or 0.0 for p in prod_rev]
            rev_pcts = [p["percentage_change"] or 0.0 for p in prod_rev]
            x = np.arange(len(labels))
            w = 0.36
            fig, ax = plt.subplots(figsize=(10, 4.8))
            ax.bar(x - w / 2, qty_pcts, width=w, color="#1f77b4", label="Quantity % Change")
            ax.bar(x + w / 2, rev_pcts, width=w, color="#ff7f0e", label="Revenue % Change")
            ax.axhline(0, color="#333333", linewidth=0.9)
            ax.set_xticks(x)
            ax.set_xticklabels(labels, rotation=25, ha="right")
            ax.set_title(f"Quantity vs Net Revenue % Change ({prev_m} -> {curr_m})")
            ax.set_ylabel("% Change")
            ax.grid(True, axis="y", linestyle="--", alpha=0.4)
            ax.legend()
            fig.tight_layout()
            p3 = out_path / f"{prefix}rc_quantity_vs_revenue_changes.png"
            fig.savefig(p3, dpi=140)
            plt.close(fig)
            saved["quantity_vs_revenue_changes"] = str(p3)

    # 4. Discount rate vs Profit margin comparison across products
    static_prods = sql_static_segment_breakdown(
        conn, level="product", sort_by="gross_profit", ascending=True, top_n=12
    )
    if static_prods:
        valid = [p for p in static_prods if p["discount_rate_pct"] is not None and p["profit_margin_pct"] is not None]
        if valid:
            disc_rates = [p["discount_rate_pct"] for p in valid]
            margins = [p["profit_margin_pct"] for p in valid]
            fig, ax = plt.subplots(figsize=(9, 5))
            ax.scatter(disc_rates, margins, s=80, color="#1f77b4", alpha=0.85, edgecolors="#222222")
            for p in valid:
                ax.annotate(
                    p["product_id"],
                    (p["discount_rate_pct"], p["profit_margin_pct"]),
                    textcoords="offset points",
                    xytext=(5, 4),
                    fontsize=8,
                )
            ax.axhline(0, color="#d62728", linestyle="--", linewidth=0.9)
            ax.set_title("Product Discount Rate (%) vs Profit Margin (%)")
            ax.set_xlabel("Discount Rate (% of Gross Sales)")
            ax.set_ylabel("Profit Margin (%)")
            ax.grid(True, linestyle="--", alpha=0.4)
            fig.tight_layout()
            p4 = out_path / f"{prefix}rc_discount_vs_profit.png"
            fig.savefig(p4, dpi=140)
            plt.close(fig)
            saved["discount_vs_profit"] = str(p4)

        # 5. Product-level profit margin comparison
        valid_m = [p for p in static_prods if p["profit_margin_pct"] is not None]
        if valid_m:
            labels = [f"{p['product_id']} - {p['product_name'][:16]}" for p in valid_m]
            margins = [p["profit_margin_pct"] for p in valid_m]
            colors = ["#d62728" if m < 0 else ("#ff7f0e" if m < 10.0 else "#2ca02c") for m in margins]
            y = np.arange(len(labels))
            fig, ax = plt.subplots(figsize=(10, max(4.2, len(labels) * 0.42)))
            ax.barh(y, margins, color=colors)
            ax.axvline(10.0, color="#d62728", linestyle="--", linewidth=1.1, label="10% Low-Margin Reference")
            ax.axvline(0, color="#333333", linewidth=0.8)
            ax.set_yticks(y)
            ax.set_yticklabels(labels)
            ax.invert_yaxis()
            ax.set_title("Product-Level Profit Margin (%) Comparison")
            ax.set_xlabel("Profit Margin (%)")
            ax.grid(True, axis="x", linestyle="--", alpha=0.4)
            ax.legend()
            fig.tight_layout()
            p5 = out_path / f"{prefix}rc_product_profit_margin.png"
            fig.savefig(p5, dpi=140)
            plt.close(fig)
            saved["product_profit_margin"] = str(p5)

    return saved
