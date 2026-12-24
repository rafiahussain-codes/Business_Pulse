"""Module 05: Business Recommendations Module for BusinessPulse Analytics (Agent 2).

Combines Module 01 (KPIs), Module 02 (Performance Detection), Module 03
(Root-Cause Investigation), and Module 04 (What-If Simulation) to generate
practical, evidence-based, impact-prioritized business recommendations.

All calculations, impact estimates, and prioritization use deterministic Python
business rules and Module 04 simulations. An LLM (Gemini via google-genai or an
injected callable) may be used ONLY for plain-English narrative explanations
and is verified by numeric guardrails with deterministic fallback.
"""

from __future__ import annotations

import json
import logging
import os
import re
from typing import Any, Callable

import pandas as pd

from business_agent.kpi_calculator import CHANNEL_COLUMN_CANDIDATES, validate_kpi_inputs
from business_agent.what_if_simulator import simulate_scenario

logger = logging.getLogger(__name__)

_PRODUCT_ID_RE = re.compile(r"^([^\s(]+)\s*\(")
_NUMBER_RE = re.compile(r"(?<![A-Za-z0-9_])[-+]?\d[\d,]*(?:\.\d+)?%?")

SEVERITY_WEIGHTS: dict[str, float] = {
    "Critical": 3.0,
    "Warning": 2.0,
    "Informational": 1.0,
}

CONFIDENCE_WEIGHTS: dict[str, float] = {
    "High": 1.0,
    "Medium": 0.85,
    "Low": 0.65,
    "Insufficient": 0.50,
}


def _extract_product_id(affected_entity: str | None) -> str | None:
    if not affected_entity:
        return None
    m = _PRODUCT_ID_RE.match(affected_entity.strip())
    return m.group(1).strip() if m else None


def _extract_numeric_tokens(text: str) -> set[float]:
    tokens: set[float] = set()
    for raw in _NUMBER_RE.findall(text):
        cleaned = raw.replace(",", "").rstrip("%")
        try:
            tokens.add(round(float(cleaned), 2))
        except ValueError:
            continue
    return tokens


def _collect_allowed_numbers(evidence_obj: Any) -> set[float]:
    allowed: set[float] = set()
    if isinstance(evidence_obj, bool):
        return allowed
    if isinstance(evidence_obj, (int, float)):
        allowed.add(round(float(evidence_obj), 2))
        allowed.add(round(abs(float(evidence_obj)), 2))
    elif isinstance(evidence_obj, str):
        allowed.update(_extract_numeric_tokens(evidence_obj))
        allowed.update({abs(v) for v in _extract_numeric_tokens(evidence_obj)})
    elif isinstance(evidence_obj, dict):
        for v in evidence_obj.values():
            allowed.update(_collect_allowed_numbers(v))
    elif isinstance(evidence_obj, (list, tuple)):
        for item in evidence_obj:
            allowed.update(_collect_allowed_numbers(item))
    return allowed


def verify_llm_text_grounded(text: str, evidence_pack: dict[str, Any]) -> bool:
    """Verify every number mentioned in LLM output exists in the calculated evidence pack."""
    if not text or not text.strip():
        return False
    allowed = _collect_allowed_numbers(evidence_pack)
    # Allow small ordinal integers (1..10) used in list numbering or phrasing.
    allowed.update(float(i) for i in range(1, 11))
    mentioned = _extract_numeric_tokens(text)
    for num in mentioned:
        if num in allowed or abs(num) in allowed:
            continue
        # Allow minor rounding tolerance (+/- 0.05)
        if any(abs(abs(num) - abs(a)) <= 0.05 for a in allowed):
            continue
        return False
    return True


def _call_gemini_text(prompt: str, model: str | None = None) -> str | None:
    """Optional Gemini text helper (only invoked when use_llm=True and API key is set)."""
    from integrations.gemini_service import generate_gemini_response

    result = generate_gemini_response(prompt, model=model)
    return result.get("text") if result.get("status") == "success" else None


