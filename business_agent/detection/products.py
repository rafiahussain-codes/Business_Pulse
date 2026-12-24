"""Detects weak, declining or loss-making products."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from business_agent.detection.categories import detect_entity_monthly_declines
from business_agent.detection.common import (
    fmt_money,
    record_skipped_check,
    safe_rate_pct,
)
from business_agent.detection.issues import IssueBuilder, add_good_news_candidate


def detect_product_performance(
    kpi_result: dict[str, Any],
    thresholds: dict[str, Any],
    builder: IssueBuilder,
    good_news_candidates: list[dict[str, Any]],
    *,
    store_baselines: dict[str, float | None],
    complete_months: list[dict[str, Any]],
    enriched_all_df: pd.DataFrame | None = None,
    enriched_included_df: pd.DataFrame | None = None,
    order_status_available: bool = True,
    skipped_keys: list[str] | None = None,
    skipped_details: list[dict[str, str]] | None = None,
    warnings: list[str] | None = None,
) -> None:
    """Compare each sufficiently sampled product against the store's own averages."""
    products = kpi_result.get("product_kpis", {}).get("by_product", [])
    if not products:
        return

    cur = builder.currency
    total_net_rev = float(kpi_result.get("overall_kpis", {}).get("net_revenue", 0.0) or 0.0)
    cost_available = bool(kpi_result.get("metadata", {}).get("cost_available", True))
    store_margin = store_baselines.get("store_margin_pct")
    store_disc_rate = store_baselines.get("store_discount_rate_pct")
    store_ret_rate = store_baselines.get("store_return_rate_pct")
    min_orders = int(thresholds["min_orders_for_product_check"])

    # Per-product order & return stats across all statuses when line-level DF exists
    prod_order_stats: dict[str, dict[str, float | int]] = {}
    if enriched_all_df is not None and not enriched_all_df.empty:
        for pid, grp in enriched_all_df.groupby("product_id"):
            tot_orders = int(grp["order_id"].nunique())
            ret_grp = grp[grp["order_status_norm"] == "Returned"]
            ret_orders = int(ret_grp["order_id"].nunique())
            ret_value = float(np.sum(ret_grp["net_revenue"].to_numpy(dtype=np.float64))) if not ret_grp.empty else 0.0
            prod_order_stats[str(pid)] = {
                "total_orders": tot_orders,
                "returned_orders": ret_orders,
                "returned_value": ret_value,
            }

    small_sample_products: list[str] = []
    eligible_product_ids: set[str] = set()
    negative_profit_count = 0

    for prod in products:
        pid = str(prod["product_id"])
        label = f"{pid} ({prod['product_name']})"
        stats = prod_order_stats.get(pid)
        prod_orders = int(stats["total_orders"]) if stats is not None else int(prod.get("orders", 0) or 0)

        # Requirement 4: Small samples — do not judge a product with very few orders
        if prod_orders < min_orders:
            small_sample_products.append(label)
            continue

        eligible_product_ids.add(pid)
        net_rev = float(prod["net_revenue"])
        gross_sales = float(prod["gross_sales"])
        discounts = float(prod["total_discounts"])
        profit_raw = prod.get("gross_profit")
        profit = float(profit_raw) if profit_raw is not None else None
        margin = prod.get("profit_margin_pct")
        rev_share = safe_rate_pct(net_rev, total_net_rev)
        disc_rate = safe_rate_pct(discounts, gross_sales)

        # 1. Negative profit
        if profit is not None and profit < 0:
            negative_profit_count += 1
            builder.add_impact_issue(
                issue_name="Negative Product Profit",
                business_area="product",
                affected_entity=label,
                current_value=profit,
                previous_value=0.0,
                percentage_change=None,
                detection_rule="Product lost money (gross profit below zero)",
                candidate_severity="Critical",
                explanation=(
                    f"{label} lost {fmt_money(abs(profit), cur)} across {prod_orders} orders "
                    f"({rev_share if rev_share is not None else 0.0:.2f}% of store sales)."
                ),
                money_impact=abs(profit),
                thresholds=thresholds,
                entity_revenue_share_pct=rev_share,
                conflict_tags={"overall_profit", f"product:{pid}"},
            )

        # 2. Margin vs store's own average margin (skip if unit_cost missing)
        if cost_available and profit is not None and profit >= 0 and margin is not None and store_margin is not None:
            margin_gap_pts = round(store_margin - float(margin), 2)
            warn_pts = float(thresholds["product_margin_below_store_warning_pts"])
            crit_pts = float(thresholds["product_margin_below_store_critical_pts"])
            if margin_gap_pts >= warn_pts:
                money_gap = (margin_gap_pts / 100.0) * net_rev
                cand_sev = "Critical" if margin_gap_pts >= crit_pts else "Warning"
                builder.add_impact_issue(
                    issue_name="Low Product Profit Margin",
                    business_area="product",
                    affected_entity=label,
                    current_value=margin,
                    previous_value=store_margin,
                    percentage_change=-margin_gap_pts,
                    detection_rule=f"Product margin is {warn_pts:.0f}+ points below store average",
                    candidate_severity=cand_sev,
                    explanation=(
                        f"{label} has a {margin:.2f}% profit margin, which is {margin_gap_pts:.2f} points "
                        f"below the store average of {store_margin:.2f}% "
                        f"(profit gap: {fmt_money(money_gap, cur)})."
                    ),
                    money_impact=money_gap,
                    thresholds=thresholds,
                    entity_revenue_share_pct=rev_share,
                    conflict_tags={f"product:{pid}"},
                )

        # 3. Discount rate (% of gross sales) vs store's own average discount rate
        if disc_rate is not None and store_disc_rate is not None:
            disc_excess_pts = round(disc_rate - store_disc_rate, 2)
            warn_pts = float(thresholds["product_discount_above_store_warning_pts"])
            crit_pts = float(thresholds["product_discount_above_store_critical_pts"])
            if disc_excess_pts >= warn_pts:
                excess_money = (disc_excess_pts / 100.0) * gross_sales
                cand_sev = "Critical" if disc_excess_pts >= crit_pts else "Warning"
                builder.add_impact_issue(
                    issue_name="High Product Discounts vs Store Average",
                    business_area="product",
                    affected_entity=label,
                    current_value=disc_rate,
                    previous_value=store_disc_rate,
                    percentage_change=disc_excess_pts,
                    detection_rule=f"Product discount rate (% of gross sales) is {warn_pts:.0f}+ points above store average",
                    candidate_severity=cand_sev,
                    explanation=(
                        f"{label} gave {disc_rate:.2f}% of gross sales in discounts, which is "
                        f"{disc_excess_pts:.2f} points above the store average of {store_disc_rate:.2f}% "
                        f"(extra discount cost: {fmt_money(excess_money, cur)})."
                    ),
                    money_impact=excess_money,
                    thresholds=thresholds,
                    entity_revenue_share_pct=rev_share,
                    conflict_tags={f"product:{pid}"},
                )

        # 4. Return rate vs store's own average return rate
        if order_status_available and stats is not None and store_ret_rate is not None:
            prod_ret_rate = safe_rate_pct(float(stats["returned_orders"]), float(prod_orders))
            if prod_ret_rate is not None:
                ret_excess_pts = round(prod_ret_rate - store_ret_rate, 2)
                warn_pts = float(thresholds["product_return_above_store_warning_pts"])
                crit_pts = float(thresholds["product_return_above_store_critical_pts"])
                if ret_excess_pts >= warn_pts:
                    ret_money = float(stats["returned_value"])
                    cand_sev = "Critical" if ret_excess_pts >= crit_pts else "Warning"
                    builder.add_impact_issue(
                        issue_name="High Product Return Rate vs Store Average",
                        business_area="product",
                        affected_entity=label,
                        current_value=prod_ret_rate,
                        previous_value=store_ret_rate,
                        percentage_change=ret_excess_pts,
                        detection_rule=f"Product return rate is {warn_pts:.0f}+ points above store average",
                        candidate_severity=cand_sev,
                        explanation=(
                            f"{label} had a {prod_ret_rate:.2f}% return rate ({int(stats['returned_orders'])} "
                            f"of {prod_orders} orders), compared with the store average of {store_ret_rate:.2f}% "
                            f"(returned value: {fmt_money(ret_money, cur)})."
                        ),
                        money_impact=ret_money,
                        thresholds=thresholds,
                        entity_revenue_share_pct=rev_share,
                        conflict_tags={f"product:{pid}"},
                    )

        # 5. Very low sales (very small items are always Informational)
        if (
            len(products) >= int(thresholds["min_products_for_low_sales_check"])
            and rev_share is not None
            and rev_share < float(thresholds["very_low_sales_revenue_share_pct"])
        ):
            builder.add_impact_issue(
                issue_name="Very Low Product Sales",
                business_area="product",
                affected_entity=label,
                current_value=net_rev,
                previous_value=None,
                percentage_change=rev_share,
                detection_rule=f"Product makes up less than {thresholds['very_low_sales_revenue_share_pct']:.0f}% of store revenue",
                candidate_severity="Informational",
                explanation=(
                    f"{label} brought in only {fmt_money(net_rev, cur)} "
                    f"({rev_share:.2f}% of store sales across {prod_orders} orders)."
                ),
                money_impact=net_rev,
                thresholds=thresholds,
                entity_revenue_share_pct=rev_share,
                conflict_tags={f"product:{pid}"},
            )

    if small_sample_products and skipped_keys is not None and skipped_details is not None and warnings is not None:
        record_skipped_check(
            skipped_keys,
            skipped_details,
            warnings,
            check_key="small_sample_products",
            missing_input=f"at_least_{min_orders}_orders",
            reason=(
                f"Skipped {len(small_sample_products)} product(s) with fewer than {min_orders} orders "
                f"so tiny samples are not misjudged."
            ),
            add_warning=False,
        )

    if cost_available and eligible_product_ids and negative_profit_count == 0:
        add_good_news_candidate(
            good_news_candidates,
            business_area="product",
            indicator="No Loss-Making Products",
            value=0,
            detail=f"All {len(eligible_product_ids)} active product(s) with {min_orders}+ orders made a positive profit.",
            conflict_tags={"overall_profit"},
        )

    if products:
        top_prod = products[0]
        top_pid = str(top_prod["product_id"])
        if top_pid in eligible_product_ids:
            top_share = safe_rate_pct(float(top_prod["net_revenue"]), total_net_rev)
            top_margin = top_prod.get("profit_margin_pct")
            add_good_news_candidate(
                good_news_candidates,
                business_area="product",
                indicator="Strong Top Product Performance",
                value=float(top_prod["net_revenue"]),
                detail=(
                    f"{top_pid} ({top_prod['product_name']}) led sales with "
                    f"{fmt_money(float(top_prod['net_revenue']), cur)} ({top_share or 0.0:.1f}% of store sales)"
                    + (f" and {top_margin:.2f}% margin." if top_margin is not None else ".")
                ),
                conflict_tags={f"product:{top_pid}"},
            )

    # 6. Product period-over-period declines across complete months
    if enriched_included_df is not None and not enriched_included_df.empty and eligible_product_ids:
        eligible_df = enriched_included_df[enriched_included_df["product_id"].astype(str).isin(eligible_product_ids)]
        detect_entity_monthly_declines(
            enriched_included_df=eligible_df,
            group_cols=["product_id", "product_name"],
            business_area="product",
            complete_month_names=[m["month"] for m in complete_months],
            total_net_revenue=total_net_rev,
            product_shares={
                str(p["product_id"]): safe_rate_pct(float(p["net_revenue"]), total_net_rev)
                for p in products
            },
            thresholds=thresholds,
            builder=builder,
        )
