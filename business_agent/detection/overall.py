"""Detects store-wide changes in revenue, profit, margin and order value."""

from __future__ import annotations

from typing import Any

import numpy as np

from business_agent.detection.common import (
    fmt_money,
    resolve_currency,
    robust_zscores,
    safe_rate_pct,
)
from business_agent.detection.issues import IssueBuilder, add_good_news_candidate
from business_agent.safe_math import safe_pct_change


def detect_overall_performance(
    kpi_result: dict[str, Any],
    thresholds: dict[str, Any],
    builder: IssueBuilder,
    good_news_candidates: list[dict[str, Any]],
    *,
    complete_months: list[dict[str, Any]] | None = None,
    currency: str | None = None,
) -> None:
    """Detect overall revenue, profit, sudden & slow margin falls, discount rate, and AOV."""
    overall = kpi_result.get("overall_kpis", {})
    months = complete_months if complete_months is not None else kpi_result.get("monthly_kpis", [])
    cur = resolve_currency(kpi_result, currency or builder.currency)

    net_revenue = float(overall.get("net_revenue", 0.0) or 0.0)
    gross_sales = float(overall.get("gross_sales", 0.0) or 0.0)
    total_discounts = float(overall.get("total_discounts", 0.0) or 0.0)
    gross_profit = overall.get("gross_profit")
    margin = overall.get("profit_margin_pct")
    aov = overall.get("average_order_value")

    # 1. Store-wide negative profit or very low overall profit margin
    if gross_profit is not None and gross_profit < 0:
        builder.add_impact_issue(
            issue_name="Overall Negative Profit",
            business_area="overall",
            affected_entity="overall_business",
            current_value=round(float(gross_profit), 2),
            previous_value=0.0,
            percentage_change=None,
            detection_rule="Overall store profit is below zero",
            candidate_severity="Critical",
            explanation=(
                f"The store lost money overall: gross profit was {fmt_money(float(gross_profit), cur)} "
                f"on net revenue of {fmt_money(net_revenue, cur)}."
            ),
            money_impact=abs(float(gross_profit)),
            thresholds=thresholds,
            conflict_tags={"overall_profit", "overall_margin"},
        )
    elif margin is not None:
        if margin < float(thresholds["low_overall_margin_pct"]):
            gap_money = ((float(thresholds["low_overall_margin_pct"]) - margin) / 100.0) * net_revenue
            builder.add_impact_issue(
                issue_name="Low Overall Profit Margin",
                business_area="overall",
                affected_entity="overall_business",
                current_value=margin,
                previous_value=None,
                percentage_change=None,
                detection_rule=f"Store profit margin below {thresholds['low_overall_margin_pct']:.1f}%",
                candidate_severity="Warning",
                explanation=(
                    f"Overall store profit margin is {margin:.2f}%, below the "
                    f"{thresholds['low_overall_margin_pct']:.1f}% minimum target "
                    f"(profit gap: {fmt_money(gap_money, cur)})."
                ),
                money_impact=gap_money,
                thresholds=thresholds,
                conflict_tags={"overall_margin", "overall_profit"},
            )
        else:
            add_good_news_candidate(
                good_news_candidates,
                business_area="overall",
                indicator="Healthy Overall Profit Margin",
                value=margin,
                detail=(
                    f"Overall store profit margin is {margin:.2f}% "
                    f"(above {thresholds['low_overall_margin_pct']:.1f}%)."
                ),
                conflict_tags={"overall_margin", "overall_profit"},
            )

    # 2. Optional absolute AOV floor
    low_aov_abs = thresholds.get("low_aov_absolute")
    if low_aov_abs is not None and aov is not None and aov < float(low_aov_abs):
        orders = int(overall.get("total_orders", 0) or 0)
        builder.add_impact_issue(
            issue_name="Low Average Order Value",
            business_area="overall",
            affected_entity="overall_business",
            current_value=aov,
            previous_value=float(low_aov_abs),
            percentage_change=None,
            detection_rule=f"Average order value below {fmt_money(float(low_aov_abs), cur)}",
            candidate_severity="Warning",
            explanation=(
                f"Average order value is {fmt_money(aov, cur)}, below the target floor of "
                f"{fmt_money(float(low_aov_abs), cur)}."
            ),
            money_impact=(float(low_aov_abs) - aov) * orders,
            thresholds=thresholds,
            conflict_tags={"overall_revenue"},
        )

    # 3. Latest complete period vs earlier periods (revenue, profit, sudden & slow margin falls)
    profit_declining = False
    if len(months) >= int(thresholds["min_months_for_trend"]):
        prev_m = months[-2]
        curr_m = months[-1]
        period_label = f"{prev_m['month']} -> {curr_m['month']}"

        # Revenue change (latest complete vs previous complete)
        rev_change = safe_pct_change(curr_m["net_revenue"], prev_m["net_revenue"])
        rev_diff = abs(float(curr_m["net_revenue"]) - float(prev_m["net_revenue"]))
        if rev_change is not None and rev_diff >= float(thresholds["min_material_amount"]):
            if rev_change < -float(thresholds["revenue_decline_critical_pct"]):
                builder.add_impact_issue(
                    issue_name="Overall Revenue Declining",
                    business_area="overall",
                    affected_entity=period_label,
                    current_value=curr_m["net_revenue"],
                    previous_value=prev_m["net_revenue"],
                    percentage_change=rev_change,
                    detection_rule=f"Latest complete period revenue dropped more than {thresholds['revenue_decline_critical_pct']:.0f}%",
                    candidate_severity="Critical",
                    explanation=(
                        f"Revenue dropped {abs(rev_change):.2f}% in the latest complete month ({period_label}): "
                        f"from {fmt_money(prev_m['net_revenue'], cur)} to {fmt_money(curr_m['net_revenue'], cur)}."
                    ),
                    money_impact=rev_diff,
                    thresholds=thresholds,
                    conflict_tags={"overall_revenue", f"month:{curr_m['month']}"},
                )
            elif rev_change < -float(thresholds["revenue_decline_warning_pct"]):
                builder.add_impact_issue(
                    issue_name="Overall Revenue Declining",
                    business_area="overall",
                    affected_entity=period_label,
                    current_value=curr_m["net_revenue"],
                    previous_value=prev_m["net_revenue"],
                    percentage_change=rev_change,
                    detection_rule=f"Latest complete period revenue dropped more than {thresholds['revenue_decline_warning_pct']:.0f}%",
                    candidate_severity="Warning",
                    explanation=(
                        f"Revenue fell {abs(rev_change):.2f}% in the latest complete month ({period_label}): "
                        f"from {fmt_money(prev_m['net_revenue'], cur)} to {fmt_money(curr_m['net_revenue'], cur)}."
                    ),
                    money_impact=rev_diff,
                    thresholds=thresholds,
                    conflict_tags={"overall_revenue", f"month:{curr_m['month']}"},
                )
            else:
                add_good_news_candidate(
                    good_news_candidates,
                    business_area="overall",
                    indicator="Steady or Growing Store Revenue",
                    value=rev_change,
                    detail=(
                        f"Latest complete month revenue changed {rev_change:+.2f}% ({period_label}) "
                        f"to {fmt_money(curr_m['net_revenue'], cur)}."
                    ),
                    conflict_tags={"overall_revenue", f"month:{curr_m['month']}"},
                )

        # Profit change (latest complete vs previous complete)
        if curr_m.get("gross_profit") is not None and prev_m.get("gross_profit") is not None:
            prof_change = safe_pct_change(curr_m["gross_profit"], prev_m["gross_profit"])
            prof_diff = abs(float(curr_m["gross_profit"]) - float(prev_m["gross_profit"]))
        else:
            prof_change = None
            prof_diff = 0.0
        if prof_change is not None and prof_diff >= float(thresholds["min_material_amount"]):
            if prof_change < -float(thresholds["profit_decline_warning_pct"]):
                profit_declining = True
                cand_sev = (
                    "Critical"
                    if prof_change < -float(thresholds["profit_decline_critical_pct"])
                    else "Warning"
                )
                builder.add_impact_issue(
                    issue_name="Overall Profit Declining",
                    business_area="overall",
                    affected_entity=period_label,
                    current_value=curr_m["gross_profit"],
                    previous_value=prev_m["gross_profit"],
                    percentage_change=prof_change,
                    detection_rule=f"Latest complete period profit dropped more than {thresholds['profit_decline_warning_pct']:.0f}%",
                    candidate_severity=cand_sev,
                    explanation=(
                        f"Gross profit fell {abs(prof_change):.2f}% in the latest complete month ({period_label}): "
                        f"from {fmt_money(prev_m['gross_profit'], cur)} to {fmt_money(curr_m['gross_profit'], cur)}."
                    ),
                    money_impact=prof_diff,
                    thresholds=thresholds,
                    conflict_tags={"overall_profit", f"month:{curr_m['month']}"},
                )

        # Sudden profit margin fall: compare latest complete month against previous complete month
        # AND against the store's own earlier periods baseline
        valid_profit_months = [
            m for m in months
            if m.get("gross_profit") is not None and m.get("profit_margin_pct") is not None and float(m.get("net_revenue", 0.0)) > 0
        ]
        curr_margin = curr_m.get("profit_margin_pct")
        prev_margin = prev_m.get("profit_margin_pct")
        sudden_flagged = False
        if curr_margin is not None and prev_margin is not None:
            margin_delta = round(float(curr_margin) - float(prev_margin), 2)
            margin_money_risk = (abs(margin_delta) / 100.0) * float(curr_m["net_revenue"])
            if margin_delta < -float(thresholds["margin_decline_warning_pts"]):
                sudden_flagged = True
                cand_sev = (
                    "Critical"
                    if margin_delta < -float(thresholds["margin_decline_critical_pts"])
                    else "Warning"
                )
                builder.add_impact_issue(
                    issue_name="Profit Margin Declining",
                    business_area="overall",
                    affected_entity=period_label,
                    current_value=curr_margin,
                    previous_value=prev_margin,
                    percentage_change=margin_delta,
                    detection_rule=f"Latest complete period margin dropped more than {thresholds['margin_decline_warning_pts']:.1f} points",
                    candidate_severity=cand_sev,
                    explanation=(
                        f"Store profit margin dropped {abs(margin_delta):.2f} percentage points in {curr_m['month']} "
                        f"compared with {prev_m['month']} ({prev_margin:.2f}% to {curr_margin:.2f}%), "
                        f"putting {fmt_money(margin_money_risk, cur)} of monthly profit at risk."
                    ),
                    money_impact=margin_money_risk,
                    thresholds=thresholds,
                    conflict_tags={"overall_margin", f"month:{curr_m['month']}"},
                )

        # Also check latest complete month against ALL earlier periods weighted baseline
        earlier_valid = [m for m in valid_profit_months if m["month"] != curr_m["month"]]
        if not sudden_flagged and earlier_valid and curr_margin is not None:
            early_rev = sum(float(m["net_revenue"]) for m in earlier_valid)
            early_prof = sum(float(m["gross_profit"]) for m in earlier_valid)
            early_baseline_margin = safe_rate_pct(early_prof, early_rev)
            if early_baseline_margin is not None:
                vs_early_delta = round(float(curr_margin) - early_baseline_margin, 2)
                margin_money_risk = (abs(vs_early_delta) / 100.0) * float(curr_m["net_revenue"])
                if vs_early_delta < -float(thresholds["margin_decline_warning_pts"]):
                    cand_sev = (
                        "Critical"
                        if vs_early_delta < -float(thresholds["margin_decline_critical_pts"])
                        else "Warning"
                    )
                    builder.add_impact_issue(
                        issue_name="Profit Margin Declining vs Earlier Periods",
                        business_area="overall",
                        affected_entity=f"{earlier_valid[0]['month']}..{earlier_valid[-1]['month']} vs {curr_m['month']}",
                        current_value=curr_margin,
                        previous_value=early_baseline_margin,
                        percentage_change=vs_early_delta,
                        detection_rule=f"Latest complete period margin fell more than {thresholds['margin_decline_warning_pts']:.1f} points below store's earlier average",
                        candidate_severity=cand_sev,
                        explanation=(
                            f"Latest complete month ({curr_m['month']}) margin of {curr_margin:.2f}% is "
                            f"{abs(vs_early_delta):.2f} percentage points below the store's earlier average of "
                            f"{early_baseline_margin:.2f}% (profit at risk: {fmt_money(margin_money_risk, cur)})."
                        ),
                        money_impact=margin_money_risk,
                        thresholds=thresholds,
                        conflict_tags={"overall_margin", f"month:{curr_m['month']}"},
                    )

        # Slow multi-period margin fall (>= 3 complete months): catches gradual drift
        if len(valid_profit_months) >= int(thresholds["min_months_for_slow_trend"]):
            mid = len(valid_profit_months) // 2
            early_half = valid_profit_months[:mid]
            recent_half = valid_profit_months[mid:]
            e_rev = sum(float(m["net_revenue"]) for m in early_half)
            e_prof = sum(float(m["gross_profit"]) for m in early_half)
            r_rev = sum(float(m["net_revenue"]) for m in recent_half)
            r_prof = sum(float(m["gross_profit"]) for m in recent_half)
            e_margin = safe_rate_pct(e_prof, e_rev)
            r_margin = safe_rate_pct(r_prof, r_rev)

            series = [float(m["profit_margin_pct"]) for m in valid_profit_months]
            slope = float(np.polyfit(np.arange(len(series), dtype=np.float64), series, 1)[0])
            cum_delta = round(series[-1] - series[0], 2)
            half_delta = round(r_margin - e_margin, 2) if (e_margin is not None and r_margin is not None) else None

            slow_by_half = half_delta is not None and half_delta <= -float(thresholds["margin_slow_decline_pts"])
            slow_by_slope = (
                slope <= -float(thresholds["margin_slow_slope_pts_per_month"])
                and cum_delta <= -float(thresholds["margin_slow_decline_pts"])
            )
            if slow_by_half or slow_by_slope:
                drop_pts = half_delta if slow_by_half and half_delta is not None else cum_delta
                from_val = e_margin if slow_by_half and e_margin is not None else series[0]
                to_val = r_margin if slow_by_half and r_margin is not None else series[-1]
                risk_rev = r_rev if slow_by_half else net_revenue
                slow_risk = (abs(drop_pts) / 100.0) * risk_rev
                span = f"{valid_profit_months[0]['month']} -> {valid_profit_months[-1]['month']}"
                cand_sev = (
                    "Critical"
                    if abs(drop_pts) >= float(thresholds["margin_decline_critical_pts"])
                    else "Warning"
                )
                builder.add_impact_issue(
                    issue_name="Gradual Profit Margin Decline",
                    business_area="overall",
                    affected_entity=span,
                    current_value=round(float(to_val), 2),
                    previous_value=round(float(from_val), 2),
                    percentage_change=round(float(drop_pts), 2),
                    detection_rule="Recent periods profit margin fell steadily compared with earlier periods",
                    candidate_severity=cand_sev,
                    explanation=(
                        f"Profit margin slipped by {abs(drop_pts):.2f} percentage points over {len(valid_profit_months)} "
                        f"complete months ({from_val:.2f}% down to {to_val:.2f}%), putting "
                        f"{fmt_money(slow_risk, cur)} at risk."
                    ),
                    money_impact=slow_risk,
                    thresholds=thresholds,
                    conflict_tags={"overall_margin"},
                )
            elif half_delta is not None and half_delta >= float(thresholds["margin_slow_decline_pts"]):
                add_good_news_candidate(
                    good_news_candidates,
                    business_area="overall",
                    indicator="Improving Profit Margin Over Time",
                    value=r_margin,
                    detail=(
                        f"Store profit margin improved +{half_delta:.2f} percentage points "
                        f"from earlier months ({e_margin:.2f}%) to recent months ({r_margin:.2f}%)."
                    ),
                    conflict_tags={"overall_margin"},
                )

        # Average Order Value decline
        aov_change = safe_pct_change(
            curr_m.get("average_order_value"),
            prev_m.get("average_order_value"),
        )
        if aov_change is not None:
            aov_risk = abs(float(curr_m["average_order_value"]) - float(prev_m["average_order_value"])) * int(curr_m.get("orders", 0) or 0)
            if aov_change < -float(thresholds["aov_decline_warning_pct"]):
                cand_sev = (
                    "Critical"
                    if aov_change < -float(thresholds["aov_decline_critical_pct"])
                    else "Warning"
                )
                builder.add_impact_issue(
                    issue_name="Average Order Value Declining",
                    business_area="overall",
                    affected_entity=period_label,
                    current_value=curr_m.get("average_order_value"),
                    previous_value=prev_m.get("average_order_value"),
                    percentage_change=aov_change,
                    detection_rule=f"Average order value fell more than {thresholds['aov_decline_warning_pct']:.0f}%",
                    candidate_severity=cand_sev,
                    explanation=(
                        f"Average order value fell {abs(aov_change):.2f}% ({period_label}): "
                        f"from {fmt_money(prev_m['average_order_value'], cur)} to {fmt_money(curr_m['average_order_value'], cur)}."
                    ),
                    money_impact=aov_risk,
                    thresholds=thresholds,
                    conflict_tags={"overall_revenue", f"month:{curr_m['month']}"},
                )

    # 4. Overall discounts as % of gross sales
    overall_disc_rate = safe_rate_pct(total_discounts, gross_sales)
    if overall_disc_rate is not None and overall_disc_rate >= float(thresholds["high_overall_discount_rate_pct"]):
        low_margin_flag = margin is not None and margin < float(thresholds["low_overall_margin_pct"]) * 2.0
        if profit_declining or low_margin_flag or (gross_profit is not None and gross_profit < 0):
            builder.add_impact_issue(
                issue_name="High Discounts Affecting Profitability",
                business_area="overall",
                affected_entity="overall_business",
                current_value=overall_disc_rate,
                previous_value=None,
                percentage_change=None,
                detection_rule=f"Store discount rate is at or above {thresholds['high_overall_discount_rate_pct']:.0f}% of gross sales with weak profit",
                candidate_severity="Critical" if (gross_profit is not None and gross_profit < 0) else "Warning",
                explanation=(
                    f"Discounts take up {overall_disc_rate:.2f}% of gross sales ({fmt_money(total_discounts, cur)}) "
                    f"while store profit is weak or falling."
                ),
                money_impact=total_discounts,
                thresholds=thresholds,
                conflict_tags={"overall_discount", "overall_profit"},
            )
        else:
            builder.add_impact_issue(
                issue_name="High Overall Discount Rate",
                business_area="overall",
                affected_entity="overall_business",
                current_value=overall_disc_rate,
                previous_value=None,
                percentage_change=None,
                detection_rule=f"Store discount rate is at or above {thresholds['high_overall_discount_rate_pct']:.0f}% of gross sales",
                candidate_severity="Warning",
                explanation=(
                    f"Discounts equal {overall_disc_rate:.2f}% of gross sales "
                    f"({fmt_money(total_discounts, cur)} out of {fmt_money(gross_sales, cur)})."
                ),
                money_impact=total_discounts,
                thresholds=thresholds,
                conflict_tags={"overall_discount"},
            )

    # 5. Unusual monthly changes across complete months (drops -> issues; spikes -> Good News)
    if len(months) >= int(thresholds["min_months_for_anomaly"]):
        revs = [float(m["net_revenue"]) for m in months]
        z_scores = robust_zscores(revs)
        median_rev = float(np.median(revs))
        for m_row, z in zip(months, z_scores):
            if abs(z) >= float(thresholds["anomaly_zscore_threshold"]):
                pct_vs_med = safe_pct_change(m_row["net_revenue"], median_rev)
                rev_gap = abs(float(m_row["net_revenue"]) - median_rev)
                if z < 0:
                    builder.add_impact_issue(
                        issue_name="Unusual Monthly Performance Drop",
                        business_area="overall",
                        affected_entity=m_row["month"],
                        current_value=m_row["net_revenue"],
                        previous_value=round(median_rev, 2),
                        percentage_change=pct_vs_med,
                        detection_rule="Monthly revenue dropped sharply below typical monthly level",
                        candidate_severity="Warning",
                        explanation=(
                            f"Revenue in {m_row['month']} ({fmt_money(m_row['net_revenue'], cur)}) was "
                            f"{abs(pct_vs_med or 0.0):.1f}% below the store's typical month ({fmt_money(median_rev, cur)})."
                        ),
                        money_impact=rev_gap,
                        thresholds=thresholds,
                        conflict_tags={"overall_revenue", f"month:{m_row['month']}"},
                    )
                else:
                    add_good_news_candidate(
                        good_news_candidates,
                        business_area="overall",
                        indicator="Standout High-Revenue Month",
                        value=m_row["net_revenue"],
                        detail=(
                            f"{m_row['month']} reached {fmt_money(m_row['net_revenue'], cur)} in revenue "
                            f"({pct_vs_med:+.1f}% above the typical month of {fmt_money(median_rev, cur)})."
                        ),
                        conflict_tags={f"month:{m_row['month']}"},
                    )