def _run_safe_simulation(
    validated_df: pd.DataFrame,
    metadata: dict[str, Any],
    *,
    scenario_name: str,
    price_change_pct: float = 0.0,
    discount_change_pct: float = 0.0,
    quantity_change_pct: float = 0.0,
    unit_cost_change_pct: float = 0.0,
    product_id: str | None = None,
) -> dict[str, Any] | None:
    res = simulate_scenario(
        validated_df,
        metadata,
        scenario_name=scenario_name,
        price_change_pct=price_change_pct,
        discount_change_pct=discount_change_pct,
        quantity_change_pct=quantity_change_pct,
        unit_cost_change_pct=unit_cost_change_pct,
        product_id=product_id,
    )
    return res if res.get("status") == "success" else None


def _rows_for_estimate(
    issue: dict[str, Any], validated_df: pd.DataFrame, recent_months: list[str]
) -> tuple[pd.DataFrame, int]:
    """Rows an action would affect: the item concerned, in the latest months.

    Returns the rows and the number of months they cover, so impact can be stated per month.
    """
    rows = validated_df
    area = str(issue.get("business_area") or "").lower()
    entity = str(issue.get("affected_entity") or "").split(" (20")[0].strip()
    if area == "category":
        scoped = rows[rows["category"].astype(str).str.lower() == entity.lower()]
        rows = scoped if not scoped.empty else rows
    elif area == "channel":
        column = next((c for c in CHANNEL_COLUMN_CANDIDATES if c in rows.columns), None)
        if column:
            scoped = rows[rows[column].astype(str).str.lower() == entity.lower()]
            rows = scoped if not scoped.empty else rows
    product_id = _extract_product_id(issue.get("affected_entity")) if area == "product" else None

    months = rows["order_date"].astype(str).str[:7]
    recent = rows[months.isin(recent_months)] if recent_months else rows.iloc[0:0]
    in_scope = recent if product_id is None else recent[recent["product_id"].astype(str) == product_id]
    if not in_scope.empty:
        return recent, len(recent_months)
    return rows, max(1, int(months.nunique()))


