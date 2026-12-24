"""Detects weak or declining categories, and monthly declines per product or category."""

from __future__ import annotations

from typing import Any

import pandas as pd

from business_agent.detection.common import fmt_money, safe_rate_pct
from business_agent.detection.issues import IssueBuilder, add_good_news_candidate
from business_agent.safe_math import safe_pct_change


def detect_category_performance(
    kpi_result: dict[str, Any],
    thresholds: dict[str, Any],
    builder: IssueBuilder,
    good_news_candidates: list[dict[str, Any]],
    *,
    store_baselines: dict[str, float | None],
    complete_months: list[dict[str, Any]],
    enriched_included_df: pd.DataFrame | None = None,
) -> None:
    """Detect loss-making categories, weak category margins vs store average, and category drops."""
    categories = kpi_result.get("category_kpis", [])
    if not categories:
        return

    cur = builder.currency
    total_net_rev = float(kpi_result.get("overall_kpis", {}).get("net_revenue", 0.0) or 0.0)
    total_profit = kpi_result.get("overall_kpis", {}).get("gross_profit")
    cost_available = bool(kpi_result.get("metadata", {}).get("cost_available", True))
    store_margin = store_baselines.get("store_margin_pct")

    for cat in categories:
        cat_name = str(cat["category"])
        net_rev = float(cat["net_revenue"])
        profit = float(cat["gross_profit"]) if cat.get("gross_profit") is not None else None
        margin = cat.get("profit_margin_pct")
        rev_share = safe_rate_pct(net_rev, total_net_rev)

        if cost_available and profit is not None and profit < 0:
            builder.add_impact_issue(
                issue_name="Negative Category Profit",
                business_area="category",
                affected_entity=cat_name,
                current_value=profit,
                previous_value=0.0,
                percentage_change=None,
                detection_rule="Category gross profit is below zero",
                candidate_severity="Critical",
                explanation=f"Category '{cat_name}' lost {fmt_money(abs(profit), cur)} overall.",
                money_impact=abs(profit),
                thresholds=thresholds,
                entity_revenue_share_pct=rev_share,
                conflict_tags={"overall_profit", f"category:{cat_name}"},
            )
        elif cost_available and margin is not None and store_margin is not None:
            gap_pts = round(store_margin - float(margin), 2)
            warn_pts = float(thresholds["product_margin_below_store_warning_pts"])
            crit_pts = float(thresholds["product_margin_below_store_critical_pts"])
            if gap_pts >= warn_pts:
                money_gap = (gap_pts / 100.0) * net_rev
                cand_sev = "Critical" if gap_pts >= crit_pts else "Warning"
                builder.add_impact_issue(
                    issue_name="Weak Category Profit Margin",
                    business_area="category",
                    affected_entity=cat_name,
                    current_value=margin,
                    previous_value=store_margin,
                    percentage_change=-gap_pts,
                    detection_rule=f"Category margin is {warn_pts:.0f}+ points below store average",
                    candidate_severity=cand_sev,
                    explanation=(
                        f"Category '{cat_name}' has a {margin:.2f}% margin, which is {gap_pts:.2f} points below "
                        f"the store average of {store_margin:.2f}% (profit gap: {fmt_money(money_gap, cur)})."
                    ),
                    money_impact=money_gap,
                    thresholds=thresholds,
                    entity_revenue_share_pct=rev_share,
                    conflict_tags={f"category:{cat_name}"},
                )

    top_cat = categories[0]
    top_cat_name = str(top_cat["category"])
    rev_share = safe_rate_pct(top_cat["net_revenue"], total_net_rev)
    prof_share = (
        safe_rate_pct(top_cat["gross_profit"], float(total_profit))
        if total_profit is not None and float(total_profit) > 0 and top_cat.get("gross_profit") is not None
        else None
    )
    if rev_share is not None and rev_share >= float(thresholds["top_category_share_pct"]):
        add_good_news_candidate(
            good_news_candidates,
            business_area="category",
            indicator="Leading Category Contribution",
            value=rev_share,
            detail=(
                f"Category '{top_cat_name}' leads store revenue with {fmt_money(top_cat['net_revenue'], cur)} "
                f"({rev_share:.1f}% of sales"
                + (f", {prof_share:.1f}% of profit)" if prof_share is not None else ")")
                + (f" at {top_cat.get('profit_margin_pct')}% margin." if top_cat.get("profit_margin_pct") is not None else ".")
            ),
            conflict_tags={f"category:{top_cat_name}"},
        )

    if enriched_included_df is not None and not enriched_included_df.empty:
        detect_entity_monthly_declines(
            enriched_included_df=enriched_included_df,
            group_cols=["category"],
            business_area="category",
            complete_month_names=[m["month"] for m in complete_months],
            total_net_revenue=total_net_rev,
            product_shares=None,
            thresholds=thresholds,
            builder=builder,
        )


