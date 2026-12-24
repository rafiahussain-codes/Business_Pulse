"""Draws the performance charts as PNG files."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")  # Draw to files without a screen; must run before pyplot is imported
import matplotlib.pyplot as plt
import numpy as np

from config import (
    DEFAULT_CURRENCY,
    DEFAULT_VISUALIZATIONS_DIR,
)


def generate_performance_charts(
    kpi_result: dict[str, Any],
    detection_report: dict[str, Any],
    output_dir: str | Path = DEFAULT_VISUALIZATIONS_DIR,
    *,
    file_prefix: str = "",
) -> dict[str, str]:
    """Generate factual PNG charts from Module 1 KPIs and Module 2 findings."""
    out_path = Path(output_dir)
    out_path.mkdir(parents=True, exist_ok=True)
    prefix = f"{file_prefix}_" if file_prefix else ""
    saved: dict[str, str] = {}

    cost_available = bool(kpi_result.get("metadata", {}).get("cost_available", True))
    currency = detection_report.get("metadata", {}).get("currency", DEFAULT_CURRENCY)
    monthly = kpi_result.get("monthly_kpis", [])
    products = kpi_result.get("product_kpis", {}).get("by_product", [])
    categories = kpi_result.get("category_kpis", [])
    channels = kpi_result.get("channel_kpis", [])
    issues_by_sev = detection_report.get("issues_by_severity", {})
    all_issues = detection_report.get("issues", [])
    low_margin_line = detection_report.get("metadata", {}).get("thresholds_used", {}).get(
        "low_overall_margin_pct", 10.0
    )

    if monthly:
        months = [m["month"] for m in monthly]
        revs = [m["net_revenue"] for m in monthly]
        has_profs = cost_available and any(m.get("gross_profit") is not None for m in monthly)

        fig, ax = plt.subplots(figsize=(10, 5))
        ax.plot(months, revs, marker="o", linewidth=2, color="#1f77b4", label=f"Net Revenue ({currency})")
        if has_profs:
            profs = [m["gross_profit"] for m in monthly]
            ax.plot(months, profs, marker="s", linewidth=2, color="#2ca02c", label=f"Gross Profit ({currency})")
        ax.set_title("Monthly Net Revenue & Gross Profit Trend" if has_profs else "Monthly Net Revenue Trend")
        ax.set_xlabel("Month")
        ax.set_ylabel(f"Amount ({currency})")
        ax.grid(True, linestyle="--", alpha=0.4)
        ax.legend()
        plt.xticks(rotation=45, ha="right")
        fig.tight_layout()
        p1 = out_path / f"{prefix}monthly_revenue_profit_trend.png"
        fig.savefig(p1, dpi=140)
        plt.close(fig)
        saved["monthly_revenue_profit_trend"] = str(p1)

    if products:
        top_prods = products[:12]
        labels = [f"{p['product_id']} - {p['product_name'][:18]}" for p in top_prods]
        revs = [p["net_revenue"] for p in top_prods]
        has_profs = cost_available and any(p.get("gross_profit") is not None for p in top_prods)
        y = np.arange(len(labels))
        h = 0.38 if has_profs else 0.6

        fig, ax = plt.subplots(figsize=(10, max(4.5, len(labels) * 0.45)))
        if has_profs:
            profs = [float(p["gross_profit"] or 0.0) for p in top_prods]
            ax.barh(y - h / 2, revs, height=h, color="#1f77b4", label=f"Net Revenue ({currency})")
            prof_colors = ["#d62728" if v < 0 else "#2ca02c" for v in profs]
            ax.barh(y + h / 2, profs, height=h, color=prof_colors, label=f"Gross Profit ({currency})")
            ax.axvline(0, color="#333333", linewidth=0.8)
            ax.set_title("Product-Wise Net Revenue & Gross Profit Comparison")
        else:
            ax.barh(y, revs, height=h, color="#1f77b4", label=f"Net Revenue ({currency})")
            ax.set_title("Product-Wise Net Revenue Comparison (Cost Unavailable)")
        ax.set_yticks(y)
        ax.set_yticklabels(labels)
        ax.invert_yaxis()
        ax.set_xlabel(f"Amount ({currency})")
        ax.grid(True, axis="x", linestyle="--", alpha=0.4)
        ax.legend()
        fig.tight_layout()
        p2 = out_path / f"{prefix}product_revenue_profit_comparison.png"
        fig.savefig(p2, dpi=140)
        plt.close(fig)
        saved["product_revenue_profit_comparison"] = str(p2)

    if categories:
        cat_names = [c["category"] for c in categories]
        revs = [c["net_revenue"] for c in categories]
        has_profs = cost_available and any(c.get("gross_profit") is not None for c in categories)
        x = np.arange(len(cat_names))
        w = 0.36

        fig, ax = plt.subplots(figsize=(9, 5))
        if has_profs:
            profs = [float(c["gross_profit"] or 0.0) for c in categories]
            ax.bar(x - w / 2, revs, width=w, color="#1f77b4", label=f"Net Revenue ({currency})")
            ax.bar(x + w / 2, profs, width=w, color="#2ca02c", label=f"Gross Profit ({currency})")
            ax.set_title("Category-Wise Net Revenue & Gross Profit")
        else:
            ax.bar(x, revs, width=0.5, color="#1f77b4", label=f"Net Revenue ({currency})")
            ax.set_title("Category-Wise Net Revenue (Cost Unavailable)")
        ax.set_xticks(x)
        ax.set_xticklabels(cat_names, rotation=25, ha="right")
        ax.set_ylabel(f"Amount ({currency})")
        ax.grid(True, axis="y", linestyle="--", alpha=0.4)
        ax.legend()
        fig.tight_layout()
        p3 = out_path / f"{prefix}category_performance.png"
        fig.savefig(p3, dpi=140)
        plt.close(fig)
        saved["category_performance"] = str(p3)

    valid_margin_prods = [p for p in products if p.get("profit_margin_pct") is not None][:12]
    if valid_margin_prods:
        labels = [f"{p['product_id']} - {p['product_name'][:18]}" for p in valid_margin_prods]
        margins = [p["profit_margin_pct"] for p in valid_margin_prods]
        colors = [
            "#d62728" if m < 0 else ("#ff7f0e" if m < low_margin_line else "#2ca02c")
            for m in margins
        ]
        y = np.arange(len(labels))

        fig, ax = plt.subplots(figsize=(10, max(4.5, len(labels) * 0.42)))
        ax.barh(y, margins, color=colors)
        ax.axvline(low_margin_line, color="#d62728", linestyle="--", linewidth=1.2, label=f"Margin Floor ({low_margin_line}%)")
        ax.axvline(0, color="#333333", linewidth=0.8)
        ax.set_yticks(y)
        ax.set_yticklabels(labels)
        ax.invert_yaxis()
        ax.set_title("Product Profit Margin (%) Comparison")
        ax.set_xlabel("Profit Margin (%)")
        ax.grid(True, axis="x", linestyle="--", alpha=0.4)
        ax.legend()
        fig.tight_layout()
        p4 = out_path / f"{prefix}profit_margin_comparison.png"
        fig.savefig(p4, dpi=140)
        plt.close(fig)
        saved["profit_margin_comparison"] = str(p4)

    sev_labels = ["Critical", "Warning", "Informational"]
    sev_counts = [len(issues_by_sev.get(s, [])) for s in sev_labels]
    sev_colors = ["#d62728", "#ff7f0e", "#1f77b4"]
    area_labels = ["overall", "product", "category", "channel", "monthly"]
    area_counts = [sum(1 for i in all_issues if i["business_area"] == a) for a in area_labels]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.5, 4.5))
    ax1.bar(sev_labels, sev_counts, color=sev_colors)
    ax1.set_title("Detected Issues by Severity")
    ax1.set_ylabel("Issue Count")
    ax1.grid(True, axis="y", linestyle="--", alpha=0.4)

    ax2.bar([a.title() for a in area_labels], area_counts, color="#4c78a8")
    ax2.set_title("Detected Issues by Business Area")
    ax2.set_ylabel("Issue Count")
    ax2.grid(True, axis="y", linestyle="--", alpha=0.4)

    fig.suptitle("Performance Detection Problem Indicators")
    fig.tight_layout()
    p5 = out_path / f"{prefix}detected_problem_indicators.png"
    fig.savefig(p5, dpi=140)
    plt.close(fig)
    saved["detected_problem_indicators"] = str(p5)

    if channels:
        ch_names = [c["channel"] for c in channels]
        ch_revs = [c["net_revenue"] for c in channels]
        ch_rets = [c.get("return_rate_pct") or 0.0 for c in channels]
        fig, (cx1, cx2) = plt.subplots(1, 2, figsize=(11, 4.2))
        cx1.bar(ch_names, ch_revs, color="#1f77b4")
        cx1.set_title(f"Delivered Net Revenue by Channel ({currency})")
        cx1.set_ylabel(f"Amount ({currency})")
        cx1.grid(True, axis="y", linestyle="--", alpha=0.4)

        cx2.bar(ch_names, ch_rets, color="#ff7f0e")
        cx2.set_title("Return Rate (%) by Channel")
        cx2.set_ylabel("Return Rate (%)")
        cx2.grid(True, axis="y", linestyle="--", alpha=0.4)
        fig.tight_layout()
        p6 = out_path / f"{prefix}channel_performance.png"
        fig.savefig(p6, dpi=140)
        plt.close(fig)
        saved["channel_performance"] = str(p6)

    return saved
