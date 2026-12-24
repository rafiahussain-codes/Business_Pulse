"""Module 4: What-If Simulation Module for BusinessPulse Analytics (Agent 2).

Simulates deterministic percentage changes to selling price, discount, sales
quantity, and unit cost for either a single product or the entire business.
Reuses Module 1's validation and line-metric financial formulas directly, never
modifies the original DataFrame, never uses an LLM, and clearly distinguishes
arithmetic what-if calculations from predictions.
"""

from __future__ import annotations

import logging
import math
from typing import Any

import numpy as np
import pandas as pd

from business_agent.kpi_calculator import (
    INCLUDED_FINANCIAL_STATUSES,
    calculate_line_metrics,
    filter_included_rows,
    validate_kpi_inputs,
)

logger = logging.getLogger(__name__)

VALID_DISCOUNT_MODES: tuple[str, ...] = ("relative", "percentage_points")


def _safe_divide(numerator: float, denominator: float) -> float | None:
    if denominator == 0 or not np.isfinite(denominator) or not np.isfinite(numerator):
        return None
    return float(numerator / denominator)


def _safe_pct_change(simulated: float, original: float) -> float | None:
    if original == 0 or not np.isfinite(original) or not np.isfinite(simulated):
        return None
    return round(float(((simulated - original) / abs(original)) * 100.0), 2)


def _round_opt(value: float | None, digits: int = 2) -> float | None:
    if value is None or not np.isfinite(value):
        return None
    return round(float(value), digits)


def _validate_pct_param(name: str, value: Any, *, min_allowed: float = -100.0) -> tuple[float | None, str | None]:
    if isinstance(value, bool) or not isinstance(value, (int, float, np.number)):
        return None, f"Parameter '{name}' must be a numeric percentage, got {value!r}."
    num = float(value)
    if not math.isfinite(num):
        return None, f"Parameter '{name}' must be a finite number, got {value!r}."
    if num < min_allowed:
        return (
            None,
            f"Parameter '{name}' ({num}%) is below the minimum permitted value ({min_allowed}%), "
            "which would produce negative values.",
        )
    return num, None


def _summarize_financials(enriched_df: pd.DataFrame) -> dict[str, Any]:
    """Aggregate Module 1 line metrics into financial summary figures."""
    if enriched_df.empty:
        return {
            "gross_sales": 0.0,
            "total_discounts": 0.0,
            "revenue": 0.0,
            "total_cost": 0.0,
            "gross_profit": 0.0,
            "profit_margin_pct": None,
            "total_units": 0.0,
        }

    gross_sales = float(np.sum(enriched_df["gross_sales"].to_numpy(dtype=np.float64)))
    total_discounts = float(np.sum(enriched_df["discount_amount"].to_numpy(dtype=np.float64)))
    revenue = float(np.sum(enriched_df["net_revenue"].to_numpy(dtype=np.float64)))
    total_cost = float(np.sum(enriched_df["line_cost"].to_numpy(dtype=np.float64)))
    gross_profit = revenue - total_cost
    margin = _safe_divide(gross_profit * 100.0, revenue)
    total_units = float(np.sum(pd.to_numeric(enriched_df["quantity"]).to_numpy(dtype=np.float64)))

    return {
        "gross_sales": round(gross_sales, 2),
        "total_discounts": round(total_discounts, 2),
        "revenue": round(revenue, 2),
        "total_cost": round(total_cost, 2),
        "gross_profit": round(gross_profit, 2),
        "profit_margin_pct": _round_opt(margin, 2),
        "total_units": round(total_units, 2),
    }


