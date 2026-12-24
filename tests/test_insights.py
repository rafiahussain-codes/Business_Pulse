"""The advice must be about what is happening now, for the right reason and amount."""

from __future__ import annotations

from typing import Any

import pandas as pd
import pytest

from business_agent import (
    calculate_kpis,
    detect_performance_issues,
    generate_recommendations,
    investigate_root_causes,
)

META = {
    "file_name": "s.csv",
    "analysis_readiness": "ready",
    "final_quality_check_passed": True,
    "discount_metadata": {"source_column": "discount_pct", "unit": "percentage"},
}


def store(changes: dict[str, dict[str, float]] | None = None, channel_returns: bool = False) -> pd.DataFrame:
    """18 steady months, 2025-01 to 2026-06; `changes` overrides values per month."""
    rows = []
    for month in pd.period_range("2025-01", "2026-06", freq="M").astype(str):
        values = {"price": 1000.0, "cost": 500.0, "discount": 5.0, "per_day": 2.0} | (changes or {}).get(month, {})
        for day in range(1, 29):
            for n in range(int(values["per_day"])):
                bad = channel_returns and n == 1 and day % 3 == 0
                rows.append(
                    {
                        "order_id": f"{month}-{day}-{n}", "order_date": f"{month}-{day:02d}",
                        "product_id": f"P{n}", "product_name": f"Item {n}", "category": "All",
                        "quantity": 1, "unit_price": values["price"], "unit_cost": values["cost"],
                        "discount": values["discount"], "order_status": "Returned" if bad else "Delivered",
                        "sales_channel": "Market" if n else "Web",
                    }
                )
    return pd.DataFrame(rows)


def analyse(df: pd.DataFrame) -> dict[str, Any]:
    kpi = calculate_kpis(df, META)
    detection = detect_performance_issues(kpi, validated_df=df, generate_charts=False)
    causes = investigate_root_causes(df, kpi, detection, generate_charts=False)
    advice = generate_recommendations(df, META, kpi, detection, causes)
    assert causes["status"] == advice["status"] == "success"
    return {"kpi": kpi, "detection": detection, "causes": causes, "advice": advice["recommendations"]}


LATEST = ("2026-04", "2026-05", "2026-06")


def test_steady_store_gets_no_alarm() -> None:
    result = analyse(store())
    assert not [i for i in result["detection"]["issues"] if i["severity"] != "Informational"]
    assert result["advice"] == []


def test_cost_increase_is_named_with_the_exact_monthly_loss() -> None:
    result = analyse(store({m: {"cost": 600.0} for m in LATEST}))
    top = result["advice"][0]
    assert top["action_type"] == "offset_cost_increase"
    assert top["estimated_profit_impact"] == pytest.approx(56 * 100)  # 56 units a month x 100 more each
    assert not any(r["action_type"] == "roll_back_discounts" for r in result["advice"])


def test_discount_increase_is_named_with_the_exact_monthly_loss() -> None:
    result = analyse(store({m: {"discount": 20.0} for m in LATEST}))
    top = result["advice"][0]
    assert top["action_type"] == "roll_back_discounts"
    assert top["estimated_profit_impact"] == pytest.approx(56 * 150)


def test_margin_drivers_add_up_to_the_change() -> None:
    df = store({m: {"cost": 580.0, "discount": 12.0, "price": 1040.0} for m in LATEST})
    recent = analyse(df)["detection"]["recent_performance"]
    change = recent["recent"]["profit_margin_pct"] - recent["baseline"]["profit_margin_pct"]
    assert sum(d["margin_effect_points"] for d in recent["margin_drivers"]) == pytest.approx(change, abs=0.03)
    assert recent["basis"] == "same_months_last_year"


def test_old_dip_is_history_not_an_active_problem() -> None:
    issues = analyse(store({"2025-06": {"per_day": 1.0}}))["detection"]["issues"]
    dips = [i for i in issues if i["affected_entity"] == "2025-05 -> 2025-06"]
    assert dips
    assert all(i["is_past"] and i["severity"] == "Informational" for i in dips)
    assert len([i for i in dips if "Revenue" in i["issue_name"] or "Volume" in i["issue_name"] or "Units" in i["issue_name"]]) == 1


def test_returns_advice_says_how_to_find_the_reason() -> None:
    advice = analyse(store(channel_returns=True))["advice"]
    returns = [r for r in advice if r["action_type"] == "reduce_returns"]
    assert returns and "customers" in returns[0]["recommended_actions"][0]


def test_channel_estimate_covers_only_that_channel() -> None:
    df = store()
    weak = df["sales_channel"] == "Market"
    df.loc[weak, "discount"] = 30.0
    result = analyse(df)
    monthly_profit = result["kpi"]["overall_kpis"]["gross_profit"] / 18
    scoped = [r for r in result["advice"] if r["business_area"] == "channel" and r["estimated_profit_impact"]]
    assert scoped
    market_gross = 28 * 1000
    for rec in scoped:
        assert rec["estimated_profit_impact"] <= market_gross * 0.15 + 0.01 < monthly_profit


def test_buying_different_products_is_not_reported_as_higher_costs() -> None:
    df = store()
    costly = df["product_id"] == "P1"
    df.loc[costly, ["unit_price", "unit_cost"]] = [3000.0, 2700.0]
    # In the last month, far more of the costly item is sold; no price or cost changes.
    df.loc[costly & (df["order_date"] >= "2026-06"), "quantity"] = 6
    result = analyse(df)
    reasons = [f for i in result["causes"]["investigations"] for f in i["possible_contributing_factors"]]
    assert reasons
    assert not any("Higher unit costs" in f or "Lower average selling" in f for f in reasons)
    assert not any(i["issue_name"] == "Product Costs Have Risen" for i in result["detection"]["issues"])


def test_each_recent_driver_gives_its_own_reason() -> None:
    result = analyse(store({m: {"cost": 600.0, "discount": 20.0} for m in LATEST}))
    reasons = {
        i["original_detected_problem"]: " ".join(i["possible_contributing_factors"])
        for i in result["causes"]["investigations"]
    }
    assert "Discounts" in reasons["Discounts Have Increased"] and "costs" not in reasons["Discounts Have Increased"]
    assert "costs" in reasons["Product Costs Have Risen"] and "Discounts" not in reasons["Product Costs Have Risen"]