def _build_candidate_from_issue(
    issue: dict[str, Any],
    investigation: dict[str, Any] | None,
    validated_df: pd.DataFrame,
    metadata: dict[str, Any],
    recent_months: list[str] | None = None,
) -> dict[str, Any]:
    """Apply deterministic business rules to map one detected issue + investigation to an action."""
    issue_id = issue.get("issue_id", "")
    issue_name = str(issue.get("issue_name") or "")
    lower_name = issue_name.lower()
    area = str(issue.get("business_area") or "").lower()
    entity = issue.get("affected_entity")
    severity = str(issue.get("severity") or "Warning")
    product_id = _extract_product_id(entity) if area == "product" else None

    factors = investigation.get("possible_contributing_factors", []) if investigation else []
    evidence = list(investigation.get("evidence", [])) if investigation else []
    if issue.get("explanation"):
        evidence.insert(0, issue["explanation"])
    confidence = investigation.get("confidence_level", "Medium") if investigation else "Medium"
    factors_text = " ".join(factors).lower()

    validated_df, estimate_months = _rows_for_estimate(issue, validated_df, recent_months or [])
    driver = issue.get("driver")

    sim: dict[str, Any] | None = None
    action_type = "diagnostic_review"
    title = f"Review {issue_name}"
    action_steps: list[str] = []
    target_kpi = "gross_profit"
    target_metric_goal = "Improve profitability"

    # Rule 0: What changed recently (exact margin drivers)
    if driver:
        target_kpi = "profit_margin_pct"
        if driver["driver"] == "unit_cost":
            action_type = "offset_cost_increase"
            title = "Win back the profit lost to higher product costs"
            action_steps = [
                f"Ask suppliers about the {driver['change_pct']:.1f}% cost increase and get at least one other quote.",
                "If costs cannot come down, raise prices first on your best sellers, in small steps.",
                "Check sales volume after two weeks before changing more products.",
            ]
            target_metric_goal = "Bring profit margin back towards its earlier level"
        elif driver["driver"] == "discounts":
            action_type = "roll_back_discounts"
            title = "Bring discounts back to their earlier level"
            action_steps = [
                f"Discounts went from {issue['previous_value']:.1f}% to {issue['current_value']:.1f}% of sales; "
                "list which offers were added.",
                "End the offers that did not bring extra orders, and keep the rest for slow products only.",
                "Replace store-wide discounts with a minimum-spend offer.",
            ]
            target_metric_goal = f"Discounts back near {issue['previous_value']:.1f}% of gross sales"
        else:
            action_type = "restore_pricing"
            title = "Review the price cuts on existing products"
            action_steps = [
                "Check whether the lower prices were planned.",
                "Restore prices on products whose sales did not grow after the cut.",
            ]
            target_metric_goal = "Bring selling prices back to their earlier level"

    # High returns: the action is to find out why, not to change prices.
    elif "return rate" in lower_name:
        action_type = "reduce_returns"
        title = f"Find out why {entity} has so many returns"
        action_steps = [
            f"Contact the last 10 customers who returned an order ({entity}) and note the reason.",
            "Compare the listing with the real item: size guide, photos, colour and delivery time.",
            "Fix the most common reason first, then check the return rate again after a month.",
        ]
        target_kpi = "net_revenue"
        target_metric_goal = "Bring the return rate close to the store average"

    # Rule 1: Negative profit product
    elif "negative product profit" in lower_name:
        action_type = "reprice_or_cut_discount"
        title = f"Fix Negative Profit on {entity}"
        action_steps = [
            f"Audit unit cost and selling price for {entity} immediately.",
            "Test a +10% selling price increase or reduce active discounts by 50%.",
            "Consider pausing or discontinuing the SKU if unit economics remain negative.",
        ]
        target_kpi = "gross_profit"
        target_metric_goal = "Restore positive gross profit (> 0)"
        sim = _run_safe_simulation(
            validated_df,
            metadata,
            scenario_name=f"Reprice +10% & cut discounts 50% on {product_id}",
            price_change_pct=10.0,
            discount_change_pct=-50.0,
            product_id=product_id,
        )

    # Rule 2: High discounts with low profit / discount spikes
    elif "discount" in lower_name:
        action_type = "reduce_discounts"
        target_label = entity or "overall business"
        title = f"Tighten Discount Controls on {target_label}"
        action_steps = [
            f"Reduce discount depth by up to 50% on {target_label}.",
            "Replace blanket discounts with margin-protected minimum-spend promotions.",
        ]
        target_kpi = "gross_profit"
        target_metric_goal = "Increase gross profit and protect profit margin"
        sim = _run_safe_simulation(
            validated_df,
            metadata,
            scenario_name=f"Reduce discounts by 50% ({target_label})",
            discount_change_pct=-50.0,
            product_id=product_id,
        )

    # Rule 3: Low / weak / declining profit margin
    elif "margin" in lower_name:
        action_type = "improve_margin"
        target_label = entity or "overall business"
        title = f"Improve Profit Margin for {target_label}"
        action_steps = [
            f"Evaluate a 5% price adjustment on {target_label} where demand permits.",
            "Negotiate supplier unit cost reductions on high-cost items.",
        ]
        target_kpi = "profit_margin_pct"
        target_metric_goal = "Increase profit margin by at least +2.0 percentage points"
        sim = _run_safe_simulation(
            validated_df,
            metadata,
            scenario_name=f"Price +5% on {target_label}",
            price_change_pct=5.0,
            product_id=product_id,
        )

    # Rule 4: Profit decline
    elif "profit" in lower_name:
        if "higher unit costs" in factors_text:
            action_type = "reduce_unit_cost"
            title = f"Address Rising Unit Costs ({entity})"
            action_steps = [
                "Audit recent supplier price increases and sourcing contracts.",
                "Target a 5% unit cost reduction or offset cost inflation with selective repricing.",
            ]
            sim = _run_safe_simulation(
                validated_df,
                metadata,
                scenario_name=f"Reduce unit cost by 5% ({entity})",
                unit_cost_change_pct=-5.0,
                product_id=product_id,
            )
        elif "increased discounting" in factors_text:
            action_type = "reduce_discounts"
            title = f"Curb Promotional Discounting ({entity})"
            action_steps = [
                "Scale back promotional discounts by 30% on affected items.",
                "Track margin impact weekly before extending further offers.",
            ]
            sim = _run_safe_simulation(
                validated_df,
                metadata,
                scenario_name=f"Reduce discounts by 30% ({entity})",
                discount_change_pct=-30.0,
                product_id=product_id,
            )
        else:
            action_type = "recover_profit"
            title = f"Recover Declining Gross Profit ({entity})"
            action_steps = [
                "Review top declining products identified in the root-cause report.",
                "Test a 5% price optimization or 10% volume recovery campaign.",
            ]
            sim = _run_safe_simulation(
                validated_df,
                metadata,
                scenario_name=f"Price +5% recovery ({entity})",
                price_change_pct=5.0,
                product_id=product_id,
            )
        target_kpi = "gross_profit"
        target_metric_goal = "Reverse profit decline and restore prior-period profit"

    # Rule 5: Revenue / volume / AOV decline
    elif "revenue" in lower_name or "volume" in lower_name or "units" in lower_name or "average order value" in lower_name:
        if "insufficient data to determine" in factors_text:
            action_type = "diagnostic_audit"
            title = f"Investigate Unexplained Revenue Change ({entity})"
            action_steps = [
                "Check non-transactional factors: inventory stockouts, traffic drops, and competitor pricing.",
                "Collect additional period data before applying pricing or discount changes.",
            ]
            sim = None
        elif "lower average selling prices" in factors_text:
            action_type = "restore_pricing"
            title = f"Review Selling Price Erosion ({entity})"
            action_steps = [
                "Verify whether price drops were intentional or caused by unapproved markdowns.",
                "Test restoring selling prices by +5% on affected SKUs.",
            ]
            sim = _run_safe_simulation(
                validated_df,
                metadata,
                scenario_name=f"Restore selling price +5% ({entity})",
                price_change_pct=5.0,
                product_id=product_id,
            )
        else:
            action_type = "recover_volume"
            title = f"Recover Sales Volume & Revenue ({entity})"
            action_steps = [
                "Focus retention and merchandising campaigns on the top declining products.",
                "Introduce product bundles or cross-sell offers to lift order quantity by 10%.",
            ]
            sim = _run_safe_simulation(
                validated_df,
                metadata,
                scenario_name=f"Volume recovery +10% ({entity})",
                quantity_change_pct=10.0,
                product_id=product_id,
            )
        target_kpi = "net_revenue"
        target_metric_goal = "Stabilize and grow net revenue by +10%"

    # Rule 6: Very low product sales
    elif "very low product sales" in lower_name:
        action_type = "sku_merchandising_review"
        title = f"Review Low-Volume Product {entity}"
        action_steps = [
            f"Evaluate visibility, inventory availability, and bundling opportunities for {entity}.",
            "Consider rationalizing slow-moving inventory if low demand persists.",
        ]
        target_kpi = "net_revenue"
        target_metric_goal = "Increase product sales share above 2%"
        sim = _run_safe_simulation(
            validated_df,
            metadata,
            scenario_name=f"Volume +15% on {product_id}",
            quantity_change_pct=15.0,
            product_id=product_id,
        )
    else:
        action_steps = [
            f"Review supporting evidence for '{issue_name}' ({entity}) and monitor next month's KPIs."
        ]

    # Extract quantified estimates from simulation (clearly labeled as estimates, never guarantees).
    estimated_revenue_impact = None
    estimated_profit_impact = None
    simulation_summary = None
    if sim is not None:
        diffs = sim["financial_differences"]
        estimated_revenue_impact = round(diffs["revenue_difference"] / estimate_months, 2)
        profit_diff = diffs["gross_profit_difference"]
        estimated_profit_impact = round(profit_diff / estimate_months, 2) if profit_diff is not None else None
        simulation_summary = {
            "scenario_name": sim["scenario_name"],
            "estimated_revenue_change": estimated_revenue_impact,
            "estimated_profit_change": estimated_profit_impact,
            "estimated_profit_pct_change": diffs["gross_profit_pct_change"],
            "assumptions": sim["assumptions"]["explicit_assumptions"],
        }

    if driver:
        # Exact amount lost to this driver each month: the most that reversing it can recover.
        estimated_profit_impact = abs(driver["profit_effect_per_month"])
        estimated_revenue_impact = estimated_profit_impact if driver["driver"] != "unit_cost" else 0.0

    # Deterministic plain-English explanation (used directly or as fallback).
    det_parts = [f"Flagged '{issue_name}' ({severity}) affecting {entity or 'overall business'}."]
    if factors:
        det_parts.append(f"Key observation: {factors[0]}")
    if estimated_profit_impact is not None:
        det_parts.append(
            f"Estimated profit impact per month: {estimated_profit_impact:+,.2f} "
            f"(revenue impact: {estimated_revenue_impact:+,.2f}; arithmetic estimate that assumes "
            "customers keep buying the same amount, not a guarantee)."
        )
    else:
        det_parts.append("No financial simulation was estimated due to insufficient causal data.")
    deterministic_explanation = " ".join(det_parts)

    return {
        "source_issue_id": issue_id,
        "problem_name": issue_name,
        "business_area": area,
        "affected_entity": entity or "overall_business",
        "action_type": action_type,
        "title": title,
        "recommended_actions": action_steps,
        "severity": severity,
        "confidence_level": confidence,
        "target_kpi": target_kpi,
        "target_metric_goal": target_metric_goal,
        "estimated_revenue_impact": estimated_revenue_impact,
        "estimated_profit_impact": estimated_profit_impact,
        "impact_period": "per_month",
        "simulation_estimate": simulation_summary,
        "supporting_evidence": evidence[:5],
        "explanation": deterministic_explanation,
        "explanation_source": "deterministic_rules",
    }