def _compute_differences(
    original: dict[str, Any],
    simulated: dict[str, Any],
) -> dict[str, Any]:
    rev_diff = round(simulated["revenue"] - original["revenue"], 2)
    cost_diff = round(simulated["total_cost"] - original["total_cost"], 2)
    prof_diff = round(simulated["gross_profit"] - original["gross_profit"], 2)

    orig_margin = original.get("profit_margin_pct")
    sim_margin = simulated.get("profit_margin_pct")
    margin_pts = (
        round(sim_margin - orig_margin, 2)
        if orig_margin is not None and sim_margin is not None
        else None
    )

    return {
        "revenue_difference": rev_diff,
        "revenue_pct_change": _safe_pct_change(simulated["revenue"], original["revenue"]),
        "cost_difference": cost_diff,
        "gross_profit_difference": prof_diff,
        "gross_profit_pct_change": _safe_pct_change(simulated["gross_profit"], original["gross_profit"]),
        "profit_margin_pts_change": margin_pts,
    }


def _error_report(scenario_name: str, errors: list[str]) -> dict[str, Any]:
    return {
        "status": "error",
        "errors": errors,
        "result_type": "calculated_what_if_simulation_not_prediction",
        "scenario_name": scenario_name,
        "scope": {},
        "assumptions": {},
        "original_results": {},
        "simulated_results": {},
        "financial_differences": {},
        "business_wide_impact": None,
        "warnings_and_limitations": [],
    }


