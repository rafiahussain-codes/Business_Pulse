"""Decision totals must be compared over equal-length periods."""

from __future__ import annotations

import pandas as pd
import pytest

from business_agent.decision_tracker import build_decision_record, evaluate_decision
from business_agent.kpi_calculator import calculate_kpis

META = {
    "file_name": "s.csv",
    "analysis_readiness": "ready",
    "final_quality_check_passed": True,
    "discount_metadata": {"source_column": "discount", "unit": "percentage"},
}


def _daily(start: str, days: int, qty: int) -> pd.DataFrame:
    dates = pd.date_range(start, periods=days).strftime("%Y-%m-%d")
    return pd.DataFrame(
        {
            "order_id": [f"{d}-{qty}" for d in dates],
            "order_date": dates,
            "product_id": "P1",
            "product_name": "Alpha",
            "category": "Tech",
            "quantity": qty,
            "unit_price": 100.0,
            "unit_cost": 50.0,
            "discount": 0.0,
            "order_status": "completed",
        }
    )


@pytest.mark.parametrize(
    ("after_qty", "outcome"), [(20, "succeeded"), (10, "failed"), (5, "failed")]
)
def test_short_post_period_is_compared_like_for_like(after_qty: int, outcome: str) -> None:
    before = _daily("2025-01-01", 300, 10)  # ends 2025-10-27
    built = build_decision_record(
        decision_title="Grow",
        reason="r",
        decision_date="2025-10-27",
        target_kpi="net_revenue",
        baseline_kpi_result=calculate_kpis(before, META),
        target_change_pct=5.0,
    )
    full = pd.concat([before, _daily("2025-10-28", 45, after_qty)], ignore_index=True)
    result = evaluate_decision(
        built["decision"],
        calculate_kpis(full, META),
        future_validated_df=full,
        future_metadata=META,
    )
    assert result["outcome"] == outcome
    assert result["baseline_value"] == 45_000.0
    assert result["target_value"] == 47_250.0
    assert result["comparison_basis"] == "scaled_to_equal_days"