def _compute_priority_score(
    rec: dict[str, Any],
    baseline_profit: float,
) -> float:
    sev_w = SEVERITY_WEIGHTS.get(rec["severity"], 1.0)
    conf_w = CONFIDENCE_WEIGHTS.get(rec["confidence_level"], 0.5)
    profit_imp = rec.get("estimated_profit_impact")
    if profit_imp is not None and profit_imp > 0:
        denom = abs(baseline_profit) if baseline_profit != 0 else 1000.0
        impact_bonus = min(5.0, (profit_imp / denom) * 10.0)
    else:
        impact_bonus = 0.0
    return round((sev_w * 2.0 + impact_bonus) * conf_w, 3)


def generate_recommendations(
    validated_df: pd.DataFrame,
    metadata: dict[str, Any],
    kpi_result: dict[str, Any],
    detection_report: dict[str, Any],
    investigation_report: dict[str, Any],
    *,
    max_recommendations: int = 10,
    use_llm: bool = False,
    llm_client: Callable[[str], str] | None = None,
) -> dict[str, Any]:
    """Generate prioritized, evidence-based business recommendations from Modules 1–4.

    Calculations and impact estimates are always deterministic Python. When
    use_llm=True, an LLM (llm_client or Gemini) is used ONLY to narrate the
    evidence pack and is verified by numeric guardrails.
    """
    errors: list[str] = []
    if not isinstance(kpi_result, dict) or kpi_result.get("status") != "success":
        errors.append("Module 01 KPI result is missing or failed.")
    if not isinstance(detection_report, dict) or detection_report.get("status") != "success":
        errors.append("Module 02 detection report is missing or failed.")
    if not isinstance(investigation_report, dict) or investigation_report.get("status") != "success":
        errors.append("Module 03 investigation report is missing or failed.")

    if not errors:
        val_errors, _, _, _ = validate_kpi_inputs(validated_df, metadata)
        errors.extend(val_errors)

    if errors:
        return {
            "status": "error",
            "errors": errors,
            "total_recommendations": 0,
            "recommendations": [],
            "summary": "Recommendation generation blocked due to invalid or missing inputs.",
        }

    issues = [
        i
        for i in detection_report.get("issues", [])
        if i.get("severity") in ("Critical", "Warning")
    ]
    if not issues:
        return {
            "status": "success",
            "errors": [],
            "total_recommendations": 0,
            "recommendations": [],
            "summary": (
                "No Critical or Warning issues were detected; no corrective business "
                "recommendations are required at this time."
            ),
        }

    inv_by_issue = {
        inv["issue_id"]: inv
        for inv in investigation_report.get("investigations", [])
        if inv.get("issue_id")
    }
    recent = detection_report.get("recent_performance") or {}
    recent_months = recent.get("recent_months", [])
    months_covered = max(1, len(kpi_result.get("monthly_kpis", [])))
    # Impacts are per month, so rank them against one month of profit.
    baseline_profit = float(kpi_result.get("overall_kpis", {}).get("gross_profit") or 0.0) / months_covered
    if any(i.get("driver") for i in issues):
        # The drivers below carry the specific actions; the summary issue would only repeat them.
        issues = [i for i in issues if i["issue_name"] != "Recent Profit Margin Is Down"]

    raw_candidates: list[dict[str, Any]] = []
    seen_keys: set[tuple[str, str]] = set()

    for issue in issues:
        inv = inv_by_issue.get(issue.get("issue_id", ""))
        cand = _build_candidate_from_issue(issue, inv, validated_df, metadata, recent_months)
        area = str(issue.get("business_area") or "").lower()
        dedup_entity = "monthly_series" if area == "monthly" else str(cand["affected_entity"])
        dedup_key = (cand["action_type"], dedup_entity)
        if dedup_key in seen_keys:
            continue
        seen_keys.add(dedup_key)
        cand["priority_score"] = _compute_priority_score(cand, baseline_profit)
        raw_candidates.append(cand)

    # Sort descending by priority_score, then estimated_profit_impact.
    raw_candidates.sort(
        key=lambda r: (
            -r["priority_score"],
            -(r["estimated_profit_impact"] if r["estimated_profit_impact"] is not None else -1.0),
            r["source_issue_id"],
        )
    )

    selected = raw_candidates[:max_recommendations]
    for rank, rec in enumerate(selected, start=1):
        rec["recommendation_id"] = f"REC-{rank:03d}"
        rec["priority_rank"] = rank
        if rec["severity"] == "Critical" or rec["priority_score"] >= 5.0:
            rec["priority_tier"] = "High"
        elif rec["priority_score"] >= 3.0:
            rec["priority_tier"] = "Medium"
        else:
            rec["priority_tier"] = "Low"

        # Optional LLM explanation pass with strict numeric grounding guardrail.
        if use_llm:
            evidence_pack = {
                "title": rec["title"],
                "severity": rec["severity"],
                "affected_entity": rec["affected_entity"],
                "recommended_actions": rec["recommended_actions"],
                "estimated_revenue_impact": rec["estimated_revenue_impact"],
                "estimated_profit_impact": rec["estimated_profit_impact"],
                "supporting_evidence": rec["supporting_evidence"],
            }
            prompt = (
                "Write a concise 2-sentence plain-English business explanation for this recommendation "
                "using ONLY the exact numbers in the JSON below. Do not invent any new numbers or claim "
                "that estimates are guaranteed.\n"
                f"{json.dumps(evidence_pack, indent=2)}"
            )
            llm_text = llm_client(prompt) if llm_client is not None else _call_gemini_text(prompt)
            if llm_text and verify_llm_text_grounded(llm_text, evidence_pack):
                rec["explanation"] = llm_text.strip()
                rec["explanation_source"] = "llm_verified"
            else:
                rec["explanation_source"] = "deterministic_fallback"

    high_cnt = sum(1 for r in selected if r["priority_tier"] == "High")
    summary = (
        f"Generated {len(selected)} prioritized recommendation(s) "
        f"({high_cnt} High priority) based on Module 1–4 evidence."
    )

    return {
        "status": "success",
        "errors": [],
        "total_recommendations": len(selected),
        "recommendations": selected,
        "summary": summary,
    }