def simulate_scenario(
    validated_df: pd.DataFrame,
    metadata: dict[str, Any],
    *,
    scenario_name: str = "What-If Simulation",
    price_change_pct: float = 0.0,
    discount_change_pct: float = 0.0,
    discount_mode: str = "relative",
    quantity_change_pct: float = 0.0,
    unit_cost_change_pct: float = 0.0,
    product_id: str | None = None,
    included_statuses: tuple[str, ...] = INCLUDED_FINANCIAL_STATUSES,
) -> dict[str, Any]:
    """Run a deterministic what-if financial simulation on a validated dataset.

    Args:
        validated_df: Validated sales DataFrame from Agent 1 (never mutated).
        metadata: Agent 1 validation report dictionary (must specify discount unit).
        scenario_name: Descriptive label for this scenario.
        price_change_pct: Percentage change applied to unit_price (e.g. 5.0 for +5%, -10.0 for -10%).
        discount_change_pct: Percentage change applied to discount.
        discount_mode: 'relative' scales existing discount by (1 + pct/100);
            'percentage_points' adds pct directly (only valid for percentage discounts).
        quantity_change_pct: Percentage change applied to quantity (e.g. 15.0 for +15%).
        unit_cost_change_pct: Percentage change applied to unit_cost (e.g. 10.0 for +10%).
        product_id: Optional product_id to scope simulation to one product; None simulates entire business.
        included_statuses: Order statuses included in financial calculations
            (defaults to Module 1's ('completed', 'delivered')).

    Returns:
        Structured, JSON-compatible comparison report dictionary.
    """
    errors, discount_unit, _, _ = validate_kpi_inputs(validated_df, metadata, require_unit_cost=True)
    if errors or discount_unit is None:
        return _error_report(scenario_name, errors or ["Missing discount unit metadata."])

    if discount_mode not in VALID_DISCOUNT_MODES:
        return _error_report(
            scenario_name,
            [f"Invalid discount_mode {discount_mode!r}. Expected one of {VALID_DISCOUNT_MODES}."],
        )

    if discount_mode == "percentage_points" and discount_unit != "percentage":
        return _error_report(
            scenario_name,
            ["discount_mode='percentage_points' is only valid when discount_unit is 'percentage'."],
        )

    param_errors: list[str] = []
    p_chg, err = _validate_pct_param("price_change_pct", price_change_pct, min_allowed=-100.0)
    if err:
        param_errors.append(err)
    q_chg, err = _validate_pct_param("quantity_change_pct", quantity_change_pct, min_allowed=-100.0)
    if err:
        param_errors.append(err)
    c_chg, err = _validate_pct_param("unit_cost_change_pct", unit_cost_change_pct, min_allowed=-100.0)
    if err:
        param_errors.append(err)

    d_min = -100.0
    d_chg, err = _validate_pct_param("discount_change_pct", discount_change_pct, min_allowed=d_min)
    if err:
        param_errors.append(err)

    if param_errors:
        return _error_report(scenario_name, param_errors)

    assert p_chg is not None and q_chg is not None and c_chg is not None and d_chg is not None

    # Work on a clean copy; filter to included financial statuses matching Module 1.
    orig_enriched = calculate_line_metrics(validated_df, discount_unit=discount_unit)
    orig_included = filter_included_rows(orig_enriched, included_statuses)
    norm_included = tuple(s.strip() for s in included_statuses)

    if orig_included.empty:
        return _error_report(
            scenario_name,
            [f"No rows matched included financial statuses {list(norm_included)}."],
        )

    # Determine target mask (single product vs entire business).
    product_name: str | None = None
    if product_id is not None:
        target_id = str(product_id).strip()
        target_mask = orig_included["product_id"].astype(str).str.strip() == target_id
        if not target_mask.any():
            return _error_report(
                scenario_name,
                [f"Selected product_id {target_id!r} does not exist in the included dataset."],
            )
        product_name = str(orig_included.loc[target_mask, "product_name"].iloc[0])
        scope_target = "product"
    else:
        target_mask = pd.Series(True, index=orig_included.index)
        scope_target = "entire_business"

    # Build simulated input copy (never mutates validated_df).
    sim_input = orig_included.copy()
    sim_input["unit_price"] = pd.to_numeric(sim_input["unit_price"]).astype(np.float64)
    sim_input["unit_cost"] = pd.to_numeric(sim_input["unit_cost"]).astype(np.float64)
    sim_input["quantity"] = pd.to_numeric(sim_input["quantity"]).astype(np.float64)
    sim_input["discount"] = pd.to_numeric(sim_input["discount"]).astype(np.float64)

    sim_input.loc[target_mask, "unit_price"] = sim_input.loc[target_mask, "unit_price"] * (1.0 + p_chg / 100.0)
    sim_input.loc[target_mask, "unit_cost"] = sim_input.loc[target_mask, "unit_cost"] * (1.0 + c_chg / 100.0)
    sim_input.loc[target_mask, "quantity"] = sim_input.loc[target_mask, "quantity"] * (1.0 + q_chg / 100.0)

    if discount_mode == "relative":
        sim_input.loc[target_mask, "discount"] = sim_input.loc[target_mask, "discount"] * (1.0 + d_chg / 100.0)
    else:
        sim_input.loc[target_mask, "discount"] = sim_input.loc[target_mask, "discount"] + d_chg

    # Validate simulated values strictly against business & range constraints.
    sim_errors: list[str] = []
    if (sim_input.loc[target_mask, "unit_price"] < 0).any():
        sim_errors.append("Simulated unit_price became negative.")
    if (sim_input.loc[target_mask, "unit_cost"] < 0).any():
        sim_errors.append("Simulated unit_cost became negative.")
    if (sim_input.loc[target_mask, "quantity"] < 0).any():
        sim_errors.append("Simulated quantity became negative.")

    sim_discounts = sim_input.loc[target_mask, "discount"]
    if (sim_discounts < 0).any():
        sim_errors.append(
            f"Simulated discount became negative (min={float(sim_discounts.min()):.2f}). "
            "Discount must be >= 0."
        )
    if discount_unit == "percentage" and (sim_discounts > 100.0).any():
        sim_errors.append(
            f"Simulated percentage discount exceeded 100% (max={float(sim_discounts.max()):.2f}%). "
            "Percentage discounts must remain between 0% and 100%."
        )

    if sim_errors:
        return _error_report(scenario_name, sim_errors)

    # Recompute financial metrics using Module 1's exact calculate_line_metrics().
    # Note: simulation modifies price/discount/quantity/cost directly, so recompute net_revenue from modified inputs.
    sim_enriched = calculate_line_metrics(
        sim_input, discount_unit=discount_unit, use_revenue_column=False
    )

    if scope_target == "product":
        orig_scope_df = orig_included.loc[target_mask]
        sim_scope_df = sim_enriched.loc[target_mask]
        original_results = _summarize_financials(orig_scope_df)
        simulated_results = _summarize_financials(sim_scope_df)
        differences = _compute_differences(original_results, simulated_results)

        biz_orig = _summarize_financials(orig_included)
        biz_sim = _summarize_financials(sim_enriched)
        business_wide_impact = {
            "original_results": biz_orig,
            "simulated_results": biz_sim,
            "financial_differences": _compute_differences(biz_orig, biz_sim),
        }
    else:
        original_results = _summarize_financials(orig_included)
        simulated_results = _summarize_financials(sim_enriched)
        differences = _compute_differences(original_results, simulated_results)
        business_wide_impact = None

    # Build explicit assumptions and warnings/limitations.
    explicit_assumptions: list[str] = []
    warnings_and_limitations: list[str] = [
        "These figures are deterministic arithmetic what-if calculations based on historical records, NOT predictions or guarantees of future performance."
    ]

    if p_chg != 0.0 and q_chg == 0.0:
        explicit_assumptions.append(
            "Sales quantity is held constant (zero price elasticity assumed) while selling price changes."
        )
        warnings_and_limitations.append(
            "Price change assumption: this simulation assumes sales quantity remains unchanged after a price change. Actual customer demand may rise or fall."
        )
    if d_chg != 0.0 and q_chg == 0.0:
        explicit_assumptions.append(
            "Sales quantity is held constant while discount levels change."
        )
    if q_chg != 0.0:
        explicit_assumptions.append(
            f"Sales quantity is scaled uniformly by {q_chg:+.2f}% across targeted line items with unit prices and unit costs unchanged unless also specified."
        )
    if c_chg != 0.0:
        explicit_assumptions.append(
            f"Unit cost is scaled by {c_chg:+.2f}% across targeted line items."
        )
    if d_chg != 0.0 and discount_mode == "relative":
        if float(orig_included.loc[target_mask, "discount"].sum()) == 0.0:
            warnings_and_limitations.append(
                "All targeted rows had 0 baseline discount; relative percentage scaling leaves 0 discounts unchanged. "
                "Use discount_mode='percentage_points' to add a percentage discount to zero-discount rows."
            )

    if (sim_enriched.loc[target_mask, "net_revenue"] < 0).any():
        warnings_and_limitations.append(
            "One or more simulated order lines have net_revenue < 0 because fixed discount exceeds simulated gross sales."
        )

    if original_results["revenue"] == 0.0:
        warnings_and_limitations.append(
            "Original net revenue is 0.0; original profit margin and revenue % change are reported as None."
        )
    if original_results["gross_profit"] == 0.0:
        warnings_and_limitations.append(
            "Original gross profit is 0.0; gross profit % change is reported as None."
        )

    logger.info(
        "What-if simulation '%s' (%s) completed: rev_diff=%+.2f, profit_diff=%+.2f.",
        scenario_name,
        scope_target,
        differences["revenue_difference"],
        differences["gross_profit_difference"],
    )

    return {
        "status": "success",
        "errors": [],
        "result_type": "calculated_what_if_simulation_not_prediction",
        "scenario_name": scenario_name,
        "scope": {
            "target": scope_target,
            "product_id": str(product_id).strip() if product_id is not None else None,
            "product_name": product_name,
            "rows_affected": int(target_mask.sum()),
            "total_included_rows": int(len(orig_included)),
        },
        "assumptions": {
            "price_change_pct": p_chg,
            "discount_change_pct": d_chg,
            "discount_mode": discount_mode,
            "quantity_change_pct": q_chg,
            "unit_cost_change_pct": c_chg,
            "discount_unit": discount_unit,
            "included_statuses": list(norm_included),
            "explicit_assumptions": explicit_assumptions,
        },
        "original_results": original_results,
        "simulated_results": simulated_results,
        "financial_differences": differences,
        "business_wide_impact": business_wide_impact,
        "warnings_and_limitations": warnings_and_limitations,
    }


def run_multiple_scenarios(
    validated_df: pd.DataFrame,
    metadata: dict[str, Any],
    scenarios: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Run a list of scenario specifications against the same validated dataset."""
    results: list[dict[str, Any]] = []
    for spec in scenarios:
        results.append(simulate_scenario(validated_df, metadata, **spec))
    return results
