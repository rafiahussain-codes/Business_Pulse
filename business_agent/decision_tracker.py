"""Module 06: Decision Tracking Module for BusinessPulse Analytics (Agent 2).

Allows business owners to approve and persist business decisions with baseline
KPIs, target goals, dates, and rationale, and later evaluate whether actual
performance succeeded, failed, or needs more time.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd

from business_agent.kpi_calculator import calculate_kpis
from config import DEFAULT_REPORTS_DIR

logger = logging.getLogger(__name__)

DEFAULT_DECISIONS_STORE: Path = DEFAULT_REPORTS_DIR / "decisions_ledger.json"

SUPPORTED_TARGET_KPIS: tuple[str, ...] = (
    "net_revenue",
    "gross_profit",
    "profit_margin_pct",
    "average_order_value",
    "total_discounts",
)

# Totals that grow with the length of the period, so they are only comparable per day.
CUMULATIVE_KPIS: frozenset[str] = frozenset({"net_revenue", "gross_profit", "total_discounts"})

SUPPORTED_SCOPES: tuple[str, ...] = ("entire_business", "product", "category")
SUPPORTED_DIRECTIONS: tuple[str, ...] = ("increase", "decrease")


def _parse_iso_date(date_str: str) -> datetime | None:
    try:
        return datetime.strptime(str(date_str).strip(), "%Y-%m-%d")
    except ValueError:
        return None


def _extract_scoped_kpis(
    kpi_result: dict[str, Any],
    scope: str,
    entity_id: str | None,
) -> dict[str, Any] | None:
    if not isinstance(kpi_result, dict) or kpi_result.get("status") != "success":
        return None

    if scope == "entire_business":
        return dict(kpi_result.get("overall_kpis", {}))

    if scope == "product" and entity_id:
        for prod in kpi_result.get("product_kpis", {}).get("by_product", []):
            if str(prod.get("product_id")) == str(entity_id):
                return dict(prod)
        return None

    if scope == "category" and entity_id:
        for cat in kpi_result.get("category_kpis", []):
            if str(cat.get("category")).lower() == str(entity_id).lower():
                return dict(cat)
        return None

    return None


def load_decisions(store_path: str | Path = DEFAULT_DECISIONS_STORE) -> list[dict[str, Any]]:
    """Load all saved business decisions from the JSON ledger."""
    path = Path(store_path)
    if not path.exists():
        return []
    raw = path.read_text(encoding="utf-8").strip()
    if not raw:
        return []
    data = json.loads(raw)
    return data if isinstance(data, list) else []


def _save_decisions(decisions: list[dict[str, Any]], store_path: str | Path) -> None:
    path = Path(store_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(decisions, indent=2), encoding="utf-8")


def get_decision(
    decision_id: str,
    store_path: str | Path = DEFAULT_DECISIONS_STORE,
) -> dict[str, Any] | None:
    """Retrieve a single saved decision by ID."""
    for dec in load_decisions(store_path):
        if dec.get("decision_id") == decision_id:
            return dec
    return None


def build_decision_record(
    *,
    decision_title: str,
    reason: str,
    decision_date: str,
    target_kpi: str,
    baseline_kpi_result: dict[str, Any],
    target_value: float | None = None,
    target_change_pct: float | None = None,
    target_direction: str | None = None,
    scope: str = "entire_business",
    entity_id: str | None = None,
    min_evaluation_days: int = 30,
    source_recommendation_id: str | None = None,
    decision_id: str = "DEC-001",
) -> dict[str, Any]:
    """Validate and build a decision record without persisting it."""
    errors: list[str] = []

    if not str(decision_title).strip():
        errors.append("decision_title is required.")
    if not str(reason).strip():
        errors.append("reason is required.")
    if _parse_iso_date(decision_date) is None:
        errors.append(f"Invalid decision_date {decision_date!r}. Expected YYYY-MM-DD.")
    if target_kpi not in SUPPORTED_TARGET_KPIS:
        errors.append(
            f"Unsupported target_kpi {target_kpi!r}. Allowed: {SUPPORTED_TARGET_KPIS}."
        )
    if scope not in SUPPORTED_SCOPES:
        errors.append(f"Unsupported scope {scope!r}. Allowed: {SUPPORTED_SCOPES}.")
    if scope in ("product", "category") and not entity_id:
        errors.append(f"entity_id is required when scope is {scope!r}.")
    if target_value is None and target_change_pct is None:
        errors.append("Provide either target_value or target_change_pct.")
    if min_evaluation_days < 1:
        errors.append("min_evaluation_days must be >= 1.")

    direction = target_direction or ("decrease" if target_kpi == "total_discounts" else "increase")
    if direction not in SUPPORTED_DIRECTIONS:
        errors.append(f"Invalid target_direction {direction!r}. Allowed: {SUPPORTED_DIRECTIONS}.")

    baseline_kpis = _extract_scoped_kpis(baseline_kpi_result, scope, entity_id)
    if baseline_kpis is None:
        errors.append(
            f"Could not extract baseline KPIs for scope={scope!r}, entity_id={entity_id!r}."
        )

    if errors:
        return {"status": "error", "errors": errors, "decision": None}

    assert baseline_kpis is not None
    baseline_metric = baseline_kpis.get(target_kpi)
    if baseline_metric is None:
        return {
            "status": "error",
            "errors": [f"Baseline KPI '{target_kpi}' is None/unavailable in baseline_kpi_result."],
            "decision": None,
        }

    baseline_val = round(float(baseline_metric), 2)
    if target_value is not None:
        resolved_target = round(float(target_value), 2)
    else:
        assert target_change_pct is not None
        if target_kpi == "profit_margin_pct":
            resolved_target = round(baseline_val + float(target_change_pct), 2)
        else:
            resolved_target = round(baseline_val * (1.0 + float(target_change_pct) / 100.0), 2)

    record: dict[str, Any] = {
        "decision_id": decision_id,
        "status": "approved",
        "decision_title": str(decision_title).strip(),
        "reason": str(reason).strip(),
        "decision_date": str(decision_date).strip(),
        "scope": scope,
        "entity_id": str(entity_id).strip() if entity_id is not None else None,
        "target_kpi": target_kpi,
        "target_direction": direction,
        "baseline_value": baseline_val,
        "target_value": resolved_target,
        "min_evaluation_days": int(min_evaluation_days),
        "source_recommendation_id": source_recommendation_id,
        "baseline_period": baseline_kpi_result.get("metadata", {}).get("reporting_period"),
        "baseline_kpis": baseline_kpis,
    }

    return {"status": "success", "errors": [], "decision": record}


def approve_and_save_decision(
    *,
    store_path: str | Path = DEFAULT_DECISIONS_STORE,
    **fields: Any,
) -> dict[str, Any]:
    """Build a decision (see build_decision_record) and append it to the JSON ledger."""
    existing = load_decisions(store_path)
    result = build_decision_record(decision_id=f"DEC-{len(existing) + 1:03d}", **fields)
    if result["status"] == "success":
        record = result["decision"]
        existing.append(record)
        _save_decisions(existing, store_path)
        logger.info("Saved approved decision %s: %s", record["decision_id"], record["decision_title"])
    return result


def _period_days(period: dict[str, Any] | None) -> int | None:
    """Inclusive number of calendar days in a reporting period."""
    start = _parse_iso_date((period or {}).get("start_date") or "")
    end = _parse_iso_date((period or {}).get("end_date") or "")
    if start is None or end is None or end < start:
        return None
    return (end - start).days + 1


def evaluate_decision(
    decision: dict[str, Any],
    future_kpi_result: dict[str, Any],
    *,
    future_validated_df: pd.DataFrame | None = None,
    future_metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compare future actual performance against a saved decision's baseline and target.

    Returns outcome: 'succeeded', 'failed', or 'needs_more_time'.
    """
    if not isinstance(decision, dict) or not decision.get("decision_id"):
        return {"status": "error", "errors": ["Invalid decision record."]}
    if not isinstance(future_kpi_result, dict) or future_kpi_result.get("status") != "success":
        return {"status": "error", "errors": ["Valid future_kpi_result is required."]}

    dec_dt = _parse_iso_date(decision["decision_date"])
    if dec_dt is None:
        return {"status": "error", "errors": ["Decision has invalid decision_date."]}

    period = future_kpi_result.get("metadata", {}).get("reporting_period", {})
    end_date_str = period.get("end_date")
    end_dt = _parse_iso_date(end_date_str) if end_date_str else None
    min_days = int(decision.get("min_evaluation_days", 30))

    if end_dt is None or end_dt <= dec_dt:
        return {
            "status": "success",
            "decision_id": decision["decision_id"],
            "decision_title": decision["decision_title"],
            "outcome": "needs_more_time",
            "days_elapsed": 0,
            "min_evaluation_days": min_days,
            "baseline_value": decision["baseline_value"],
            "target_value": decision["target_value"],
            "actual_value": None,
            "change_from_baseline": None,
            "pct_change_from_baseline": None,
            "summary": (
                f"Decision '{decision['decision_title']}' needs more time: no data after "
                f"decision date {decision['decision_date']}."
            ),
            "limitations": [
                "Post-decision performance data has not yet been uploaded."
            ],
        }

    days_elapsed = (end_dt - dec_dt).days

    # If future_validated_df is provided, evaluate strictly on post-decision rows via Module 01.
    eval_kpi_result = future_kpi_result
    actual_days = _period_days(period)
    if future_validated_df is not None and future_metadata is not None:
        dates = pd.to_datetime(future_validated_df["order_date"], format="%Y-%m-%d", errors="coerce")
        post_df = future_validated_df.loc[dates > dec_dt].copy()
        if post_df.empty:
            return {
                "status": "success",
                "decision_id": decision["decision_id"],
                "decision_title": decision["decision_title"],
                "outcome": "needs_more_time",
                "days_elapsed": days_elapsed,
                "min_evaluation_days": min_days,
                "baseline_value": decision["baseline_value"],
                "target_value": decision["target_value"],
                "actual_value": None,
                "change_from_baseline": None,
                "pct_change_from_baseline": None,
                "summary": (
                    f"Decision '{decision['decision_title']}' needs more time: 0 post-decision rows found."
                ),
                "limitations": ["No sales rows dated after decision_date."],
            }
        eval_kpi_result = calculate_kpis(post_df, future_metadata)
        actual_days = days_elapsed

    actual_kpis = _extract_scoped_kpis(
        eval_kpi_result, decision["scope"], decision.get("entity_id")
    )
    actual_val = actual_kpis.get(decision["target_kpi"]) if actual_kpis else None

    if actual_val is None:
        return {
            "status": "success",
            "decision_id": decision["decision_id"],
            "decision_title": decision["decision_title"],
            "outcome": "needs_more_time",
            "days_elapsed": days_elapsed,
            "min_evaluation_days": min_days,
            "baseline_value": decision["baseline_value"],
            "target_value": decision["target_value"],
            "actual_value": None,
            "change_from_baseline": None,
            "pct_change_from_baseline": None,
            "summary": (
                f"Decision '{decision['decision_title']}' needs more time: target KPI "
                f"'{decision['target_kpi']}' unavailable for the evaluated scope."
            ),
            "limitations": ["Scoped KPI could not be computed in the post-decision dataset."],
        }

    baseline_val = float(decision["baseline_value"])
    target_val = float(decision["target_value"])
    actual_num = round(float(actual_val), 2)

    # Scale period totals to the length of the evaluated window; ratios need no scaling.
    baseline_days = _period_days(decision.get("baseline_period"))
    scaled = (
        decision["target_kpi"] in CUMULATIVE_KPIS
        and baseline_days is not None
        and actual_days is not None
        and baseline_days != actual_days
    )
    original_baseline, original_target = baseline_val, target_val
    if scaled:
        factor = actual_days / baseline_days
        baseline_val = round(baseline_val * factor, 2)
        target_val = round(target_val * factor, 2)
    diff = round(actual_num - baseline_val, 2)
    pct_chg = (
        round((diff / abs(baseline_val)) * 100.0, 2)
        if baseline_val != 0
        else None
    )

    direction = decision["target_direction"]
    target_met = (
        actual_num >= target_val if direction == "increase" else actual_num <= target_val
    )

    if days_elapsed < min_days:
        outcome = "needs_more_time"
        summary = (
            f"Decision '{decision['decision_title']}' needs more time: only {days_elapsed} day(s) "
            f"elapsed (minimum {min_days} days required). Current {decision['target_kpi']}={actual_num:,.2f} "
            f"vs target {target_val:,.2f}."
        )
    elif target_met:
        outcome = "succeeded"
        summary = (
            f"Decision '{decision['decision_title']}' succeeded: {decision['target_kpi']} moved from "
            f"{baseline_val:,.2f} to {actual_num:,.2f} ({diff:+,.2f}), meeting target {target_val:,.2f}."
        )
    else:
        outcome = "failed"
        summary = (
            f"Decision '{decision['decision_title']}' did not meet target after {days_elapsed} days: "
            f"{decision['target_kpi']} is {actual_num:,.2f} (baseline {baseline_val:,.2f}, target {target_val:,.2f})."
        )

    return {
        "status": "success",
        "decision_id": decision["decision_id"],
        "decision_title": decision["decision_title"],
        "scope": decision["scope"],
        "entity_id": decision.get("entity_id"),
        "target_kpi": decision["target_kpi"],
        "decision_date": decision["decision_date"],
        "outcome": outcome,
        "days_elapsed": days_elapsed,
        "min_evaluation_days": min_days,
        "baseline_value": baseline_val,
        "target_value": target_val,
        "actual_value": actual_num,
        "change_from_baseline": diff,
        "pct_change_from_baseline": pct_chg,
        "summary": summary,
        "original_baseline_value": original_baseline,
        "original_target_value": original_target,
        "baseline_days": baseline_days,
        "actual_days": actual_days,
        "comparison_basis": "scaled_to_equal_days" if scaled else "direct",
        "limitations": [
            "Observed KPI changes are associated with the post-decision period and do not prove exclusive causation."
        ]
        + (
            [
                f"Baseline and target were scaled from {baseline_days} to {actual_days} days "
                "for a like-for-like comparison; seasonality is not adjusted."
            ]
            if scaled
            else []
        ),
    }


def evaluate_all_decisions(
    future_kpi_result: dict[str, Any],
    *,
    store_path: str | Path = DEFAULT_DECISIONS_STORE,
    future_validated_df: pd.DataFrame | None = None,
    future_metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Evaluate all saved decisions in the ledger against new actual performance."""
    decisions = load_decisions(store_path)
    if not decisions:
        return {
            "status": "success",
            "total_decisions": 0,
            "outcomes": {"succeeded": 0, "failed": 0, "needs_more_time": 0},
            "evaluations": [],
            "summary": "No saved decisions found in the decision ledger.",
        }

    evals = [
        evaluate_decision(
            dec,
            future_kpi_result,
            future_validated_df=future_validated_df,
            future_metadata=future_metadata,
        )
        for dec in decisions
    ]
    counts = {
        key: sum(1 for e in evals if e.get("outcome") == key)
        for key in ("succeeded", "failed", "needs_more_time")
    }
    return {
        "status": "success",
        "total_decisions": len(evals),
        "outcomes": counts,
        "evaluations": evals,
        "summary": (
            f"Evaluated {len(evals)} decision(s): {counts['succeeded']} succeeded, "
            f"{counts['failed']} failed, {counts['needs_more_time']} need(s) more time."
        ),
    }
