"""Central configuration constants for BusinessPulse Analytics."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

BASE_DIR: Path = Path(__file__).resolve().parent
DEFAULT_REPORTS_DIR: Path = Path(os.environ.get("BUSINESSPULSE_REPORTS_DIR") or BASE_DIR / "reports")
DEFAULT_VISUALIZATIONS_DIR: Path = DEFAULT_REPORTS_DIR / "visualizations"
TEST_DATASETS_DIR: Path = BASE_DIR / "test_datasets"

STANDARD_COLUMNS: tuple[str, ...] = (
    "order_id",
    "order_date",
    "product_id",
    "product_name",
    "category",
    "quantity",
    "unit_price",
    "unit_cost",
    "discount",
    "order_status",
)

CANONICAL_ORDER_STATUSES: tuple[str, ...] = (
    "Delivered",
    "Pending",
    "Returned",
    "Cancelled",
    "Refunded",
    "Unknown",
)

# Maps raw order status strings (lowercased) to canonical normalized status names.
# Note: 'completed' -> 'Delivered'; 'shipped' -> 'Pending' (never Delivered).
ORDER_STATUS_SYNONYMS: dict[str, str] = {
    "delivered": "Delivered",
    "completed": "Delivered",
    "complete": "Delivered",
    "fulfilled": "Delivered",
    "successful": "Delivered",
    "received": "Delivered",
    "rto": "Returned",
    "return to origin": "Returned",
    "unfulfilled": "Pending",
    "on hold": "Pending",
    "confirmed": "Pending",
    "returned": "Returned",
    "return": "Returned",
    "cancelled": "Cancelled",
    "canceled": "Cancelled",
    "void": "Cancelled",
    "refunded": "Refunded",
    "refund": "Refunded",
    "shipped": "Pending",
    "dispatched": "Pending",
    "in_transit": "Pending",
    "in transit": "Pending",
    "pending": "Pending",
    "processing": "Pending",
}

ALLOWED_ORDER_STATUSES: tuple[str, ...] = (
    "completed",
    "pending",
    "processing",
    "shipped",
    "delivered",
    "cancelled",
    "canceled",
    "refunded",
    "returned",
    "unknown",
)

MAX_ORIGINAL_ROWS: int = 5000
MIN_HISTORY_MONTHS: float = 6.0
MAX_HISTORY_MONTHS: float = 36.0
DEFAULT_CURRENCY: str = "PKR"

# Editable default thresholds for Agent 2 Performance Detection (Module 02).
# Keeps limits store-agnostic and relative to the store's own averages.
PERFORMANCE_DETECTION_SETTINGS: dict[str, Any] = {
    # History & complete-period guards
    "min_months_for_trend": 2,
    "min_months_for_slow_trend": 3,
    "min_months_for_anomaly": 4,
    "incomplete_month_max_day": 24,
    "min_prior_month_max_day": 25,
    # Small-sample minimums (do not judge products/channels with very few orders)
    "min_orders_for_product_check": 5,
    "min_orders_for_channel_check": 5,
    "min_orders_for_monthly_check": 3,
    # Overall & monthly period-over-period decline limits
    "revenue_decline_warning_pct": 10.0,
    "revenue_decline_critical_pct": 20.0,
    "profit_decline_warning_pct": 10.0,
    "profit_decline_critical_pct": 20.0,
    "margin_decline_warning_pts": 3.0,
    "margin_decline_critical_pts": 7.0,
    "margin_slow_decline_pts": 3.0,
    "margin_slow_slope_pts_per_month": 0.75,
    "aov_decline_warning_pct": 10.0,
    "aov_decline_critical_pct": 20.0,
    "volume_decline_warning_pct": 15.0,
    "volume_decline_critical_pct": 30.0,
    # Relative comparison limits vs the store's own average (in percentage points)
    "channel_margin_below_store_warning_pts": 5.0,
    "channel_margin_below_store_critical_pts": 12.0,
    "channel_discount_above_store_warning_pts": 3.0,
    "channel_discount_above_store_critical_pts": 8.0,
    "channel_return_above_store_warning_pts": 4.0,
    "channel_return_above_store_critical_pts": 10.0,
    "product_margin_below_store_warning_pts": 8.0,
    "product_margin_below_store_critical_pts": 15.0,
    "product_discount_above_store_warning_pts": 5.0,
    "product_discount_above_store_critical_pts": 12.0,
    "product_return_above_store_warning_pts": 5.0,
    "product_return_above_store_critical_pts": 12.0,
    # Store-wide safety floors & monthly swing checks
    "low_overall_margin_pct": 10.0,
    "high_overall_discount_rate_pct": 18.0,
    "discount_rate_jump_warning_pts": 3.0,
    "discount_rate_jump_critical_pts": 6.0,
    "anomaly_zscore_threshold": 2.5,
    "low_aov_absolute": None,
    # Money-at-risk severity gates (share of store revenue or store profit)
    "product_critical_min_revenue_share_pct": 5.0,
    "very_small_item_revenue_share_pct": 2.0,
    "critical_risk_share_of_revenue_pct": 2.0,
    "critical_risk_share_of_profit_pct": 5.0,
    "warning_risk_share_of_revenue_pct": 0.35,
    "warning_risk_share_of_profit_pct": 1.0,
    "very_low_sales_revenue_share_pct": 2.0,
    "min_products_for_low_sales_check": 3,
    "top_category_share_pct": 30.0,
    # Noise floor for absolute currency differences
    "min_material_amount": 50.0,
}


def normalize_order_status(raw_value: Any) -> tuple[str, bool, bool]:
    """Normalize an order_status value into canonical form.

    Returns:
        (canonical_status, is_unknown, was_shipped)
    """
    if raw_value is None:
        return "Unknown", True, False
    cleaned = str(raw_value).strip().lower()
    if not cleaned:
        return "Unknown", True, False
    if cleaned in ORDER_STATUS_SYNONYMS:
        canonical = ORDER_STATUS_SYNONYMS[cleaned]
        was_shipped = cleaned in ("shipped", "dispatched", "in_transit", "in transit")
        return canonical, False, was_shipped
    return "Unknown", True, False