def detect_entity_monthly_declines(
    *,
    enriched_included_df: pd.DataFrame,
    group_cols: list[str],
    business_area: str,
    complete_month_names: list[str],
    total_net_revenue: float,
    product_shares: dict[str, float | None] | None,
    thresholds: dict[str, Any],
    builder: IssueBuilder,
) -> None:
    """Detect latest complete month vs previous complete month revenue & profit drops."""
    if len(complete_month_names) < int(thresholds["min_months_for_trend"]):
        return

    cur = builder.currency
    prev_month, curr_month = complete_month_names[-2], complete_month_names[-1]
    period_subset = enriched_included_df[
        enriched_included_df["order_month"].isin([prev_month, curr_month])
    ]
    if period_subset.empty:
        return

    grouped = (
        period_subset.groupby(group_cols + ["order_month"], as_index=False)
        .agg(net_revenue=("net_revenue", "sum"), gross_profit=("gross_profit", "sum"))
    )

    for entity_key, grp in grouped.groupby(group_cols):
        by_month = {row.order_month: row for row in grp.itertuples(index=False)}
        if prev_month not in by_month or curr_month not in by_month:
            continue

        if isinstance(entity_key, tuple):
            raw_id = str(entity_key[0])
            label = f"{raw_id} ({entity_key[1]})" if len(entity_key) >= 2 else raw_id
            share = product_shares.get(raw_id) if product_shares else None
            tag = f"{business_area}:{raw_id}"
        else:
            raw_id = str(entity_key)
            label = raw_id
            share = product_shares.get(raw_id) if product_shares else None
            tag = f"{business_area}:{raw_id}"

        prev_rev = float(by_month[prev_month].net_revenue)
        curr_rev = float(by_month[curr_month].net_revenue)
        rev_chg = safe_pct_change(curr_rev, prev_rev)
        rev_diff = abs(curr_rev - prev_rev)
        if rev_chg is not None and rev_diff >= float(thresholds["min_material_amount"]):
            if rev_chg < -float(thresholds["revenue_decline_warning_pct"]):
                cand_sev = (
                    "Critical"
                    if rev_chg < -float(thresholds["revenue_decline_critical_pct"])
                    else "Warning"
                )
                builder.add_impact_issue(
                    issue_name=f"{business_area.title()} Revenue Declining",
                    business_area=business_area,
                    affected_entity=f"{label} ({prev_month} -> {curr_month})",
                    current_value=round(curr_rev, 2),
                    previous_value=round(prev_rev, 2),
                    percentage_change=rev_chg,
                    detection_rule=f"{business_area.title()} revenue fell more than {thresholds['revenue_decline_warning_pct']:.0f}%",
                    candidate_severity=cand_sev,
                    explanation=(
                        f"{business_area.title()} {label} revenue dropped {abs(rev_chg):.2f}% "
                        f"from {fmt_money(prev_rev, cur)} to {fmt_money(curr_rev, cur)}."
                    ),
                    money_impact=rev_diff,
                    thresholds=thresholds,
                    entity_revenue_share_pct=share,
                    conflict_tags={tag, f"month:{curr_month}"},
                )

        if not pd.isna(by_month[prev_month].gross_profit) and not pd.isna(by_month[curr_month].gross_profit):
            prev_prof = float(by_month[prev_month].gross_profit)
            curr_prof = float(by_month[curr_month].gross_profit)
            prof_chg = safe_pct_change(curr_prof, prev_prof)
            prof_diff = abs(curr_prof - prev_prof)
            if prof_chg is not None and prof_diff >= float(thresholds["min_material_amount"]):
                if prof_chg < -float(thresholds["profit_decline_warning_pct"]):
                    cand_sev = (
                        "Critical"
                        if prof_chg < -float(thresholds["profit_decline_critical_pct"])
                        else "Warning"
                    )
                    builder.add_impact_issue(
                        issue_name=f"{business_area.title()} Profit Declining",
                        business_area=business_area,
                        affected_entity=f"{label} ({prev_month} -> {curr_month})",
                        current_value=round(curr_prof, 2),
                        previous_value=round(prev_prof, 2),
                        percentage_change=prof_chg,
                        detection_rule=f"{business_area.title()} profit fell more than {thresholds['profit_decline_warning_pct']:.0f}%",
                        candidate_severity=cand_sev,
                        explanation=(
                            f"{business_area.title()} {label} profit dropped {abs(prof_chg):.2f}% "
                            f"from {fmt_money(prev_prof, cur)} to {fmt_money(curr_prof, cur)}."
                        ),
                        money_impact=prof_diff,
                        thresholds=thresholds,
                        entity_revenue_share_pct=share,
                        conflict_tags={tag, f"month:{curr_month}"},
                    )
