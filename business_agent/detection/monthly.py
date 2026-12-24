"""Detects unusual months and month-over-month declines."""

from __future__ import annotations

from typing import Any

from business_agent.detection.common import fmt_money, safe_rate_pct
from business_agent.detection.issues import IssueBuilder, add_good_news_candidate
from business_agent.safe_math import safe_pct_change


def detect_monthly_performance(
    kpi_result: dict[str, Any],
    thresholds: dict[str, Any],
    builder: IssueBuilder,
    good_news_candidates: list[dict[str, Any]],
    *,
    complete_months: list[dict[str, Any]] | None = None,
) -> None:
    """Detect month-over-month revenue, profit, margin, discount-rate (% gross), and volume shifts."""
    months = complete_months if complete_months is not None else kpi_result.get("monthly_kpis", [])
    if len(months) < int(thresholds["min_months_for_trend"]):
        return

    cur = builder.currency
    mom_rev_drops = 0
    mom_margin_drops = 0

    for idx in range(len(months)):
        curr_m = months[idx]
        curr_disc_rate = safe_rate_pct(curr_m["discount_amount"], curr_m["gross_sales"])

        # Absolute high monthly discount rate (% of gross sales)
        if curr_disc_rate is not None and curr_disc_rate >= float(thresholds["high_overall_discount_rate_pct"]):
            builder.add_impact_issue(
                issue_name="High Monthly Discount Rate",
                business_area="monthly",
                affected_entity=curr_m["month"],
                current_value=curr_disc_rate,
                previous_value=None,
                percentage_change=None,
                detection_rule=f"Monthly discounts reached {thresholds['high_overall_discount_rate_pct']:.0f}%+ of gross sales",
                candidate_severity="Warning",
                explanation=(
                    f"In {curr_m['month']}, discounts took up {curr_disc_rate:.2f}% of gross sales "
                    f"({fmt_money(curr_m['discount_amount'], cur)})."
                ),
                money_impact=curr_m["discount_amount"],
                thresholds=thresholds,
                conflict_tags={"overall_discount", f"month:{curr_m['month']}"},
            )

        if idx == 0:
            continue

        prev_m = months[idx - 1]
        pair = f"{prev_m['month']} -> {curr_m['month']}"
        rev_diff = abs(float(curr_m["net_revenue"]) - float(prev_m["net_revenue"]))

        # 1. Month-over-month revenue drop
        rev_chg = safe_pct_change(curr_m["net_revenue"], prev_m["net_revenue"])
        if rev_chg is not None and rev_diff >= float(thresholds["min_material_amount"]):
            if rev_chg < -float(thresholds["revenue_decline_warning_pct"]):
                mom_rev_drops += 1
                cand_sev = (
                    "Critical"
                    if rev_chg < -float(thresholds["revenue_decline_critical_pct"])
                    else "Warning"
                )
                builder.add_impact_issue(
                    issue_name="Month-over-Month Revenue Decline",
                    business_area="monthly",
                    affected_entity=pair,
                    current_value=curr_m["net_revenue"],
                    previous_value=prev_m["net_revenue"],
                    percentage_change=rev_chg,
                    detection_rule=f"Monthly revenue dropped more than {thresholds['revenue_decline_warning_pct']:.0f}% vs prior month",
                    candidate_severity=cand_sev,
                    explanation=(
                        f"Net revenue dropped {abs(rev_chg):.2f}% in {curr_m['month']} "
                        f"({fmt_money(prev_m['net_revenue'], cur)} -> {fmt_money(curr_m['net_revenue'], cur)})."
                    ),
                    money_impact=rev_diff,
                    thresholds=thresholds,
                    conflict_tags={"overall_revenue", f"month:{curr_m['month']}"},
                )

        # 2. Month-over-month profit drop
        if curr_m.get("gross_profit") is not None and prev_m.get("gross_profit") is not None:
            prof_chg = safe_pct_change(curr_m["gross_profit"], prev_m["gross_profit"])
            prof_diff = abs(float(curr_m["gross_profit"]) - float(prev_m["gross_profit"]))
            if prof_chg is not None and prof_diff >= float(thresholds["min_material_amount"]):
                if prof_chg < -float(thresholds["profit_decline_warning_pct"]):
                    cand_sev = (
                        "Critical"
                        if prof_chg < -float(thresholds["profit_decline_critical_pct"])
                        else "Warning"
                    )
                    builder.add_impact_issue(
                        issue_name="Month-over-Month Profit Decline",
                        business_area="monthly",
                        affected_entity=pair,
                        current_value=curr_m["gross_profit"],
                        previous_value=prev_m["gross_profit"],
                        percentage_change=prof_chg,
                        detection_rule=f"Monthly profit dropped more than {thresholds['profit_decline_warning_pct']:.0f}% vs prior month",
                        candidate_severity=cand_sev,
                        explanation=(
                            f"Gross profit dropped {abs(prof_chg):.2f}% in {curr_m['month']} "
                            f"({fmt_money(prev_m['gross_profit'], cur)} -> {fmt_money(curr_m['gross_profit'], cur)})."
                        ),
                        money_impact=prof_diff,
                        thresholds=thresholds,
                        conflict_tags={"overall_profit", f"month:{curr_m['month']}"},
                    )

        # 3. Month-over-month margin decline (for every consecutive month pair)
        curr_margin = curr_m.get("profit_margin_pct")
        prev_margin = prev_m.get("profit_margin_pct")
        if curr_margin is not None and prev_margin is not None:
            margin_delta = round(float(curr_margin) - float(prev_margin), 2)
            margin_impact = (abs(margin_delta) / 100.0) * float(curr_m["net_revenue"])
            if (
                margin_delta < -float(thresholds["margin_decline_warning_pts"])
                and margin_impact >= float(thresholds["min_material_amount"])
            ):
                mom_margin_drops += 1
                cand_sev = (
                    "Critical"
                    if margin_delta < -float(thresholds["margin_decline_critical_pts"])
                    else "Warning"
                )
                builder.add_impact_issue(
                    issue_name="Month-over-Month Margin Decline",
                    business_area="monthly",
                    affected_entity=pair,
                    current_value=curr_margin,
                    previous_value=prev_margin,
                    percentage_change=margin_delta,
                    detection_rule=f"Monthly profit margin dropped more than {thresholds['margin_decline_warning_pts']:.1f} points vs prior month",
                    candidate_severity=cand_sev,
                    explanation=(
                        f"Profit margin dropped {abs(margin_delta):.2f} percentage points in {curr_m['month']} "
                        f"({prev_margin:.2f}% to {curr_margin:.2f}%), putting {fmt_money(margin_impact, cur)} at risk."
                    ),
                    money_impact=margin_impact,
                    thresholds=thresholds,
                    conflict_tags={"overall_margin", f"month:{curr_m['month']}"},
                )

        # 4. Month-over-month discount rate shift (% of gross sales)
        prev_disc_rate = safe_rate_pct(prev_m["discount_amount"], prev_m["gross_sales"])
        if curr_disc_rate is not None and prev_disc_rate is not None:
            rate_delta = round(curr_disc_rate - prev_disc_rate, 2)
            disc_impact = abs(float(curr_m["discount_amount"]) - float(prev_m["discount_amount"]))
            if (
                rate_delta >= float(thresholds["discount_rate_jump_warning_pts"])
                and disc_impact >= float(thresholds["min_material_amount"])
            ):
                cand_sev = (
                    "Critical"
                    if rate_delta >= float(thresholds["discount_rate_jump_critical_pts"])
                    else "Warning"
                )
                builder.add_impact_issue(
                    issue_name="Monthly Discount Rate Increase",
                    business_area="monthly",
                    affected_entity=pair,
                    current_value=curr_disc_rate,
                    previous_value=prev_disc_rate,
                    percentage_change=rate_delta,
                    detection_rule=f"Monthly discount rate jumped +{thresholds['discount_rate_jump_warning_pts']:.1f} points of gross sales",
                    candidate_severity=cand_sev,
                    explanation=(
                        f"Discount rate rose +{rate_delta:.2f} points of gross sales in {curr_m['month']} "
                        f"({prev_disc_rate:.2f}% to {curr_disc_rate:.2f}%), costing {fmt_money(disc_impact, cur)} more."
                    ),
                    money_impact=disc_impact,
                    thresholds=thresholds,
                    conflict_tags={"overall_discount", f"month:{curr_m['month']}"},
                )
            elif (
                rate_delta <= -float(thresholds["discount_rate_jump_warning_pts"])
                and disc_impact >= float(thresholds["min_material_amount"])
            ):
                add_good_news_candidate(
                    good_news_candidates,
                    business_area="monthly",
                    indicator="Monthly Discount Rate Reduced",
                    value=curr_disc_rate,
                    detail=(
                        f"Discount rate dropped {abs(rate_delta):.2f} points of gross sales ({pair}: "
                        f"{prev_disc_rate:.2f}% down to {curr_disc_rate:.2f}%)."
                    ),
                    conflict_tags={"overall_discount", f"month:{curr_m['month']}"},
                )

        # 5. Order & unit volume drops (skip tiny months with < min_orders_for_monthly_check)
        min_m_orders = int(thresholds["min_orders_for_monthly_check"])
        if int(prev_m["orders"]) >= min_m_orders or int(curr_m["orders"]) >= min_m_orders:
            orders_chg = safe_pct_change(float(curr_m["orders"]), float(prev_m["orders"]))
            if orders_chg is not None and abs(int(curr_m["orders"]) - int(prev_m["orders"])) >= 2:
                if orders_chg < -float(thresholds["volume_decline_warning_pct"]):
                    cand_sev = (
                        "Critical"
                        if orders_chg < -float(thresholds["volume_decline_critical_pct"])
                        else "Warning"
                    )
                    builder.add_impact_issue(
                        issue_name="Monthly Order Volume Decline",
                        business_area="monthly",
                        affected_entity=pair,
                        current_value=curr_m["orders"],
                        previous_value=prev_m["orders"],
                        percentage_change=orders_chg,
                        detection_rule=f"Monthly order count dropped more than {thresholds['volume_decline_warning_pct']:.0f}%",
                        candidate_severity=cand_sev,
                        explanation=(
                            f"Order count fell {abs(orders_chg):.2f}% in {curr_m['month']} "
                            f"({prev_m['orders']} to {curr_m['orders']} orders)."
                        ),
                        money_impact=rev_diff if curr_m["net_revenue"] < prev_m["net_revenue"] else 0.0,
                        thresholds=thresholds,
                        conflict_tags={"overall_revenue", f"month:{curr_m['month']}"},
                    )

            units_chg = safe_pct_change(float(curr_m["units_sold"]), float(prev_m["units_sold"]))
            if units_chg is not None and abs(int(curr_m["units_sold"]) - int(prev_m["units_sold"])) >= 2:
                if units_chg < -float(thresholds["volume_decline_warning_pct"]):
                    cand_sev = (
                        "Critical"
                        if units_chg < -float(thresholds["volume_decline_critical_pct"])
                        else "Warning"
                    )
                    builder.add_impact_issue(
                        issue_name="Monthly Units Sold Decline",
                        business_area="monthly",
                        affected_entity=pair,
                        current_value=curr_m["units_sold"],
                        previous_value=prev_m["units_sold"],
                        percentage_change=units_chg,
                        detection_rule=f"Monthly units sold dropped more than {thresholds['volume_decline_warning_pct']:.0f}%",
                        candidate_severity=cand_sev,
                        explanation=(
                            f"Units sold dropped {abs(units_chg):.2f}% in {curr_m['month']} "
                            f"({prev_m['units_sold']} to {curr_m['units_sold']} units)."
                        ),
                        money_impact=rev_diff if curr_m["net_revenue"] < prev_m["net_revenue"] else 0.0,
                        thresholds=thresholds,
                        conflict_tags={"overall_revenue", f"month:{curr_m['month']}"},
                    )

    if mom_rev_drops == 0:
        add_good_news_candidate(
            good_news_candidates,
            business_area="monthly",
            indicator="Consistent Monthly Revenue Trajectory",
            value=len(months),
            detail=(
                f"No monthly revenue drops over {thresholds['revenue_decline_warning_pct']:.0f}% "
                f"across {len(months)} complete month(s)."
            ),
            conflict_tags={"overall_revenue"},
        )
    if mom_margin_drops == 0 and any(m.get("profit_margin_pct") is not None for m in months):
        add_good_news_candidate(
            good_news_candidates,
            business_area="monthly",
            indicator="Stable Monthly Profit Margins",
            value=len(months),
            detail=(
                f"No monthly profit margin drops over {thresholds['margin_decline_warning_pts']:.1f} points "
                f"across {len(months)} complete month(s)."
            ),
            conflict_tags={"overall_margin"},
        )
