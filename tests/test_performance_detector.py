"""Automated tests for BusinessPulse Analytics Agent 2 - Module 2: Performance Detector.

Tests store-agnostic detection across diverse made-up stores:
  - Growing store, declining store (sudden & gradual margin falls + incomplete month),
  - Healthy store (zero invented issues, conflict-free Good News),
  - Short history (only 2 months, 1 month),
  - Missing columns (no unit_cost, no sales_channel, no order_status),
  - Relative channel & product comparisons vs store averages,
  - Small-sample gate (< 5 orders) and money-at-risk severity (very small -> Informational),
  - Plain wording, selected currency, and Matplotlib chart generation.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from business_agent.kpi_calculator import calculate_kpis, load_validated_inputs
from business_agent.performance_detector import (
    DEFAULT_VISUALIZATIONS_DIR,
    detect_performance_issues,
)
from config import DEFAULT_REPORTS_DIR, PERFORMANCE_DETECTION_SETTINGS

REQUIRED_ISSUE_KEYS = {
    "issue_id",
    "issue_name",
    "business_area",
    "affected_entity",
    "current_value",
    "previous_value",
    "percentage_change",
    "money_impact",
    "money_impact_pct_of_revenue",
    "currency",
    "detection_rule",
    "severity",
    "explanation",
}


def _meta(name: str, unit: str = "percentage", *, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    m: dict[str, Any] = {
        "file_name": name,
        "analysis_readiness": "ready",
        "final_quality_check_passed": True,
        "discount_metadata": {"source_column": "discount", "unit": unit},
    }
    if extra:
        m.update(extra)
    return m


def _check_issue_schema(report: dict[str, Any]) -> bool:
    json.dumps(report)  # Must be JSON-serializable
    for issue in report["issues"]:
        if not REQUIRED_ISSUE_KEYS.issubset(issue.keys()):
            return False
        if issue["severity"] not in ("Critical", "Warning", "Informational"):
            return False
    return True


def _make_orders(
    prefix: str,
    dates: list[str],
    *,
    product_id: str,
    product_name: str,
    category: str,
    qty: int = 2,
    unit_price: float = 100.0,
    unit_cost: float | None = 50.0,
    discount: float = 0.0,
    status: str = "Delivered",
    channel: str | None = None,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for idx, d in enumerate(dates):
        row: dict[str, Any] = {
            "order_id": f"{prefix}-{idx}",
            "order_date": d,
            "product_id": product_id,
            "product_name": product_name,
            "category": category,
            "quantity": qty,
            "unit_price": unit_price,
            "discount": discount,
            "order_status": status,
        }
        if unit_cost is not None:
            row["unit_cost"] = unit_cost
        if channel is not None:
            row["sales_channel"] = channel
        rows.append(row)
    return rows


# ---------------------------------------------------------------------------
# Core Rule & Compatibility Tests
# ---------------------------------------------------------------------------
def test_1_revenue_declining_store() -> tuple[str, bool]:
    rows = _make_orders(
        "R1", ["2026-01-05", "2026-01-10", "2026-01-15", "2026-01-20", "2026-01-28"],
        product_id="SKU1", product_name="Standing Desk", category="Office", qty=4, unit_price=100.0, unit_cost=50.0,
    ) + _make_orders(
        "R2", ["2026-02-05", "2026-02-10", "2026-02-15", "2026-02-20", "2026-02-28"],
        product_id="SKU1", product_name="Standing Desk", category="Office", qty=2, unit_price=100.0, unit_cost=50.0,
    )
    df = pd.DataFrame(rows)
    kpi = calculate_kpis(df, _meta("declining_rev.csv"))
    rep = detect_performance_issues(kpi, validated_df=df, currency="USD")

    rev_issues = [i for i in rep["issues"] if i["issue_name"] == "Overall Revenue Declining"]
    mom_issues = [i for i in rep["issues"] if i["issue_name"] == "Month-over-Month Revenue Decline"]
    prod_issues = [i for i in rep["issues"] if i["issue_name"] == "Product Revenue Declining"]
    cat_issues = [i for i in rep["issues"] if i["issue_name"] == "Category Revenue Declining"]

    ok = (
        rep["status"] == "success"
        and _check_issue_schema(rep)
        and len(rev_issues) == 1
        and rev_issues[0]["severity"] == "Critical"
        and rev_issues[0]["percentage_change"] == -50.0
        and "USD" in rev_issues[0]["explanation"]
        and len(mom_issues) == 1
        and len(prod_issues) == 1
        and len(cat_issues) == 1
    )
    return ("1. Declining store revenue detected across overall, monthly, product, category", ok)


def test_2_declining_store_sudden_and_slow_margin_and_incomplete_month() -> tuple[str, bool]:
    # Made-up store "MetroGadgets" in EUR:
    # Slow steady margin drop across 5 complete months (45% -> 43% -> 41% -> 39% -> 37%):
    # each individual month drops only -2 pts (< 3.0 sudden threshold), so slow-fall detector must catch it!
    # Plus Month 6 stops on day 08 (incomplete trailing month) -> must be excluded cleanly!
    rows: list[dict[str, Any]] = []
    costs = [55.0, 57.0, 59.0, 61.0, 63.0]
    for m_idx, cost in enumerate(costs, start=1):
        month_dates = [f"2026-0{m_idx}-05", f"2026-0{m_idx}-12", f"2026-0{m_idx}-19", f"2026-0{m_idx}-27"]
        rows.extend(
            _make_orders(
                f"M{m_idx}", month_dates,
                product_id="G1", product_name="Smart Watch", category="Wearables",
                qty=5, unit_price=100.0, unit_cost=cost, channel="DirectSite",
            )
        )
    # Incomplete month 6 ending on day 08 with low volume
    rows.extend(
        _make_orders(
            "M6", ["2026-06-03", "2026-06-08"],
            product_id="G1", product_name="Smart Watch", category="Wearables",
            qty=1, unit_price=100.0, unit_cost=63.0, channel="DirectSite",
        )
    )
    df = pd.DataFrame(rows)
    kpi = calculate_kpis(df, _meta("slow_margin_incomplete.csv"))
    rep = detect_performance_issues(kpi, validated_df=df, currency="EUR")

    gradual = [i for i in rep["issues"] if i["issue_name"] == "Gradual Profit Margin Decline"]
    skipped_keys = set(rep["metadata"]["skipped_checks"])
    # Incomplete 2026-06 must NOT cause false revenue collapse warning
    false_incomplete_drop = [
        i for i in rep["issues"] if "2026-06" in (i.get("affected_entity") or "") and "Revenue" in i["issue_name"]
    ]
    ok = (
        rep["status"] == "success"
        and _check_issue_schema(rep)
        and "incomplete_latest_month" in skipped_keys
        and rep["metadata"]["months_analyzed"] == 5
        and len(false_incomplete_drop) == 0
        and len(gradual) == 1
        and "EUR" in gradual[0]["explanation"]
    )
    return ("2. Declining store: gradual margin fall caught & incomplete month excluded", ok)


def test_3_sudden_margin_drop_overall_and_by_month() -> tuple[str, bool]:
    # Store loses margin suddenly in Month 3 (50% -> 50% -> 20% -> 45% -> 45%):
    # catches M2->M3 monthly drop AND latest complete period vs earlier baseline when latest falls!
    rows = (
        _make_orders("S1", ["2026-01-05", "2026-01-12", "2026-01-20", "2026-01-26", "2026-01-28"], product_id="A1", product_name="Lamp", category="Home", unit_price=100.0, unit_cost=50.0)
        + _make_orders("S2", ["2026-02-05", "2026-02-12", "2026-02-20", "2026-02-26", "2026-02-28"], product_id="A1", product_name="Lamp", category="Home", unit_price=100.0, unit_cost=50.0)
        + _make_orders("S3", ["2026-03-05", "2026-03-12", "2026-03-20", "2026-03-26", "2026-03-28"], product_id="A1", product_name="Lamp", category="Home", unit_price=100.0, unit_cost=80.0)
    )
    df = pd.DataFrame(rows)
    kpi = calculate_kpis(df, _meta("sudden_margin.csv"))
    rep = detect_performance_issues(kpi, validated_df=df)

    overall_margin = [i for i in rep["issues"] if i["business_area"] == "overall" and "Margin" in i["issue_name"]]
    mom_margin = [i for i in rep["issues"] if i["issue_name"] == "Month-over-Month Margin Decline"]
    ok = (
        rep["status"] == "success"
        and _check_issue_schema(rep)
        and len(overall_margin) >= 1
        and len(mom_margin) == 1
        and mom_margin[0]["affected_entity"] == "2026-02 -> 2026-03"
        and mom_margin[0]["percentage_change"] == -30.0
    )
    return ("3. Sudden profit margin drop caught overall and by month", ok)


def test_4_growing_store_healthy_and_good_news() -> tuple[str, bool]:
    # Made-up store "CedarCraft Home" in USD: 4 growing months, expanding margin, low discounts & low returns
    rows: list[dict[str, Any]] = []
    for m_idx, (qty, cost) in enumerate([(5, 58.0), (6, 54.0), (7, 50.0), (8, 46.0)], start=1):
        dates = [f"2026-0{m_idx}-04", f"2026-0{m_idx}-11", f"2026-0{m_idx}-18", f"2026-0{m_idx}-26"]
        rows.extend(_make_orders(f"GA{m_idx}", dates, product_id="H1", product_name="Oak Chair", category="Furniture", qty=qty, unit_price=100.0, unit_cost=cost, discount=4.0, channel="Online"))
        rows.extend(_make_orders(f"GB{m_idx}", dates, product_id="H2", product_name="Linen Cushion", category="Decor", qty=qty, unit_price=95.0, unit_cost=cost - 3.0, discount=4.0, channel="Boutique"))
    df = pd.DataFrame(rows)
    kpi = calculate_kpis(df, _meta("growing_store.csv"))
    rep = detect_performance_issues(kpi, validated_df=df, currency="USD")

    ok = (
        rep["status"] == "success"
        and _check_issue_schema(rep)
        and rep["overall_performance_summary"]["health_status"] == "Healthy"
        and len(rep["issues_by_severity"]["Critical"]) == 0
        and len(rep["issues_by_severity"]["Warning"]) == 0
        and any("Improving Profit Margin" in g["indicator"] for g in rep["good_news"])
        and any("USD" in g["detail"] for g in rep["good_news"])
    )
    return ("4. Growing store -> Healthy, zero Critical/Warning, positive Good news", ok)


def test_5_healthy_store_zero_invented_problems() -> tuple[str, bool]:
    # Made-up store "BrightLeaf Books" in GBP: steady margins (~30%, even though <40%, consistent across store),
    # identical discount (~5%), low returns (5%), 2 channels & 2 balanced products -> ZERO invented issues!
    rows: list[dict[str, Any]] = []
    for m_idx in range(1, 5):
        dates = [f"2026-0{m_idx}-03", f"2026-0{m_idx}-09", f"2026-0{m_idx}-16", f"2026-0{m_idx}-22", f"2026-0{m_idx}-28"]
        rows.extend(_make_orders(f"BA{m_idx}", dates, product_id="B1", product_name="Hardcover Atlas", category="Books", qty=3, unit_price=40.0, unit_cost=26.0, discount=5.0, channel="Web"))
        rows.extend(_make_orders(f"BB{m_idx}", dates, product_id="B2", product_name="Field Journal", category="Stationery", qty=3, unit_price=40.0, unit_cost=26.0, discount=5.0, channel="Partner"))
    df = pd.DataFrame(rows)
    kpi = calculate_kpis(df, _meta("healthy_store.csv"))
    rep = detect_performance_issues(kpi, validated_df=df, currency="GBP")

    ok = (
        rep["status"] == "success"
        and _check_issue_schema(rep)
        and rep["total_issues_detected"] == 0
        and rep["overall_performance_summary"]["health_status"] == "Healthy"
        and len(rep["good_news"]) >= 4
    )
    return ("5. Healthy store gets zero invented problems", ok)


def test_6_two_months_only_store() -> tuple[str, bool]:
    # Made-up store with only 2 months of data -> compares month 1 vs month 2 cleanly, skips 3+ & 4+ month checks
    rows = (
        _make_orders("TM1", [f"2026-01-{d:02d}" for d in (4, 8, 12, 16, 20, 26)], product_id="T1", product_name="Yoga Mat", category="Fitness", qty=4, unit_price=50.0, unit_cost=25.0)
        + _make_orders("TM2", [f"2026-02-{d:02d}" for d in (4, 8, 12, 16, 20, 26)], product_id="T1", product_name="Yoga Mat", category="Fitness", qty=4, unit_price=50.0, unit_cost=25.0)
    )
    df = pd.DataFrame(rows)
    kpi = calculate_kpis(df, _meta("two_months.csv"))
    rep = detect_performance_issues(kpi, validated_df=df)

    skipped_keys = set(rep["metadata"]["skipped_checks"])
    ok = (
        rep["status"] == "success"
        and _check_issue_schema(rep)
        and rep["metadata"]["months_analyzed"] == 2
        and "gradual_margin_trend" in skipped_keys
        and "monthly_anomaly_detection" in skipped_keys
        and "overall_trends" not in skipped_keys
        and "monthly_trends" not in skipped_keys
        and rep["overall_performance_summary"]["health_status"] == "Healthy"
    )
    return ("6. Only 2 months of data compares the 2 periods & skips longer trends", ok)


def test_7_missing_cost_column_and_missing_channel_column() -> tuple[str, bool]:
    # Case A: No unit_cost AND no sales_channel -> skips profit/margin & channel checks cleanly, still checks revenue
    rows = (
        _make_orders("MC1", [f"2026-01-{d:02d}" for d in (5, 10, 15, 20, 25)], product_id="P1", product_name="Canvas Bag", category="Bags", qty=10, unit_price=100.0, unit_cost=None, channel=None)
        + _make_orders("MC2", [f"2026-02-{d:02d}" for d in (5, 10, 15, 20, 25)], product_id="P1", product_name="Canvas Bag", category="Bags", qty=6, unit_price=100.0, unit_cost=None, channel=None)
    )
    df = pd.DataFrame(rows)
    meta_nc = {
        "file_name": "no_cost_no_channel.csv",
        "analysis_readiness": "partial",
        "allowed_analyses": ["revenue_analysis", "monthly_performance_analysis"],
        "discount_metadata": {"source_column": "discount", "unit": "percentage"},
    }
    kpi = calculate_kpis(df, meta_nc)
    rep = detect_performance_issues(kpi, validated_df=df, generate_charts=True, charts_dir=DEFAULT_VISUALIZATIONS_DIR)

    skipped_keys = set(rep["metadata"]["skipped_checks"])
    skipped_reasons = {s["check"]: s["reason"].lower() for s in rep["skipped_checks"]}
    rev_issues = [i for i in rep["issues"] if i["issue_name"] == "Overall Revenue Declining"]
    profit_issues = [i for i in rep["issues"] if "Profit" in i["issue_name"] or "Margin" in i["issue_name"]]

    # Case B: Missing order_status column (assumed Delivered by Agent 1) -> skips return checks without assuming 0% returns
    df_no_status = df.drop(columns=["order_status"]).assign(unit_cost=50.0, sales_channel="Web")
    meta_ns = _meta("no_status.csv", extra={"assumed_order_status": True})
    kpi_ns = calculate_kpis(df_no_status, meta_ns)
    rep_ns = detect_performance_issues(kpi_ns, validated_df=df_no_status)

    ok = (
        rep["status"] == "success"
        and _check_issue_schema(rep)
        and "profit_and_margin_checks" in skipped_keys
        and "channel_performance" in skipped_keys
        and "zero cost" in skipped_reasons["profit_and_margin_checks"]
        and "channel" in skipped_reasons["channel_performance"]
        and len(rev_issues) == 1
        and len(profit_issues) == 0
        and len(rep["charts"]) >= 4
        and "return_rate_checks" in set(rep_ns["metadata"]["skipped_checks"])
    )
    return ("7. Missing cost, channel, and order_status skip only affected checks safely", ok)


def test_8_small_samples_and_very_small_sales_severity() -> tuple[str, bool]:
    # Store with:
    # - P_CORE: 10 orders, rev 10,000, margin 50%
    # - P_TINY_ORDERS: only 2 orders (< 5 min) with negative profit & 40% discount -> MUST be skipped (not judged)!
    # - P_SMALL_SALES: 6 orders (>= 5 orders) total rev = 120 (~1.1% of store < 2%) with negative profit -> MUST be Informational!
    # - Channel 'PopUpBooth': only 2 orders (< 5 min) with 50% return rate -> MUST be skipped (not judged)!
    rows = (
        _make_orders("CORE", [f"2026-01-{d:02d}" for d in range(2, 22, 2)], product_id="P_CORE", product_name="Core Sofa", category="Main", qty=10, unit_price=100.0, unit_cost=50.0, discount=0.0, channel="MainSite")
        + _make_orders("FEWO", ["2026-01-05", "2026-01-10"], product_id="P_TINY_ORDERS", product_name="Sample Rug", category="Test", qty=1, unit_price=100.0, unit_cost=120.0, discount=40.0, channel="MainSite")
        + _make_orders("SMLS", [f"2026-01-{d:02d}" for d in range(3, 15, 2)], product_id="P_SMALL_SALES", product_name="Sticker Pack", category="Mini", qty=1, unit_price=20.0, unit_cost=25.0, discount=0.0, channel="MainSite")
        + _make_orders("POP1", ["2026-01-07"], product_id="P_CORE", product_name="Core Sofa", category="Main", qty=1, unit_price=100.0, unit_cost=50.0, discount=0.0, status="Delivered", channel="PopUpBooth")
        + _make_orders("POP2", ["2026-01-09"], product_id="P_CORE", product_name="Core Sofa", category="Main", qty=1, unit_price=100.0, unit_cost=50.0, discount=0.0, status="Returned", channel="PopUpBooth")
    )
    df = pd.DataFrame(rows)
    kpi = calculate_kpis(df, _meta("small_samples.csv"))
    rep = detect_performance_issues(kpi, validated_df=df)

    judged_tiny_orders = [i for i in rep["issues"] if "P_TINY_ORDERS" in (i.get("affected_entity") or "")]
    judged_popup = [i for i in rep["issues"] if "PopUpBooth" in (i.get("affected_entity") or "")]
    small_sales_issues = [i for i in rep["issues"] if "P_SMALL_SALES" in (i.get("affected_entity") or "")]
    skipped_keys = set(rep["metadata"]["skipped_checks"])

    ok = (
        rep["status"] == "success"
        and _check_issue_schema(rep)
        and len(judged_tiny_orders) == 0
        and len(judged_popup) == 0
        and "small_sample_products" in skipped_keys
        and "small_sample_channels" in skipped_keys
        and len(small_sales_issues) >= 1
        and all(i["severity"] == "Informational" for i in small_sales_issues)
    )
    return ("8. Small samples (<5 orders) skipped; very small sales (<2%) Informational", ok)


def test_9_store_relative_channel_product_and_no_conflicting_good_news() -> tuple[str, bool]:
    # Store average: margin ~30%, discount ~6%, return ~8%
    # - Channel 'StoreWeb' (10 orders): 40% margin, 2% disc, 0% returns -> healthy Good news
    # - Channel 'ThirdParty' (10 orders): 15% margin (-15+ pts below store avg), 16% disc (+10 pts), 30% returns (+22 pts)
    #   -> Flagged vs store average AND must NOT appear in good_news!
    # - Product 'P_DISCOUNT' (6 orders): 22% discount vs store avg -> Flagged AND must NOT appear in good_news!
    rows = (
        _make_orders("W", [f"2026-01-{d:02d}" for d in range(2, 22, 2)], product_id="P_CORE", product_name="Winter Coat", category="Apparel", qty=5, unit_price=100.0, unit_cost=58.0, discount=2.0, status="Delivered", channel="StoreWeb")
        + _make_orders("TPD", [f"2026-01-{d:02d}" for d in range(3, 17, 2)], product_id="P_DISC", product_name="Promo Jacket", category="Promo", qty=4, unit_price=100.0, unit_cost=65.0, discount=20.0, status="Delivered", channel="ThirdParty")
        + _make_orders("TPR", ["2026-01-19", "2026-01-21", "2026-01-23"], product_id="P_DISC", product_name="Promo Jacket", category="Promo", qty=4, unit_price=100.0, unit_cost=65.0, discount=0.0, status="Returned", channel="ThirdParty")
    )
    df = pd.DataFrame(rows)
    kpi = calculate_kpis(df, _meta("relative_checks.csv"))
    rep = detect_performance_issues(kpi, validated_df=df, currency="CAD")

    tp_issues = [i["issue_name"] for i in rep["issues"] if i.get("affected_entity") == "ThirdParty"]
    p_disc_issues = [i["issue_name"] for i in rep["issues"] if "P_DISC" in (i.get("affected_entity") or "")]
    good_text = " ".join(f"{g['indicator']} {g['detail']}" for g in rep["good_news"])

    ok = (
        rep["status"] == "success"
        and _check_issue_schema(rep)
        and "Low Channel Profit Margin" in tp_issues
        and "High Channel Discounts" in tp_issues
        and "High Channel Return Rate" in tp_issues
        and "High Product Discounts vs Store Average" in p_disc_issues
        and "ThirdParty" not in good_text
        and "P_DISC" not in good_text
        and "StoreWeb" in good_text
        and all("CAD" in i["explanation"] for i in rep["issues"] if i.get("money_impact") is not None)
    )
    return ("9. Store-average channel/product comparison & zero conflicting Good news", ok)


def test_10_settings_editable_and_single_month_and_zero_safe() -> tuple[str, bool]:
    # 1. Verify defaults come from config.PERFORMANCE_DETECTION_SETTINGS
    df_one = pd.DataFrame(
        _make_orders("SM", [f"2026-01-{d:02d}" for d in range(2, 14, 2)], product_id="P1", product_name="Solo", category="A", unit_price=100.0, unit_cost=50.0)
    )
    kpi_one = calculate_kpis(df_one, _meta("single.csv"))
    rep_one = detect_performance_issues(kpi_one, validated_df=df_one)

    # 2. Zero price / all pending
    df_zero = pd.DataFrame(
        _make_orders("Z", [f"2026-01-{d:02d}" for d in (5, 10, 15, 20, 25)], product_id="P0", product_name="Free", category="Promo", unit_price=0.0, unit_cost=0.0)
    )
    kpi_zero = calculate_kpis(df_zero, _meta("zero.csv"))
    rep_zero = detect_performance_issues(kpi_zero)

    df_pend = df_zero.copy()
    df_pend["order_status"] = "Pending"
    kpi_pend = calculate_kpis(df_pend, _meta("pend.csv"))
    rep_pend = detect_performance_issues(kpi_pend)

    ok = (
        rep_one["metadata"]["thresholds_used"]["min_orders_for_product_check"] == PERFORMANCE_DETECTION_SETTINGS["min_orders_for_product_check"]
        and "monthly_trends" in rep_one["metadata"]["skipped_checks"]
        and rep_zero["status"] == "success"
        and _check_issue_schema(rep_zero)
        and rep_pend["overall_performance_summary"]["health_status"] == "Insufficient Data"
        and rep_pend["total_issues_detected"] == 0
    )
    return ("10. Config settings, 1-month history skip & zero-division safety", ok)


def test_11_charts_and_real_datasets_integration() -> tuple[str, bool]:
    report_path = DEFAULT_REPORTS_DIR / "noor_threads_sales_validation_report.json"
    if not report_path.exists():
        return ("11. Charts & real dataset integration (skipped: no report)", True)

    df, meta = load_validated_inputs(report_path)
    kpi = calculate_kpis(df, meta)
    rep = detect_performance_issues(
        kpi,
        validated_df=df,
        generate_charts=True,
        charts_dir=DEFAULT_VISUALIZATIONS_DIR,
    )

    expected_charts = {
        "monthly_revenue_profit_trend",
        "product_revenue_profit_comparison",
        "category_performance",
        "profit_margin_comparison",
        "detected_problem_indicators",
    }
    charts_ok = expected_charts.issubset(rep["charts"].keys()) and all(
        Path(p).exists() and Path(p).stat().st_size > 0 for p in rep["charts"].values()
    )
    ok = (
        rep["status"] == "success"
        and _check_issue_schema(rep)
        and rep["metadata"]["months_analyzed"] == 24
        and charts_ok
    )
    return ("11. Matplotlib charts & real dataset integration", ok)


def main() -> int:
    tests = [
        test_1_revenue_declining_store,
        test_2_declining_store_sudden_and_slow_margin_and_incomplete_month,
        test_3_sudden_margin_drop_overall_and_by_month,
        test_4_growing_store_healthy_and_good_news,
        test_5_healthy_store_zero_invented_problems,
        test_6_two_months_only_store,
        test_7_missing_cost_column_and_missing_channel_column,
        test_8_small_samples_and_very_small_sales_severity,
        test_9_store_relative_channel_product_and_no_conflicting_good_news,
        test_10_settings_editable_and_single_month_and_zero_safe,
        test_11_charts_and_real_datasets_integration,
    ]

    print("=" * 92)
    print("BusinessPulse Analytics - Agent 2 Module 2: Performance Detection Test Suite")
    print("=" * 92)
    passed = 0
    for fn in tests:
        name, ok = fn()
        if ok:
            passed += 1
        print(f"{name:<78} : {'PASS' if ok else 'FAIL'}")

    print("-" * 92)
    total = len(tests)
    print(f"Summary: {passed}/{total} performance detection tests passed -> {'PASS' if passed == total else 'FAIL'}")
    print("=" * 92)
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
