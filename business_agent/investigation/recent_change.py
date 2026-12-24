"""Explains a recent margin change through mix, price, discounts and cost."""

from __future__ import annotations

from typing import Any

import pandas as pd

from business_agent.investigation.factors import build_factor_change

DRIVER_LABELS: dict[str, str] = {
    "product_mix": "A different mix of products",
    "selling_price": "Selling prices",
    "discounts": "Discounts",
    "unit_cost": "Product costs",
}


def investigate_recent_change(
    issue: dict[str, Any], recent: dict[str, Any], included_df: pd.DataFrame
) -> dict[str, Any]:
    """Explain a recent-period issue from the exact comparison Module 2 already made."""
    now, before = recent["recent"], recent["baseline"]
    size = len(recent["recent_months"])
    drivers = recent["margin_drivers"]
    is_revenue = issue["issue_name"] == "Recent Revenue Is Down"
    metric = "net_revenue" if is_revenue else "profit_margin_pct"

    def average(totals: dict[str, Any], key: str) -> float:
        return round(totals["net_revenue"] / totals[key], 2) if totals[key] else 0.0

    qty = build_factor_change(float(before["units"]), float(now["units"]))
    price = build_factor_change(average(before, "units"), average(now, "units"))
    rate = build_factor_change(before["discount_rate_pct"], now["discount_rate_pct"], is_percentage_points=True)

    factors: list[str] = []
    if is_revenue:
        change = build_factor_change(before["net_revenue_per_month"], now["net_revenue_per_month"])
        evidence = [
            f"Units sold: {before['units']:,} before, {now['units']:,} now.",
            f"Orders: {before['orders']:,} before, {now['orders']:,} now.",
            f"Average amount received per unit: {average(before, 'units'):,.2f} before, {average(now, 'units'):,.2f} now.",
        ]
        if now["units"] < before["units"]:
            factors.append(f"Fewer units were sold ({qty['percentage_change']:+.1f}%).")
        if average(now, "units") < average(before, "units"):
            factors.append(f"Less money was received per unit ({price['percentage_change']:+.1f}%).")
    else:
        change = build_factor_change(
            before["profit_margin_pct"], now["profit_margin_pct"], is_percentage_points=True
        )
        evidence = [
            f"{DRIVER_LABELS[d['driver']]}: {d['margin_effect_points']:+.2f} margin points." for d in drivers
        ]
        own = issue.get("driver")
        candidates = [own] if own else [d for d in drivers if d["margin_effect_points"] <= -1]
        lowering = sorted(candidates, key=lambda d: d["margin_effect_points"])
        for d in lowering:
            factors.append(
                f"{DRIVER_LABELS[d['driver']]} lowered the margin by {abs(d['margin_effect_points']):.1f} points."
            )

    by_product = (
        included_df[included_df["order_month"].isin(recent["recent_months"] + recent["baseline_months"])]
        .assign(period=lambda d: d["order_month"].isin(recent["recent_months"]).map({True: "current", False: "previous"}))
        .pivot_table(
            index=["product_id", "product_name"], columns="period",
            values="net_revenue" if is_revenue else "gross_profit", aggfunc="sum", fill_value=0.0,
        )
        .reset_index()
    )
    by_product["delta"] = by_product["current"] - by_product["previous"]
    top = by_product[by_product["delta"] < 0].nsmallest(5, "delta").round(2)

    return {
        "issue_id": issue.get("issue_id"),
        "original_detected_problem": issue["issue_name"],
        "affected_metric": metric,
        "current_period": f"{recent['recent_months'][0]} to {recent['recent_months'][-1]}",
        "previous_period": f"{recent['baseline_months'][0]} to {recent['baseline_months'][-1]}",
        "actual_change": change,
        "main_contributing_products": top.to_dict("records"),
        "main_contributing_categories": [],
        "relevant_quantity_changes": qty,
        "relevant_price_changes": price,
        "relevant_cost_changes": {
            "previous": None, "current": None, "delta": None,
            "percentage_change": next((d["change_pct"] for d in drivers if d["driver"] == "unit_cost"), None),
        },
        "relevant_discount_changes": {
            "amount": {"previous": None, "current": None, "delta": None, "percentage_change": None},
            "rate_pct": rate,
        },
        "evidence": evidence,
        "possible_contributing_factors": factors or ["Insufficient data to determine."],
        "confidence_level": "High" if factors else "Insufficient",
        "missing_information_or_limitations": [
            f"Compares {size} complete month(s) with {recent['basis_label']}. The sales file does not show why "
            "customers, suppliers or competitors behaved differently."
            + (" Seasonal effects may play a part." if recent["basis"] == "previous_months" else "")
        ],
    }
