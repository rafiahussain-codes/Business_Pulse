"""Investigates one detected issue and lists its confirmed facts and possible causes."""

from __future__ import annotations

import sqlite3
from typing import Any

from business_agent.investigation.factors import (
    MIN_SAME_PRODUCT_CHANGE_PCT,
    build_factor_change,
    same_product_changes,
)
from business_agent.investigation.scope import (
    check_incomplete_month_warning,
    is_standing_issue,
    parse_issue_scope,
)
from business_agent.investigation.sql_metrics import (
    sql_period_metrics,
    sql_segment_contributions,
    sql_static_segment_breakdown,
)

CONCENTRATION_SINGLE_PRODUCT_SHARE_PCT = 70.0

MEANINGFUL_FACTOR_CHANGE_PCT = 5.0

MEANINGFUL_DISCOUNT_RATE_CHANGE_PTS = 2.0


def investigate_single_issue(
    issue: dict[str, Any],
    conn: sqlite3.Connection,
    available_months: list[str],
    store_metrics: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Investigate one Module 2 detected issue using SQL + Pandas period and segment analysis."""
    scope = parse_issue_scope(issue, available_months)
    prev_period = scope["prev_period"]
    curr_period = scope["curr_period"]
    product_id = scope["product_id"]
    category = scope["category"]
    metric = scope["affected_metric"]
    issue_name = str(issue.get("issue_name") or "")

    evidence: list[str] = []
    possible_factors: list[str] = []
    limitations: list[str] = [
        "Transactional sales data only: external factors (competitor pricing, marketing campaigns, stockouts, or seasonal demand shifts) are not observable in this dataset."
    ]

    standing = is_standing_issue(issue)
    has_comparable_periods = prev_period is not None and curr_period is not None and not standing
    if standing:
        prev_period, curr_period = None, "Whole period"
    prev_m: dict[str, Any] = {}
    curr_m: dict[str, Any] = {}

    if has_comparable_periods:
        prev_m = sql_period_metrics(conn, prev_period, product_id=product_id, category=category)
        curr_m = sql_period_metrics(conn, curr_period, product_id=product_id, category=category)
        if prev_m["line_count"] == 0 or curr_m["line_count"] == 0:
            has_comparable_periods = False
            limitations.append(
                f"Insufficient comparable period records for scope "
                f"(prev={prev_period}: {prev_m['line_count']} row(s), curr={curr_period}: {curr_m['line_count']} row(s))."
            )
        else:
            inc_warn = check_incomplete_month_warning(prev_m, curr_m, prev_period, curr_period)
            if inc_warn:
                limitations.append(inc_warn)
    elif standing:
        limitations.append("Compares the whole period in the file with the store average.")
    else:
        limitations.append(
            f"Only {len(available_months)} month(s) of history available; period-over-period comparison is not possible."
        )

    # Full-scope static metrics (always available even with 1 month)
    full_m = sql_period_metrics(conn, None, product_id=product_id, category=category)

    # Actual change block
    if has_comparable_periods:
        if metric == "profit_margin_pct":
            actual_change = build_factor_change(
                prev_m["profit_margin_pct"], curr_m["profit_margin_pct"], is_percentage_points=True
            )
        elif metric == "discount_amount":
            actual_change = build_factor_change(prev_m["discount_amount"], curr_m["discount_amount"])
        elif metric == "gross_profit":
            actual_change = build_factor_change(prev_m["gross_profit"], curr_m["gross_profit"])
        elif metric == "orders":
            actual_change = build_factor_change(float(prev_m["orders"]), float(curr_m["orders"]))
        elif metric == "units":
            actual_change = build_factor_change(prev_m["units"], curr_m["units"])
        elif metric == "average_order_value":
            prev_aov = round(prev_m["net_revenue"] / prev_m["orders"], 2) if prev_m["orders"] > 0 else None
            curr_aov = round(curr_m["net_revenue"] / curr_m["orders"], 2) if curr_m["orders"] > 0 else None
            actual_change = build_factor_change(prev_aov, curr_aov)
        else:
            actual_change = build_factor_change(prev_m["net_revenue"], curr_m["net_revenue"])
    else:
        actual_change = {
            "previous": issue.get("previous_value"),
            "current": issue.get("current_value"),
            "delta": None,
            "percentage_change": issue.get("percentage_change"),
        }

    # Quantity, price, cost, and discount changes
    if has_comparable_periods:
        qty_changes = build_factor_change(prev_m["units"], curr_m["units"])
        price_changes = build_factor_change(prev_m["avg_unit_price"], curr_m["avg_unit_price"])
        cost_changes = build_factor_change(prev_m["avg_unit_cost"], curr_m["avg_unit_cost"])
        discount_changes = {
            "amount": build_factor_change(prev_m["discount_amount"], curr_m["discount_amount"]),
            "rate_pct": build_factor_change(
                prev_m["discount_rate_pct"], curr_m["discount_rate_pct"], is_percentage_points=True
            ),
        }
    else:
        qty_changes = {"previous": None, "current": full_m["units"], "delta": None, "percentage_change": None}
        price_changes = {"previous": None, "current": full_m["avg_unit_price"], "delta": None, "percentage_change": None}
        cost_changes = {"previous": None, "current": full_m["avg_unit_cost"], "delta": None, "percentage_change": None}
        discount_changes = {
            "amount": {"previous": None, "current": full_m["discount_amount"], "delta": None, "percentage_change": None},
            "rate_pct": {"previous": None, "current": full_m["discount_rate_pct"], "delta": None, "percentage_change": None},
        }

    # Main contributing products & categories
    contrib_metric = "gross_profit" if metric in ("gross_profit", "profit_margin_pct") else "net_revenue"
    main_products: list[dict[str, Any]] = []
    main_categories: list[dict[str, Any]] = []

    if has_comparable_periods and product_id is None:
        main_products = sql_segment_contributions(
            conn,
            prev_period,
            curr_period,
            level="product",
            metric=contrib_metric,
            category_filter=category,
            top_n=5,
        )
        if category is None:
            main_categories = sql_segment_contributions(
                conn,
                prev_period,
                curr_period,
                level="category",
                metric=contrib_metric,
                top_n=5,
            )
    else:
        # Static breakdown for single-period, negative-profit, low-margin, or discount issues
        sort_field = "discount_rate_pct" if metric == "discount_amount" else (
            "profit_margin_pct" if metric == "profit_margin_pct" else "gross_profit"
        )
        asc = sort_field != "discount_rate_pct"
        main_products = sql_static_segment_breakdown(
            conn,
            level="product",
            sort_by=sort_field,
            ascending=asc,
            category_filter=category,
            product_id_filter=product_id,
            top_n=5,
        )
        if category is None and product_id is None:
            main_categories = sql_static_segment_breakdown(
                conn,
                level="category",
                sort_by=sort_field,
                ascending=asc,
                top_n=5,
            )

    # -----------------------------------------------------------------------
    # Synthesize Evidence & Possible Contributing Factors (never claim causation)
    # -----------------------------------------------------------------------
    if has_comparable_periods:
        qty_pct = qty_changes["percentage_change"]
        price_pct = price_changes["percentage_change"]
        cost_pct = cost_changes["percentage_change"]
        disc_rate_pts = discount_changes["rate_pct"]["delta"]
        same_price_pct, same_cost_pct = price_pct, cost_pct
        if product_id is None:
            same = same_product_changes(conn, prev_period, curr_period, category)
            same_price_pct, same_cost_pct = same["price"], same["cost"]
            moved = [p for p in (price_pct, cost_pct) if p is not None and abs(p) >= MEANINGFUL_FACTOR_CHANGE_PCT]
            steady = all(p is None or abs(p) < MIN_SAME_PRODUCT_CHANGE_PCT for p in (same_price_pct, same_cost_pct))
            if moved and steady:
                evidence.append("Prices and costs of the same products did not change; customers bought different items.")
                if metric in ("net_revenue", "gross_profit", "profit_margin_pct", "average_order_value"):
                    possible_factors.append("Customers bought a different mix of products.")
        disc_amt_pct = discount_changes["amount"]["percentage_change"]

        if qty_pct is not None and abs(qty_pct) >= MEANINGFUL_FACTOR_CHANGE_PCT:
            direction = "decreased" if qty_pct < 0 else "increased"
            evidence.append(
                f"Sales quantity {direction} by {qty_pct:+.2f}% "
                f"({qty_changes['previous']} -> {qty_changes['current']} units)."
            )
            if qty_pct < 0 and metric in ("net_revenue", "gross_profit", "units", "orders"):
                possible_factors.append(
                    f"Lower sales quantity ({qty_pct:+.2f}%) is associated with the {metric.replace('_', ' ')} decline."
                )

        if price_pct is not None and abs(price_pct) >= MEANINGFUL_FACTOR_CHANGE_PCT:
            direction = "decreased" if price_pct < 0 else "increased"
            evidence.append(
                f"Average unit selling price {direction} by {price_pct:+.2f}% "
                f"({price_changes['previous']} -> {price_changes['current']})."
            )
            if price_pct < 0 and (same_price_pct or 0) <= -MIN_SAME_PRODUCT_CHANGE_PCT and metric in ("net_revenue", "gross_profit", "profit_margin_pct", "average_order_value"):
                possible_factors.append(
                    f"Lower average selling prices ({same_price_pct:+.2f}% for the same products) are associated with reduced {metric.replace('_', ' ')}."
                )

        if cost_pct is not None and abs(cost_pct) >= MEANINGFUL_FACTOR_CHANGE_PCT:
            direction = "increased" if cost_pct > 0 else "decreased"
            evidence.append(
                f"Average unit cost {direction} by {cost_pct:+.2f}% "
                f"({cost_changes['previous']} -> {cost_changes['current']})."
            )
            if cost_pct > 0 and (same_cost_pct or 0) >= MIN_SAME_PRODUCT_CHANGE_PCT and metric in ("gross_profit", "profit_margin_pct"):
                possible_factors.append(
                    f"Higher unit costs ({same_cost_pct:+.2f}% for the same products) directly reduced profitability."
                )

        if disc_rate_pts is not None and abs(disc_rate_pts) >= MEANINGFUL_DISCOUNT_RATE_CHANGE_PTS:
            direction = "increased" if disc_rate_pts > 0 else "decreased"
            evidence.append(
                f"Discount rate {direction} by {disc_rate_pts:+.2f} percentage points "
                f"({discount_changes['rate_pct']['previous']}% -> {discount_changes['rate_pct']['current']}%)."
            )
            if disc_rate_pts > 0 and metric in ("net_revenue", "gross_profit", "profit_margin_pct", "discount_amount"):
                possible_factors.append(
                    f"Increased discounting (+{disc_rate_pts:.2f} pts) reduced net revenue realization and profit margin."
                )
        elif disc_amt_pct is not None and disc_amt_pct > 25.0 and metric == "discount_amount":
            evidence.append(
                f"Total discount deductions rose {disc_amt_pct:+.2f}% "
                f"({discount_changes['amount']['previous']} -> {discount_changes['amount']['current']})."
            )
            possible_factors.append(
                f"Higher discount deductions (+{disc_amt_pct:.2f}%) increased promotional spend."
            )

        # Product concentration check (for overall, monthly, or category declines)
        if main_products and actual_change.get("delta") is not None and actual_change["delta"] < 0:
            top_p = main_products[0]
            share = top_p.get("contribution_share_pct")
            if share is not None and share >= CONCENTRATION_SINGLE_PRODUCT_SHARE_PCT:
                p_label = f"{top_p['product_id']} ({top_p['product_name']})"
                evidence.append(
                    f"Product {p_label} accounted for {share:.2f}% of the change "
                    f"(delta: {top_p['delta']:+,.2f})."
                )
                possible_factors.append(
                    f"Decline is concentrated in a single product: {p_label} ({share:.2f}% share of decline)."
                )
            else:
                declining_prods = [p for p in main_products if p.get("delta", 0) < 0]
                if len(declining_prods) >= 2:
                    names = ", ".join(f"{p['product_id']} ({p['delta']:+,.2f})" for p in declining_prods[:3])
                    evidence.append(
                        f"Decline is spread across {len(declining_prods)} product(s): {names}."
                    )
                    possible_factors.append(
                        f"Decline is spread across multiple products ({len(declining_prods)} contributing products)."
                    )

        if main_categories and actual_change.get("delta") is not None and actual_change["delta"] < 0:
            top_c = main_categories[0]
            c_share = top_c.get("contribution_share_pct")
            if c_share is not None and c_share > 0:
                evidence.append(
                    f"Category '{top_c['category']}' contributed {c_share:.2f}% of the total change "
                    f"(delta: {top_c['delta']:+,.2f})."
                )

    # Static profitability / discount / margin evidence (works even with 1 month!)
    if "negative" in issue_name.lower() or "margin" in issue_name.lower() or "discount" in issue_name.lower():
        if full_m["avg_unit_cost"] is not None and full_m["avg_selling_price"] is not None:
            if full_m["avg_unit_cost"] > full_m["avg_selling_price"]:
                evidence.append(
                    f"Average unit cost ({full_m['avg_unit_cost']:,.2f}) exceeds average net selling price "
                    f"({full_m['avg_selling_price']:,.2f}), producing negative unit economics."
                )
                possible_factors.append(
                    "Unit cost exceeds net selling price after discounts, directly causing negative gross profit."
                )
            elif full_m["avg_unit_price"] and (full_m["avg_unit_cost"] / full_m["avg_unit_price"]) >= 0.75:
                ratio = round((full_m["avg_unit_cost"] / full_m["avg_unit_price"]) * 100.0, 2)
                evidence.append(
                    f"High unit cost-to-price ratio ({ratio:.2f}%: cost {full_m['avg_unit_cost']:,.2f} vs "
                    f"price {full_m['avg_unit_price']:,.2f})."
                )
                possible_factors.append(
                    f"High unit cost relative to selling price ({ratio:.2f}% cost ratio) compresses profit margin."
                )

        if full_m["discount_rate_pct"] is not None and full_m["discount_rate_pct"] >= 15.0:
            evidence.append(
                f"Discounts deduct {full_m['discount_amount']:,.2f} "
                f"({full_m['discount_rate_pct']:.2f}% of gross sales {full_m['gross_sales']:,.2f})."
            )
            possible_factors.append(
                f"High discount level ({full_m['discount_rate_pct']:.2f}% of gross sales) is associated with compressed margins."
            )

    # A weak product, category or channel: compare its cost and discounts with the whole store.
    if standing and store_metrics and ("margin" in issue_name.lower() or "discount" in issue_name.lower()):
        store_m = store_metrics
        if full_m["avg_unit_cost"] and full_m["avg_unit_price"] and store_m["avg_unit_cost"] and store_m["avg_unit_price"]:
            own_cost = full_m["avg_unit_cost"] / full_m["avg_unit_price"] * 100
            store_cost = store_m["avg_unit_cost"] / store_m["avg_unit_price"] * 100
            evidence.append(
                f"Product cost is {own_cost:.1f}% of the list price here, compared with {store_cost:.1f}% across the store."
            )
            if own_cost - store_cost >= 3:
                possible_factors.append(
                    f"It costs more to buy relative to its price: {own_cost:.1f}% of the list price, "
                    f"compared with {store_cost:.1f}% across the store."
                )
        own_disc, store_disc = full_m["discount_rate_pct"], store_m["discount_rate_pct"]
        if own_disc is not None and store_disc is not None and own_disc - store_disc >= 2:
            possible_factors.append(
                f"It is discounted more: {own_disc:.1f}% of sales, compared with {store_disc:.1f}% across the store."
            )

    # Confidence level & explicit 'Insufficient data to determine.' fallback
    if not possible_factors:
        possible_factors.append("Insufficient data to determine.")
        confidence_level = "Insufficient"
        limitations.append(
            "No single internal transactional driver (quantity, price, cost, or discount) met materiality "
            "thresholds or sufficient historical depth to explain this issue."
        )
    elif not has_comparable_periods:
        confidence_level = "Medium" if evidence else "Insufficient"
    elif any("Incomplete month warning" in lim for lim in limitations):
        confidence_level = "Low"
    elif len(possible_factors) == 1:
        confidence_level = "High"
    else:
        confidence_level = "Medium"

    return {
        "issue_id": issue.get("issue_id"),
        "original_detected_problem": issue_name,
        "affected_metric": metric,
        "current_period": curr_period,
        "previous_period": prev_period,
        "actual_change": actual_change,
        "main_contributing_products": main_products,
        "main_contributing_categories": main_categories,
        "relevant_quantity_changes": qty_changes,
        "relevant_price_changes": price_changes,
        "relevant_cost_changes": cost_changes,
        "relevant_discount_changes": discount_changes,
        "evidence": evidence,
        "possible_contributing_factors": possible_factors,
        "confidence_level": confidence_level,
        "missing_information_or_limitations": limitations,
    }
