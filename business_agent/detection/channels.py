"""Detects channels with high returns, high discounts or low margins."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from business_agent.detection.common import (
    fmt_money,
    record_skipped_check,
    safe_rate_pct,
)
from business_agent.detection.issues import IssueBuilder, add_good_news_candidate
from business_agent.kpi_calculator import (
    CHANNEL_COLUMN_CANDIDATES,
)


def detect_channel_performance(
    kpi_result: dict[str, Any],
    thresholds: dict[str, Any],
    builder: IssueBuilder,
    good_news_candidates: list[dict[str, Any]],
    *,
    store_baselines: dict[str, float | None],
    enriched_all_df: pd.DataFrame | None = None,
    enriched_included_df: pd.DataFrame | None = None,
    order_status_available: bool = True,
    skipped_keys: list[str] | None = None,
    skipped_details: list[dict[str, str]] | None = None,
    warnings: list[str] | None = None,
) -> None:
    """Compare each channel's margin, discount rate, and return rate against the store's average."""
    channel_kpis = kpi_result.get("channel_kpis", [])
    cur = builder.currency
    total_net_rev = float(kpi_result.get("overall_kpis", {}).get("net_revenue", 0.0) or 0.0)
    cost_available = bool(kpi_result.get("metadata", {}).get("cost_available", True))
    store_margin = store_baselines.get("store_margin_pct")
    store_disc_rate = store_baselines.get("store_discount_rate_pct")
    store_ret_rate = store_baselines.get("store_return_rate_pct")
    min_orders = int(thresholds["min_orders_for_channel_check"])

    if not channel_kpis:
        if skipped_keys is not None and skipped_details is not None and warnings is not None:
            record_skipped_check(
                skipped_keys,
                skipped_details,
                warnings,
                check_key="channel_performance",
                missing_input="sales_channel",
                reason=(
                    "No sales channel column was found, so channel margin, discount, and return checks were skipped."
                ),
            )
        return

    channel_col: str | None = None
    disc_by_channel: dict[str, dict[str, float]] = {}
    returned_value_by_channel: dict[str, float] = {}

    if enriched_included_df is not None:
        channel_col = next((c for c in CHANNEL_COLUMN_CANDIDATES if c in enriched_included_df.columns), None)
        if channel_col is not None and not enriched_included_df.empty:
            for ch_val, grp in enriched_included_df.groupby(channel_col):
                ch_name = str(ch_val).strip() or "Unspecified"
                gs = float(np.sum(grp["gross_sales"].to_numpy(dtype=np.float64)))
                da = float(np.sum(grp["discount_amount"].to_numpy(dtype=np.float64)))
                disc_by_channel[ch_name] = {"gross_sales": gs, "discount_amount": da}
        elif channel_col is None and skipped_keys is not None and skipped_details is not None and warnings is not None:
            record_skipped_check(
                skipped_keys,
                skipped_details,
                warnings,
                check_key="channel_discounts",
                missing_input="sales_channel",
                reason="No sales channel column was available in line-level rows; channel discount rate check was skipped.",
            )
    elif skipped_keys is not None and skipped_details is not None and warnings is not None:
        record_skipped_check(
            skipped_keys,
            skipped_details,
            warnings,
            check_key="channel_discounts",
            missing_input="line_level_rows",
            reason="Detailed order rows were not passed, so channel discount rates could not be calculated.",
            add_warning=False,
        )

    if enriched_all_df is not None and channel_col is not None and not enriched_all_df.empty:
        ret_df = enriched_all_df[enriched_all_df["order_status_norm"] == "Returned"]
        if not ret_df.empty:
            for ch_val, grp in ret_df.groupby(channel_col):
                ch_name = str(ch_val).strip() or "Unspecified"
                returned_value_by_channel[ch_name] = float(
                    np.sum(grp["net_revenue"].to_numpy(dtype=np.float64))
                )

    small_channels: list[str] = []

    for ch in channel_kpis:
        ch_name = str(ch["channel"])
        total_orders = int(ch.get("total_orders", 0) or 0)
        deliv_orders = int(ch.get("delivered_orders", 0) or 0)
        returned_orders = int(ch.get("returned_orders", 0) or 0)
        ch_rev = float(ch.get("net_revenue", 0.0) or 0.0)
        ch_share = safe_rate_pct(ch_rev, total_net_rev)
        ch_profit = ch.get("gross_profit")
        ch_margin = ch.get("profit_margin_pct")
        ch_ret_rate = ch.get("return_rate_pct")

        # Requirement 4: Small samples — do not judge a channel with very few orders
        if total_orders < min_orders:
            small_channels.append(f"{ch_name} ({total_orders} orders)")
            continue

        # 1. Channel margin vs store's own average margin
        if cost_available and ch_profit is not None:
            if float(ch_profit) < 0:
                builder.add_impact_issue(
                    issue_name="Negative Channel Profit",
                    business_area="channel",
                    affected_entity=ch_name,
                    current_value=float(ch_profit),
                    previous_value=0.0,
                    percentage_change=None,
                    detection_rule="Channel gross profit is below zero",
                    candidate_severity="Critical",
                    explanation=f"Sales channel '{ch_name}' lost {fmt_money(abs(float(ch_profit)), cur)} overall.",
                    money_impact=abs(float(ch_profit)),
                    thresholds=thresholds,
                    entity_revenue_share_pct=ch_share,
                    conflict_tags={"overall_profit", f"channel:{ch_name}"},
                )
            elif ch_margin is not None and store_margin is not None:
                gap_pts = round(store_margin - float(ch_margin), 2)
                warn_pts = float(thresholds["channel_margin_below_store_warning_pts"])
                crit_pts = float(thresholds["channel_margin_below_store_critical_pts"])
                if gap_pts >= warn_pts:
                    money_gap = (gap_pts / 100.0) * ch_rev
                    cand_sev = "Critical" if gap_pts >= crit_pts else "Warning"
                    builder.add_impact_issue(
                        issue_name="Low Channel Profit Margin",
                        business_area="channel",
                        affected_entity=ch_name,
                        current_value=ch_margin,
                        previous_value=store_margin,
                        percentage_change=-gap_pts,
                        detection_rule=f"Channel margin is {warn_pts:.0f}+ points below store average",
                        candidate_severity=cand_sev,
                        explanation=(
                            f"Channel '{ch_name}' has a {ch_margin:.2f}% margin, which is {gap_pts:.2f} points "
                            f"below the store average of {store_margin:.2f}% "
                            f"(profit gap: {fmt_money(money_gap, cur)})."
                        ),
                        money_impact=money_gap,
                        thresholds=thresholds,
                        entity_revenue_share_pct=ch_share,
                        conflict_tags={f"channel:{ch_name}"},
                    )

        # 2. Channel discounts (% of gross sales) vs store's own average discount rate
        if ch_name in disc_by_channel and store_disc_rate is not None:
            ch_gs = disc_by_channel[ch_name]["gross_sales"]
            ch_da = disc_by_channel[ch_name]["discount_amount"]
            ch_disc_rate = safe_rate_pct(ch_da, ch_gs)
            if ch_disc_rate is not None:
                excess_pts = round(ch_disc_rate - store_disc_rate, 2)
                warn_pts = float(thresholds["channel_discount_above_store_warning_pts"])
                crit_pts = float(thresholds["channel_discount_above_store_critical_pts"])
                if excess_pts >= warn_pts:
                    excess_money = (excess_pts / 100.0) * ch_gs
                    cand_sev = "Critical" if excess_pts >= crit_pts else "Warning"
                    builder.add_impact_issue(
                        issue_name="High Channel Discounts",
                        business_area="channel",
                        affected_entity=ch_name,
                        current_value=ch_disc_rate,
                        previous_value=store_disc_rate,
                        percentage_change=excess_pts,
                        detection_rule=f"Channel discount rate (% of gross sales) is {warn_pts:.0f}+ points above store average",
                        candidate_severity=cand_sev,
                        explanation=(
                            f"Channel '{ch_name}' gave {ch_disc_rate:.2f}% of gross sales in discounts, "
                            f"{excess_pts:.2f} points above the store average of {store_disc_rate:.2f}% "
                            f"(extra discount cost: {fmt_money(excess_money, cur)})."
                        ),
                        money_impact=excess_money,
                        thresholds=thresholds,
                        entity_revenue_share_pct=ch_share,
                        conflict_tags={f"channel:{ch_name}"},
                    )

        # 3. Channel return rate vs store's own average return rate
        if order_status_available and ch_ret_rate is not None and store_ret_rate is not None:
            ret_excess_pts = round(float(ch_ret_rate) - store_ret_rate, 2)
            warn_pts = float(thresholds["channel_return_above_store_warning_pts"])
            crit_pts = float(thresholds["channel_return_above_store_critical_pts"])
            if ret_excess_pts >= warn_pts:
                ret_val = returned_value_by_channel.get(ch_name)
                if ret_val is None and deliv_orders > 0:
                    ret_val = (ch_rev / deliv_orders) * returned_orders
                cand_sev = "Critical" if ret_excess_pts >= crit_pts else "Warning"
                builder.add_impact_issue(
                    issue_name="High Channel Return Rate",
                    business_area="channel",
                    affected_entity=ch_name,
                    current_value=ch_ret_rate,
                    previous_value=store_ret_rate,
                    percentage_change=ret_excess_pts,
                    detection_rule=f"Channel return rate is {warn_pts:.0f}+ points above store average",
                    candidate_severity=cand_sev,
                    explanation=(
                        f"Channel '{ch_name}' has a {ch_ret_rate:.2f}% return rate ({returned_orders} "
                        f"returned of {total_orders} orders), which is {ret_excess_pts:.2f} points above "
                        f"the store average of {store_ret_rate:.2f}% (returned value: {fmt_money(ret_val, cur)})."
                    ),
                    money_impact=ret_val,
                    thresholds=thresholds,
                    entity_revenue_share_pct=ch_share,
                    conflict_tags={f"channel:{ch_name}"},
                )

        if ch_rev > 0:
            add_good_news_candidate(
                good_news_candidates,
                business_area="channel",
                indicator=f"Healthy Channel Performance ({ch_name})",
                value=ch_margin if ch_margin is not None else ch_rev,
                detail=(
                    f"Channel '{ch_name}' delivered {fmt_money(ch_rev, cur)} in revenue across {deliv_orders} orders"
                    + (f" at {ch_margin:.2f}% margin" if ch_margin is not None else "")
                    + (f" with a {ch_ret_rate:.2f}% return rate." if order_status_available and ch_ret_rate is not None else ".")
                ),
                conflict_tags={f"channel:{ch_name}"},
            )

    if small_channels and skipped_keys is not None and skipped_details is not None and warnings is not None:
        record_skipped_check(
            skipped_keys,
            skipped_details,
            warnings,
            check_key="small_sample_channels",
            missing_input=f"at_least_{min_orders}_orders",
            reason=(
                f"Skipped {len(small_channels)} channel(s) with fewer than {min_orders} orders "
                f"({', '.join(small_channels)}) because small samples are unreliable to judge."
            ),
            add_warning=False,
        )
