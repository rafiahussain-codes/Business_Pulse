"""How is the store doing now, and what changed its profit margin?

Compares the latest complete months with the same months a year earlier (or with
the months just before, when there is not enough history) and splits the margin
change exactly into product mix, selling price, discounts and unit cost.
"""

from __future__ import annotations

from typing import Any

import pandas as pd

RECENT_MONTHS = 3
MIN_ORDERS_PER_WINDOW = 10
MIN_DRIVER_POINTS = 1.0


def _shift_year(month: str) -> str:
    return f"{int(month[:4]) - 1}{month[4:]}"


def choose_windows(months: list[str]) -> tuple[list[str], list[str], str] | None:
    """Return (recent, baseline, basis) or None when there is too little history."""
    size = min(RECENT_MONTHS, len(months) // 2)
    if size == 0:
        return None
    recent = months[-size:]
    last_year = [_shift_year(m) for m in recent]
    if set(last_year) <= set(months):
        return recent, last_year, "same_months_last_year"
    return recent, months[-2 * size:-size], "previous_months"


def _totals(rows: pd.DataFrame, months: int, cost_available: bool) -> dict[str, Any]:
    revenue = float(rows["net_revenue"].sum())
    gross = float(rows["gross_sales"].sum())
    profit = float(rows["gross_profit"].sum()) if cost_available else None
    return {
        "net_revenue": round(revenue, 2),
        "gross_profit": round(profit, 2) if profit is not None else None,
        "profit_margin_pct": round(profit / revenue * 100, 2) if profit is not None and revenue > 0 else None,
        "discount_rate_pct": round(float(rows["discount_amount"].sum()) / gross * 100, 2) if gross > 0 else None,
        "orders": int(rows["order_id"].nunique()),
        "units": int(rows["quantity"].sum()),
        "net_revenue_per_month": round(revenue / months, 2),
        "gross_profit_per_month": round(profit / months, 2) if profit is not None else None,
    }


def _per_product(rows: pd.DataFrame) -> pd.DataFrame:
    sums = rows.groupby("product_id")[["quantity", "gross_sales", "discount_amount", "line_cost"]].sum()
    return pd.DataFrame(
        {
            "units": sums["quantity"],
            "price": sums["gross_sales"] / sums["quantity"],
            "discount": (sums["discount_amount"] / sums["gross_sales"]).where(sums["gross_sales"] > 0, 0.0),
            "cost": sums["line_cost"] / sums["quantity"],
        }
    )


def margin_drivers(base_rows: pd.DataFrame, recent_rows: pd.DataFrame, months: int) -> list[dict[str, Any]]:
    """Split the margin change into mix, price, discount and cost effects.

    Inputs are swapped from old to new one at a time using the products sold recently,
    so the effects always add up to the full change. Products with no earlier sales
    have no old price or cost and are counted under product mix.
    """
    old, new = _per_product(base_rows), _per_product(recent_rows)
    old = old.reindex(new.index)
    old = old.where(old["units"].notna(), new)
    units = new["units"]

    def margin(price: pd.Series, discount: pd.Series, cost: pd.Series) -> float | None:
        revenue = float((units * price * (1 - discount)).sum())
        return (1 - float((units * cost).sum()) / revenue) * 100 if revenue > 0 else None

    base_all = _per_product(base_rows)
    base_revenue = float((base_all["units"] * base_all["price"] * (1 - base_all["discount"])).sum())
    if base_revenue <= 0:
        return []
    start = (1 - float((base_all["units"] * base_all["cost"]).sum()) / base_revenue) * 100
    steps = [
        start,
        margin(old["price"], old["discount"], old["cost"]),
        margin(new["price"], old["discount"], old["cost"]),
        margin(new["price"], new["discount"], old["cost"]),
        margin(new["price"], new["discount"], new["cost"]),
    ]
    if any(step is None for step in steps):
        return []

    money = {
        "product_mix": None,
        "selling_price": float((units * (new["price"] - old["price"]) * (1 - old["discount"])).sum()),
        "discounts": -float((units * new["price"] * (new["discount"] - old["discount"])).sum()),
        "unit_cost": -float((units * (new["cost"] - old["cost"])).sum()),
    }
    old_cost, new_cost = float((units * old["cost"]).sum()), float((units * new["cost"]).sum())
    drivers = []
    for index, name in enumerate(money):
        item: dict[str, Any] = {
            "driver": name,
            "margin_effect_points": round(steps[index + 1] - steps[index], 2) + 0.0,
            "profit_effect_per_month": round(money[name] / months, 2) + 0.0 if money[name] is not None else None,
        }
        if name == "unit_cost":
            raised = new["cost"] > old["cost"] * 1.01
            item["products_affected"] = int(raised.sum())
            item["products_total"] = int(len(new))
            item["change_pct"] = round((new_cost / old_cost - 1) * 100, 2) if old_cost > 0 else None
        drivers.append(item)
    return drivers


def analyze_recent_performance(
    delivered_rows: pd.DataFrame | None,
    complete_months: list[str],
    *,
    cost_available: bool,
) -> dict[str, Any] | None:
    """Compare the latest complete months with a fair baseline."""
    if delivered_rows is None or delivered_rows.empty:
        return None
    windows = choose_windows(complete_months)
    if windows is None:
        return None
    recent, baseline, basis = windows
    recent_rows = delivered_rows[delivered_rows["order_month"].isin(recent)]
    base_rows = delivered_rows[delivered_rows["order_month"].isin(baseline)]
    if min(recent_rows["order_id"].nunique(), base_rows["order_id"].nunique()) < MIN_ORDERS_PER_WINDOW:
        return None

    return {
        "recent_months": recent,
        "baseline_months": baseline,
        "basis": basis,
        "basis_label": "the same months last year" if basis == "same_months_last_year" else "the months just before",
        "recent": _totals(recent_rows, len(recent), cost_available),
        "baseline": _totals(base_rows, len(baseline), cost_available),
        "margin_drivers": margin_drivers(base_rows, recent_rows, len(recent)) if cost_available else [],
    }


def add_recent_issues(recent: dict[str, Any], builder: Any, thresholds: dict[str, Any]) -> bool:
    """Report what changed recently. Returns True when a margin decline was reported."""
    now, before, basis = recent["recent"], recent["baseline"], recent["basis_label"]
    months, cur = len(recent["recent_months"]), builder.currency
    period = f"{recent['recent_months'][0]} to {recent['recent_months'][-1]}"
    store = {
        "business_area": "overall",
        "affected_entity": f"Last {months} month(s): {period}",
        "thresholds": thresholds,
        # Judge size against the recent period, not the full history.
        "severity_base": (now["net_revenue_per_month"], before["gross_profit_per_month"]),
    }

    revenue_gap = now["net_revenue_per_month"] - before["net_revenue_per_month"]
    revenue_change = revenue_gap / before["net_revenue_per_month"] * 100 if before["net_revenue_per_month"] > 0 else 0.0
    if revenue_change < -float(thresholds["revenue_decline_warning_pct"]):
        builder.add_impact_issue(
            issue_name="Recent Revenue Is Down",
            current_value=now["net_revenue_per_month"],
            previous_value=before["net_revenue_per_month"],
            percentage_change=round(revenue_change, 2),
            detection_rule=f"Monthly revenue compared with {basis}",
            candidate_severity="Critical" if revenue_change < -float(thresholds["revenue_decline_critical_pct"]) else "Warning",
            explanation=(
                f"Sales averaged {now['net_revenue_per_month']:,.0f} {cur} a month, compared with "
                f"{before['net_revenue_per_month']:,.0f} {cur} in {basis} ({revenue_change:+.1f}%)."
            ),
            money_impact=abs(revenue_gap),
            conflict_tags={"overall_revenue"},
            **store,
        )

    if now["profit_margin_pct"] is None or before["profit_margin_pct"] is None:
        return False
    drop = before["profit_margin_pct"] - now["profit_margin_pct"]
    if drop < float(thresholds["margin_decline_warning_pts"]):
        return False
    severity = "Critical" if drop >= float(thresholds["margin_decline_critical_pts"]) else "Warning"
    builder.add_impact_issue(
        issue_name="Recent Profit Margin Is Down",
        current_value=now["profit_margin_pct"],
        previous_value=before["profit_margin_pct"],
        percentage_change=round(-drop, 2),
        detection_rule=f"Profit margin compared with {basis}",
        candidate_severity=severity,
        explanation=(
            f"You now keep {now['profit_margin_pct']:.1f} {cur} of every 100 {cur} sold, compared with "
            f"{before['profit_margin_pct']:.1f} in {basis}. That is about "
            f"{drop / 100 * now['net_revenue_per_month']:,.0f} {cur} less profit each month."
        ),
        money_impact=drop / 100 * now["net_revenue_per_month"],
        conflict_tags={"overall_margin", "overall_profit"},
        **store,
    )
    for driver in recent["margin_drivers"]:
        points, lost = driver["margin_effect_points"], driver["profit_effect_per_month"]
        if points > -MIN_DRIVER_POINTS or lost is None or lost >= 0:
            continue
        if driver["driver"] == "unit_cost":
            name, current, previous, change = "Product Costs Have Risen", driver["change_pct"], None, driver["change_pct"]
            text = (
                f"Buying costs are {driver['change_pct']:.1f}% higher than in {basis} for the same products "
                f"({driver['products_affected']} of {driver['products_total']} products went up)."
            )
        elif driver["driver"] == "discounts":
            name, current, previous = "Discounts Have Increased", now["discount_rate_pct"], before["discount_rate_pct"]
            change = round(current - previous, 2)
            text = f"Discounts now take {current:.1f}% of gross sales, compared with {previous:.1f}% in {basis}."
        else:
            name, current, previous, change = "Selling Prices Have Fallen", None, None, None
            text = f"The same products are being sold at lower list prices than in {basis}."
        builder.add_impact_issue(
            issue_name=name,
            current_value=current,
            previous_value=previous,
            percentage_change=change,
            detection_rule=f"Margin change split into mix, price, discount and cost, compared with {basis}",
            candidate_severity=severity,
            explanation=(
                f"{text} This took {abs(points):.1f} points off your margin, about {abs(lost):,.0f} {cur} "
                "of profit each month."
            ),
            money_impact=abs(lost),
            conflict_tags={"overall_margin", "overall_profit", f"driver:{driver['driver']}"},
            **store,
        )
        builder.issues[-1]["driver"] = driver
    return True


def focus_on_current_problems(builder: Any, recent_months: list[str], margin_reported: bool) -> None:
    """Keep old monthly dips as history and remove repeats of the same drop."""
    revenue_drops = {i["affected_entity"] for i in builder.issues if i["issue_name"] == "Month-over-Month Revenue Decline"}
    kept = []
    for issue, tags in zip(builder.issues, builder.issue_tags):
        name, entity = issue["issue_name"], str(issue["affected_entity"])
        if name in ("Monthly Order Volume Decline", "Monthly Units Sold Decline") and entity in revenue_drops:
            continue  # Same drop, already reported as revenue.
        if issue["business_area"] == "monthly" and entity[-7:] not in recent_months:
            issue["severity"] = "Informational"
            issue["is_past"] = True
        elif margin_reported and name in (
            "Gradual Profit Margin Decline",
            "Profit Margin Declining",
            "Profit Margin Declining vs Earlier Periods",
            "Month-over-Month Margin Decline",
        ):
            issue["severity"] = "Informational"
        issue.setdefault("is_past", False)
        kept.append((issue, tags))
    builder.issues = [k[0] for k in kept]
    builder.issue_tags = [k[1] for k in kept]
