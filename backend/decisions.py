"""The Decisions page: write a decision down and check it when a newer file arrives."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

import pandas as pd

from backend.analysis import month_rows
from backend.plain_text import money
from business_agent import calculate_kpis
from business_agent.decision_tracker import (
    approve_and_save_decision,
    evaluate_all_decisions,
    load_decisions,
)

GOALS = {"profit": "gross_profit", "sales": "net_revenue", "kept": "profit_margin_pct"}
CHECK_AFTER_DAYS = 30
RESULTS = {
    "succeeded": ("Goal reached", "good", "This can also have other reasons, such as a busy season."),
    "failed": ("Goal not reached", "bad", "Open Problems to see what else is holding your store back."),
}


def _day(value: str) -> str:
    day = date.fromisoformat(value)
    return f"{day.day} {day:%B %Y}"


def save(
    rows: pd.DataFrame,
    metadata: dict[str, Any],
    months: list[str],
    store: Path,
    *,
    title: str,
    goal: str,
    change_pct: float,
    today: date | None = None,
) -> None:
    """Compare with the same months the dashboard calls 'today', so the figures agree."""
    kpis = calculate_kpis(month_rows(rows, months), metadata)
    before = kpis["overall_kpis"].get(GOALS[goal])
    if before is None:
        raise ValueError("Your file has no product cost, so profit cannot be followed. Choose sales instead.")
    if before == 0:
        raise ValueError("There is nothing to compare with yet. Choose another goal.")
    saved = approve_and_save_decision(
        store_path=store,
        decision_title=title,
        reason="Written down on the dashboard",
        decision_date=(today or date.today()).isoformat(),
        target_kpi=GOALS[goal],
        baseline_kpi_result=kpis,
        target_value=before + abs(before) * change_pct / 100,
        min_evaluation_days=CHECK_AFTER_DAYS,
    )
    if saved["status"] != "success":
        raise ValueError("The decision could not be saved. Check what you wrote and try again.")


def _describe(decision: dict[str, Any], result: dict[str, Any], currency: str) -> dict[str, Any]:
    kpi = decision["target_kpi"]
    period = decision["baseline_period"]
    months = period["months_covered"]

    def show(total: float) -> str:
        return f"{total:.1f}" if kpi == "profit_margin_pct" else money(total / months, currency)

    target = show(decision["target_value"])
    after, days = result.get("actual_value"), result.get("actual_days")
    if after is not None and kpi != "profit_margin_pct":
        start, end = (date.fromisoformat(period[key]) for key in ("start_date", "end_date"))
        after = after / days * ((end - start).days + 1)

    label, tone, note = RESULTS.get(result.get("outcome", ""), ("Too early to tell", "neutral", ""))
    if tone == "neutral":
        elapsed = result.get("days_elapsed", 0)
        note = (
            f"Your file has {elapsed} days of orders since then. Add a file with at least {CHECK_AFTER_DAYS}."
            if after is not None
            else "Add a file with product cost to see the result."
            if elapsed >= CHECK_AFTER_DAYS
            else f"Add a file with at least {CHECK_AFTER_DAYS} days of newer orders to see the result."
        )
    words = {
        "gross_profit": f"profit of {target} a month",
        "net_revenue": f"sales of {target} a month",
        "profit_margin_pct": f"keep {target} of every 100 sold",
    }
    return {
        "id": decision["decision_id"],
        "title": decision["decision_title"],
        "writtenOn": f"Written down on {_day(decision['decision_date'])}",
        "goal": words[kpi],
        "before": show(decision["baseline_value"]),
        "after": "Waiting" if after is None else show(after),
        "result": label,
        "tone": tone,
        "note": note,
    }


def show_all(
    kpis: dict[str, Any], rows: pd.DataFrame, metadata: dict[str, Any], store: Path, currency: str
) -> list[dict[str, Any]]:
    """Every decision with its result in this file, newest first."""
    checked = evaluate_all_decisions(
        kpis, store_path=store, future_validated_df=rows, future_metadata=metadata
    )["evaluations"]
    return [_describe(d, r, currency) for d, r in zip(load_decisions(store), checked)][::-1]
