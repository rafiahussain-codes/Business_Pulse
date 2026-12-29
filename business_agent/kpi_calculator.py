"""Module 1: KPI Calculation Module for BusinessPulse Analytics (Agent 2).

Computes deterministic overall, product-level, category-level, channel-level,
status-breakdown, and monthly business KPIs from validated DataFrames and
Agent 1 metadata using Python, Pandas, and NumPy. Never uses an LLM and never
guesses missing metadata or values.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from business_agent.safe_math import safe_divide
from config import (
    CANONICAL_ORDER_STATUSES,
    STANDARD_COLUMNS,
    normalize_order_status,
)

logger = logging.getLogger(__name__)

INCLUDED_FINANCIAL_STATUSES: tuple[str, ...] = ("Delivered",)
EXCLUDED_STATUSES: tuple[str, ...] = ("Pending", "Cancelled", "Unknown")
SEPARATELY_TRACKED_STATUSES: tuple[str, ...] = ("shipped", "returned", "refunded")
VALID_DISCOUNT_UNITS: tuple[str, ...] = ("percentage", "fixed_amount")
CHANNEL_COLUMN_CANDIDATES: tuple[str, ...] = ("sales_channel", "channel", "platform")
# Read as written: a code like 006 keeps its zeros.
TEXT_COLUMNS: tuple[str, ...] = (
    "order_id", "product_id", "product_name", "category", "order_status", *CHANNEL_COLUMN_CANDIDATES,
)


# Allowed difference between the revenue column and quantity x price - discount.
REVENUE_TOLERANCE = 0.01




def _round_optional(value: float | None, digits: int = 2) -> float | None:
    """Round a finite float to native Python float, preserving None."""
    if value is None or not np.isfinite(value):
        return None
    return round(float(value), digits)


def _extract_discount_metadata(metadata: dict[str, Any]) -> tuple[str | None, str | None]:
    """Extract (discount_unit, source_column) from Agent 1 metadata without guessing."""
    discount_meta = metadata.get("discount_metadata")
    if isinstance(discount_meta, dict):
        unit = discount_meta.get("unit")
        source_col = discount_meta.get("source_column")
        if unit is not None:
            return str(unit).strip().lower(), (str(source_col) if source_col is not None else None)

    direct_unit = metadata.get("discount_unit")
    if direct_unit is not None:
        return str(direct_unit).strip().lower(), None

    return None, None


def filter_included_rows(
    enriched_df: pd.DataFrame,
    included_statuses: tuple[str, ...] | list[str] = INCLUDED_FINANCIAL_STATUSES,
) -> pd.DataFrame:
    """Filter enriched DataFrame rows matching canonicalized included statuses."""
    canonical_targets = {normalize_order_status(s)[0] for s in included_statuses}
    mask = enriched_df["order_status_norm"].isin(canonical_targets)
    return enriched_df.loc[mask].copy()


def load_validated_inputs(
    validation_report: dict[str, Any] | str | Path,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Load the cleaned CSV DataFrame and metadata from an Agent 1 validation report."""
    if isinstance(validation_report, (str, Path)):
        report_path = Path(validation_report)
        if not report_path.exists():
            raise FileNotFoundError(f"Validation report not found: {report_path}")
        metadata = json.loads(report_path.read_text(encoding="utf-8"))
    elif isinstance(validation_report, dict):
        metadata = validation_report
    else:
        raise TypeError("validation_report must be a dict, str, or Path.")

    readiness = metadata.get("analysis_readiness")
    allowed = metadata.get("allowed_analyses", [])
    if readiness != "ready" and not (readiness == "partial" and "revenue_analysis" in allowed):
        raise ValueError(
            f"Dataset is not analysis-ready (analysis_readiness={readiness!r})."
        )

    cleaned_csv = metadata.get("artifacts", {}).get("cleaned_csv")
    if not cleaned_csv:
        raise ValueError("Agent 1 metadata does not include artifacts.cleaned_csv.")

    cleaned_path = Path(cleaned_csv)
    if not cleaned_path.exists():
        raise FileNotFoundError(f"Cleaned CSV file not found: {cleaned_path}")

    # Only an empty cell is missing. Words such as NA or None can be real names.
    df = pd.read_csv(
        cleaned_path, dtype=dict.fromkeys(TEXT_COLUMNS, str), keep_default_na=False, na_values=[""]
    )
    return df, metadata


def validate_kpi_inputs(
    df: pd.DataFrame,
    metadata: dict[str, Any] | None,
    *,
    require_unit_cost: bool = False,
) -> tuple[list[str], str | None, str | None, bool]:
    """Validate DataFrame columns/values and required Agent 1 metadata.

    Allows missing unit_cost when require_unit_cost=False so revenue KPIs can
    still be computed while gross profit and margin are marked unavailable.

    Returns:
        (errors, discount_unit, discount_source_column, cost_available)
    """
    errors: list[str] = []

    if not isinstance(df, pd.DataFrame):
        errors.append("Input dataset must be a pandas DataFrame.")
        return errors, None, None, False

    if not isinstance(metadata, dict):
        errors.append("Agent 1 metadata dictionary is required and cannot be None.")
        return errors, None, None, False

    readiness = metadata.get("analysis_readiness")
    allowed = metadata.get("allowed_analyses", [])
    if readiness is not None and readiness != "ready":
        if not (readiness == "partial" and "revenue_analysis" in allowed and not require_unit_cost):
            errors.append(
                f"Dataset is not ready for KPI calculation (analysis_readiness={readiness!r})."
            )

    if metadata.get("final_quality_check_passed") is False and readiness == "blocked":
        errors.append("Dataset did not pass Agent 1 final quality check.")

    discount_unit, discount_source = _extract_discount_metadata(metadata)
    if discount_unit not in VALID_DISCOUNT_UNITS:
        errors.append(
            "Missing or invalid discount unit in Agent 1 metadata "
            f"(got {discount_unit!r}). Expected 'percentage' or 'fixed_amount'. "
            "Discount type is never guessed."
        )

    required_base = [c for c in STANDARD_COLUMNS if c not in ("unit_cost", "order_status")]
    missing_base = [col for col in required_base if col not in df.columns]
    if missing_base:
        errors.append(f"Missing required column(s) in DataFrame: {missing_base}.")
        return errors, discount_unit, discount_source, False

    if df.empty:
        errors.append("Validated DataFrame contains 0 rows.")
        return errors, discount_unit, discount_source, False

    has_unit_cost_col = "unit_cost" in df.columns
    cost_available = False
    if has_unit_cost_col:
        cost_nulls = int(df["unit_cost"].isna().sum())
        if cost_nulls == 0:
            cost_coerced = pd.to_numeric(df["unit_cost"], errors="coerce")
            if not cost_coerced.isna().any() and np.isfinite(cost_coerced.to_numpy(dtype=float)).all():
                if (cost_coerced < 0).any():
                    errors.append(
                        f"Column 'unit_cost' contains {int((cost_coerced < 0).sum())} negative value(s)."
                    )
                else:
                    cost_available = True
            else:
                errors.append("Column 'unit_cost' contains non-numeric or non-finite value(s).")
        elif cost_nulls == len(df) and not require_unit_cost:
            cost_available = False
        else:
            errors.append(
                f"Column 'unit_cost' contains {cost_nulls} missing/NaN value(s). "
                "Values cannot be silently invented."
            )
    elif require_unit_cost:
        errors.append("Missing required column 'unit_cost'.")

    # Check for nulls/empty strings in required base columns without inventing values.
    for col in required_base:
        null_count = int(df[col].isna().sum())
        if null_count > 0:
            errors.append(
                f"Column '{col}' contains {null_count} missing/NaN value(s). "
                "Values cannot be silently invented."
            )
        elif df[col].dtype == object:
            blank_count = int((df[col].astype(str).str.strip() == "").sum())
            if blank_count > 0:
                errors.append(
                    f"Column '{col}' contains {blank_count} blank string value(s)."
                )

    # Validate numeric fields strictly (never coerce NaN to 0).
    numeric_cols = ("quantity", "unit_price", "discount")
    parsed_numeric: dict[str, pd.Series] = {}
    for col in numeric_cols:
        coerced = pd.to_numeric(df[col], errors="coerce")
        invalid_mask = coerced.isna() | ~np.isfinite(coerced.to_numpy(dtype=float))
        if invalid_mask.any():
            errors.append(
                f"Column '{col}' contains {int(invalid_mask.sum())} non-numeric or non-finite value(s)."
            )
        else:
            parsed_numeric[col] = coerced

    if "quantity" in parsed_numeric and (parsed_numeric["quantity"] <= 0).any():
        bad_qty = int((parsed_numeric["quantity"] <= 0).sum())
        errors.append(f"Column 'quantity' contains {bad_qty} non-positive value(s).")

    if "unit_price" in parsed_numeric and (parsed_numeric["unit_price"] < 0).any():
        bad_cnt = int((parsed_numeric["unit_price"] < 0).sum())
        errors.append(f"Column 'unit_price' contains {bad_cnt} negative value(s).")

    if "discount" in parsed_numeric and discount_unit in VALID_DISCOUNT_UNITS:
        disc_series = parsed_numeric["discount"]
        if (disc_series < 0).any():
            errors.append(
                f"Column 'discount' contains {int((disc_series < 0).sum())} negative value(s)."
            )
        if discount_unit == "percentage" and (disc_series > 100).any():
            errors.append(
                f"Column 'discount' contains {int((disc_series > 100).sum())} percentage value(s) > 100."
            )

    parsed_dates = pd.to_datetime(df["order_date"], format="%Y-%m-%d", errors="coerce")
    if parsed_dates.isna().any():
        errors.append(
            f"Column 'order_date' contains {int(parsed_dates.isna().sum())} invalid date(s); "
            "expected YYYY-MM-DD."
        )

    return errors, discount_unit, discount_source, cost_available


def _has_valid_revenue_column(df: pd.DataFrame) -> bool:
    if "revenue" not in df.columns or df.empty:
        return False
    if df["revenue"].isna().any():
        return False
    coerced = pd.to_numeric(df["revenue"], errors="coerce")
    return bool(not coerced.isna().any() and np.isfinite(coerced.to_numpy(dtype=float)).all())


def _revenue_column_agrees(df: pd.DataFrame, calculated: np.ndarray) -> bool:
    """Use the file's revenue column only when it matches quantity x price - discount.

    Small rounding differences are fine. A column that disagrees may include tax or
    shipping, or be wrong, and would not be comparable with the cost column.
    """
    if not _has_valid_revenue_column(df):
        return False
    stated = pd.to_numeric(df["revenue"]).to_numpy(dtype=np.float64)
    tolerance = np.maximum(1.0, np.abs(calculated) * REVENUE_TOLERANCE)
    return bool((np.abs(stated - calculated) <= tolerance).mean() >= 0.95)


def calculate_line_metrics(
    df: pd.DataFrame,
    discount_unit: str,
    *,
    use_revenue_column: bool = True,
    cost_available: bool = True,
) -> pd.DataFrame:
    """Compute per-line financial metrics on a copy of the validated DataFrame.

    Formulas:
      - gross_sales = quantity * unit_price
      - discount_amount = gross_sales * (discount / 100) if percentage
                        = discount (once per order line) if fixed_amount
      - net_revenue = revenue column if present & valid (when use_revenue_column=True),
                      else gross_sales - discount_amount
      - line_cost = quantity * unit_cost (NaN when cost_available=False)
      - gross_profit = net_revenue - line_cost (NaN when cost_available=False)
    """
    if discount_unit not in VALID_DISCOUNT_UNITS:
        raise ValueError(
            f"Unsupported discount_unit {discount_unit!r}. Expected one of {VALID_DISCOUNT_UNITS}."
        )

    work = df.copy()
    if "order_status" not in work.columns:
        work["order_status"] = "Delivered"
        work["order_status_raw"] = "delivered"
    else:
        work["order_status_raw"] = work["order_status"].astype(str).str.strip().str.lower()

    work["order_status_norm"] = work["order_status"].map(
        lambda v: normalize_order_status(v)[0]
    )
    work["order_date_dt"] = pd.to_datetime(work["order_date"], format="%Y-%m-%d")
    work["order_month"] = work["order_date_dt"].dt.strftime("%Y-%m")

    # A product renamed over time is still one product: report it under its latest name.
    if {"product_id", "product_name"} <= set(work.columns) and not work.empty:
        latest = work.sort_values("order_date_dt", kind="stable").groupby("product_id")["product_name"].last()
        work["product_name"] = work["product_id"].map(latest)

    qty = pd.to_numeric(work["quantity"]).to_numpy(dtype=np.float64)
    unit_price = pd.to_numeric(work["unit_price"]).to_numpy(dtype=np.float64)
    discount_raw = pd.to_numeric(work["discount"]).to_numpy(dtype=np.float64)

    gross_sales = qty * unit_price
    if discount_unit == "percentage":
        discount_amount = gross_sales * (discount_raw / 100.0)
    else:
        discount_amount = discount_raw.copy()

    if use_revenue_column and _revenue_column_agrees(work, gross_sales - discount_amount):
        net_revenue = pd.to_numeric(work["revenue"]).to_numpy(dtype=np.float64)
        work.attrs["net_revenue_source"] = "revenue_column"
    else:
        net_revenue = gross_sales - discount_amount
        work.attrs["net_revenue_source"] = "calculated"

    if cost_available and "unit_cost" in work.columns and not work["unit_cost"].isna().any():
        unit_cost = pd.to_numeric(work["unit_cost"]).to_numpy(dtype=np.float64)
        line_cost = qty * unit_cost
        gross_profit = net_revenue - line_cost
    else:
        line_cost = np.full(len(work), np.nan, dtype=np.float64)
        gross_profit = np.full(len(work), np.nan, dtype=np.float64)

    work["gross_sales"] = gross_sales
    work["discount_amount"] = discount_amount
    work["net_revenue"] = net_revenue
    work["line_cost"] = line_cost
    work["gross_profit"] = gross_profit
    return work


def calculate_overall_kpis(
    included_df: pd.DataFrame,
    *,
    cost_available: bool = True,
) -> dict[str, Any]:
    """Calculate the 10 overall business KPIs from Delivered order lines."""
    if included_df.empty:
        return {
            "gross_sales": 0.0,
            "total_discounts": 0.0,
            "net_revenue": 0.0,
            "total_cost": None if not cost_available else 0.0,
            "gross_profit": None if not cost_available else 0.0,
            "profit_margin_pct": None,
            "total_orders": 0,
            "total_units_sold": 0,
            "average_order_value": None,
            "average_selling_price_per_unit": None,
        }

    gross_sales = float(np.sum(included_df["gross_sales"].to_numpy(dtype=np.float64)))
    total_discounts = float(np.sum(included_df["discount_amount"].to_numpy(dtype=np.float64)))
    net_revenue = float(np.sum(included_df["net_revenue"].to_numpy(dtype=np.float64)))

    if cost_available:
        total_cost: float | None = round(float(np.sum(included_df["line_cost"].to_numpy(dtype=np.float64))), 2)
        gross_profit: float | None = round(net_revenue - total_cost, 2)
        profit_margin_pct = _round_optional(safe_divide(gross_profit * 100.0, net_revenue), 2)
    else:
        total_cost = None
        gross_profit = None
        profit_margin_pct = None

    total_orders = int(included_df["order_id"].nunique())
    total_units_sold = int(np.sum(pd.to_numeric(included_df["quantity"]).to_numpy(dtype=np.int64)))

    aov = safe_divide(net_revenue, float(total_orders))
    asp = safe_divide(net_revenue, float(total_units_sold))

    return {
        "gross_sales": round(gross_sales, 2),
        "total_discounts": round(total_discounts, 2),
        "net_revenue": round(net_revenue, 2),
        "total_cost": total_cost,
        "gross_profit": gross_profit,
        "profit_margin_pct": profit_margin_pct,
        "total_orders": total_orders,
        "total_units_sold": total_units_sold,
        "average_order_value": _round_optional(aov, 2),
        "average_selling_price_per_unit": _round_optional(asp, 2),
    }


def calculate_product_kpis(
    included_df: pd.DataFrame,
    *,
    top_n: int = 5,
    cost_available: bool = True,
) -> dict[str, list[dict[str, Any]]]:
    """Calculate product-level KPIs and identify best/lowest-performing products."""
    if included_df.empty:
        return {
            "by_product": [],
            "best_performing_products": [],
            "lowest_performing_products": [],
        }

    grouped = (
        included_df.sort_values("order_date_dt", kind="stable")
        .groupby("product_id", as_index=False)
        .agg(
            product_name=("product_name", "last"),
            category=("category", "last"),
            gross_sales=("gross_sales", "sum"),
            total_discounts=("discount_amount", "sum"),
            net_revenue=("net_revenue", "sum"),
            total_cost=("line_cost", "sum"),
            gross_profit=("gross_profit", "sum"),
            units_sold=("quantity", "sum"),
            total_orders=("order_id", "nunique"),
        )
    )

    records: list[dict[str, Any]] = []
    for row in grouped.itertuples(index=False):
        net_rev = float(row.net_revenue)
        units = int(row.units_sold)
        asp = safe_divide(net_rev, float(units))
        if cost_available:
            cost_val: float | None = round(float(row.total_cost), 2)
            profit_val: float | None = round(float(row.gross_profit), 2)
            margin_val = _round_optional(safe_divide(float(row.gross_profit) * 100.0, net_rev), 2)
        else:
            cost_val = None
            profit_val = None
            margin_val = None

        records.append(
            {
                "product_id": str(row.product_id),
                "product_name": str(row.product_name),
                "category": str(row.category),
                "gross_sales": round(float(row.gross_sales), 2),
                "total_discounts": round(float(row.total_discounts), 2),
                "net_revenue": round(net_rev, 2),
                "total_cost": cost_val,
                "gross_profit": profit_val,
                "profit_margin_pct": margin_val,
                "units_sold": units,
                "total_orders": int(row.total_orders),
                "average_selling_price_per_unit": _round_optional(asp, 2),
            }
        )

    ranked_desc = sorted(
        records,
        key=lambda r: (
            -r["net_revenue"],
            -(r["gross_profit"] if r["gross_profit"] is not None else 0.0),
            r["product_id"],
        ),
    )
    ranked_asc = sorted(
        records,
        key=lambda r: (
            r["net_revenue"],
            r["gross_profit"] if r["gross_profit"] is not None else 0.0,
            r["product_id"],
        ),
    )

    limit = max(1, min(top_n, len(records)))
    return {
        "by_product": ranked_desc,
        "best_performing_products": ranked_desc[:limit],
        "lowest_performing_products": ranked_asc[:limit],
    }


def calculate_category_kpis(
    included_df: pd.DataFrame,
    *,
    cost_available: bool = True,
) -> list[dict[str, Any]]:
    """Calculate category-level revenue, profit, cost, units, and order counts."""
    if included_df.empty:
        return []

    grouped = (
        included_df.groupby("category", as_index=False)
        .agg(
            gross_sales=("gross_sales", "sum"),
            total_discounts=("discount_amount", "sum"),
            net_revenue=("net_revenue", "sum"),
            total_cost=("line_cost", "sum"),
            gross_profit=("gross_profit", "sum"),
            units_sold=("quantity", "sum"),
            total_orders=("order_id", "nunique"),
        )
    )

    records: list[dict[str, Any]] = []
    for row in grouped.itertuples(index=False):
        net_rev = float(row.net_revenue)
        if cost_available:
            cost_val: float | None = round(float(row.total_cost), 2)
            profit_val: float | None = round(float(row.gross_profit), 2)
            margin_val = _round_optional(safe_divide(float(row.gross_profit) * 100.0, net_rev), 2)
        else:
            cost_val = None
            profit_val = None
            margin_val = None

        records.append(
            {
                "category": str(row.category),
                "gross_sales": round(float(row.gross_sales), 2),
                "total_discounts": round(float(row.total_discounts), 2),
                "net_revenue": round(net_rev, 2),
                "total_cost": cost_val,
                "gross_profit": profit_val,
                "profit_margin_pct": margin_val,
                "units_sold": int(row.units_sold),
                "total_orders": int(row.total_orders),
            }
        )

    return sorted(
        records,
        key=lambda r: (
            -r["net_revenue"],
            -(r["gross_profit"] if r["gross_profit"] is not None else 0.0),
            r["category"],
        ),
    )


def calculate_monthly_kpis(
    included_df: pd.DataFrame,
    *,
    cost_available: bool = True,
) -> list[dict[str, Any]]:
    """Calculate chronological monthly revenue, profit, margin, orders, units, and discounts."""
    if included_df.empty:
        return []

    grouped = (
        included_df.groupby("order_month", as_index=False)
        .agg(
            gross_sales=("gross_sales", "sum"),
            discount_amount=("discount_amount", "sum"),
            net_revenue=("net_revenue", "sum"),
            total_cost=("line_cost", "sum"),
            gross_profit=("gross_profit", "sum"),
            orders=("order_id", "nunique"),
            units_sold=("quantity", "sum"),
        )
        .sort_values("order_month", ascending=True)
    )

    records: list[dict[str, Any]] = []
    for row in grouped.itertuples(index=False):
        net_rev = float(row.net_revenue)
        orders = int(row.orders)
        aov = safe_divide(net_rev, float(orders))
        if cost_available:
            cost_val: float | None = round(float(row.total_cost), 2)
            profit_val: float | None = round(float(row.gross_profit), 2)
            margin_val = _round_optional(safe_divide(float(row.gross_profit) * 100.0, net_rev), 2)
        else:
            cost_val = None
            profit_val = None
            margin_val = None

        records.append(
            {
                "month": str(row.order_month),
                "gross_sales": round(float(row.gross_sales), 2),
                "discount_amount": round(float(row.discount_amount), 2),
                "net_revenue": round(net_rev, 2),
                "total_cost": cost_val,
                "gross_profit": profit_val,
                "profit_margin_pct": margin_val,
                "orders": orders,
                "units_sold": int(row.units_sold),
                "average_order_value": _round_optional(aov, 2),
            }
        )

    return records


def calculate_status_breakdown(enriched_df: pd.DataFrame) -> list[dict[str, Any]]:
    """Build a complete status table showing every canonical status found."""
    if enriched_df.empty:
        return []

    total_rows = len(enriched_df)
    order_priority = {s: idx for idx, s in enumerate(CANONICAL_ORDER_STATUSES)}

    records: list[dict[str, Any]] = []
    for status, grp in enriched_df.groupby("order_status_norm"):
        records.append(
            {
                "status": str(status),
                "orders": int(grp["order_id"].nunique()),
                "rows": int(len(grp)),
                "units": int(np.sum(pd.to_numeric(grp["quantity"]).to_numpy(dtype=np.int64))),
                "value": round(float(np.sum(grp["net_revenue"].to_numpy(dtype=np.float64))), 2),
                "share_of_rows_pct": round((len(grp) / total_rows) * 100.0, 2),
            }
        )

    return sorted(records, key=lambda r: order_priority.get(r["status"], 99))


def calculate_channel_kpis(
    enriched_df: pd.DataFrame,
    *,
    included_statuses: tuple[str, ...] = INCLUDED_FINANCIAL_STATUSES,
    cost_available: bool = True,
) -> list[dict[str, Any]]:
    """Calculate channel-level Delivered net revenue, profit margin, and return rate."""
    channel_col = next((c for c in CHANNEL_COLUMN_CANDIDATES if c in enriched_df.columns), None)
    if channel_col is None or enriched_df.empty:
        return []

    canonical_included = {normalize_order_status(s)[0] for s in included_statuses}
    records: list[dict[str, Any]] = []

    for channel_val, grp in enriched_df.groupby(channel_col):
        ch_name = str(channel_val).strip() or "Unspecified"
        deliv = grp[grp["order_status_norm"].isin(canonical_included)]
        returned = grp[grp["order_status_norm"] == "Returned"]

        total_orders = int(grp["order_id"].nunique())
        deliv_orders = int(deliv["order_id"].nunique())
        returned_orders = int(returned["order_id"].nunique())
        return_rate = _round_optional(safe_divide(float(returned_orders) * 100.0, float(total_orders)), 2)

        net_rev = round(float(np.sum(deliv["net_revenue"].to_numpy(dtype=np.float64))), 2) if not deliv.empty else 0.0
        units_sold = int(np.sum(pd.to_numeric(deliv["quantity"]).to_numpy(dtype=np.int64))) if not deliv.empty else 0

        if cost_available and not deliv.empty:
            cost_val: float | None = round(float(np.sum(deliv["line_cost"].to_numpy(dtype=np.float64))), 2)
            profit_val: float | None = round(net_rev - cost_val, 2)
            margin_val = _round_optional(safe_divide(profit_val * 100.0, net_rev), 2)
        elif cost_available:
            cost_val = 0.0
            profit_val = 0.0
            margin_val = None
        else:
            cost_val = None
            profit_val = None
            margin_val = None

        records.append(
            {
                "channel": ch_name,
                "delivered_orders": deliv_orders,
                "total_orders": total_orders,
                "returned_orders": returned_orders,
                "units_sold": units_sold,
                "net_revenue": net_rev,
                "total_cost": cost_val,
                "gross_profit": profit_val,
                "profit_margin_pct": margin_val,
                "return_rate_pct": return_rate,
            }
        )

    return sorted(records, key=lambda r: (-r["net_revenue"], r["channel"]))


def _summarize_separate_statuses(
    enriched_df: pd.DataFrame,
    *,
    cost_available: bool = True,
) -> dict[str, dict[str, Any]]:
    """Summarize shipped (pending), returned, and refunded orders separately without double-counting."""
    summary: dict[str, dict[str, Any]] = {}
    for status in SEPARATELY_TRACKED_STATUSES:
        if status == "shipped":
            subset = enriched_df[enriched_df["order_status_raw"] == "shipped"]
        else:
            subset = enriched_df[enriched_df["order_status_norm"] == status.title()]
        if subset.empty:
            summary[status] = {
                "row_count": 0,
                "unique_orders": 0,
                "units": 0,
                "gross_sales": 0.0,
                "discount_amount": 0.0,
                "net_revenue": 0.0,
                "total_cost": None if not cost_available else 0.0,
            }
        else:
            summary[status] = {
                "row_count": int(len(subset)),
                "unique_orders": int(subset["order_id"].nunique()),
                "units": int(np.sum(pd.to_numeric(subset["quantity"]).to_numpy(dtype=np.int64))),
                "gross_sales": round(float(np.sum(subset["gross_sales"].to_numpy(dtype=np.float64))), 2),
                "discount_amount": round(float(np.sum(subset["discount_amount"].to_numpy(dtype=np.float64))), 2),
                "net_revenue": round(float(np.sum(subset["net_revenue"].to_numpy(dtype=np.float64))), 2),
                "total_cost": (
                    round(float(np.sum(subset["line_cost"].to_numpy(dtype=np.float64))), 2)
                    if cost_available
                    else None
                ),
            }
    return summary


def calculate_kpis(
    df: pd.DataFrame,
    metadata: dict[str, Any],
    *,
    included_statuses: tuple[str, ...] = INCLUDED_FINANCIAL_STATUSES,
    top_n: int = 5,
) -> dict[str, Any]:
    """Calculate all BusinessPulse Analytics KPIs from a validated DataFrame and Agent 1 metadata."""
    errors, discount_unit, discount_source, cost_available = validate_kpi_inputs(df, metadata)
    file_name = metadata.get("file_name") if isinstance(metadata, dict) else None

    if errors or discount_unit is None:
        logger.error("KPI calculation blocked for '%s': %s", file_name, errors)
        return {
            "status": "error",
            "errors": errors,
            "warnings": [],
            "metadata": {
                "file_name": file_name,
                "discount_unit": discount_unit,
                "discount_source_column": discount_source,
                "cost_available": False,
                "net_revenue_source": None,
                "reporting_period": {
                    "start_date": None,
                    "end_date": None,
                    "months_covered": None,
                },
                "row_summary": {
                    "total_rows": len(df) if isinstance(df, pd.DataFrame) else 0,
                    "included_rows": 0,
                    "excluded_rows": 0,
                    "separately_tracked_rows": 0,
                },
            },
            "overall_kpis": {},
            "product_kpis": {
                "by_product": [],
                "best_performing_products": [],
                "lowest_performing_products": [],
            },
            "category_kpis": [],
            "channel_kpis": [],
            "monthly_kpis": [],
            "status_breakdown": [],
            "separate_status_summary": {},
        }

    enriched = calculate_line_metrics(
        df,
        discount_unit=discount_unit,
        use_revenue_column=True,
        cost_available=cost_available,
    )
    net_revenue_source = enriched.attrs.get("net_revenue_source", "calculated")

    canonical_included = {normalize_order_status(s)[0] for s in included_statuses}
    included_mask = enriched["order_status_norm"].isin(canonical_included)
    shipped_mask = enriched["order_status_raw"] == "shipped"
    separate_mask = shipped_mask | enriched["order_status_norm"].isin({"Returned", "Refunded"})
    excluded_mask = ~included_mask & ~separate_mask
    unknown_mask = enriched["order_status_norm"] == "Unknown"

    warnings: list[str] = list(metadata.get("warnings", []))
    if not cost_available:
        warnings.append(
            "Product cost (unit_cost) is missing; gross profit and profit margin are Not available."
        )
    if unknown_mask.any():
        unknown_raw = sorted(enriched.loc[unknown_mask, "order_status_raw"].unique().tolist())
        msg = (
            f"Found {int(unknown_mask.sum())} row(s) with Unknown order_status "
            f"({unknown_raw}); excluded from Delivered sales KPIs."
        )
        if msg not in warnings:
            warnings.append(msg)

    if net_revenue_source == "calculated" and _has_valid_revenue_column(df):
        stated = float(pd.to_numeric(df["revenue"]).to_numpy(dtype=float)[included_mask.to_numpy()].sum())
        computed = float(enriched.loc[included_mask, "net_revenue"].sum())
        warnings.append(
            f"The file's revenue column ({stated:,.0f} for delivered orders) does not match "
            f"quantity x price - discount ({computed:,.0f}). The calculated figure is used; the column "
            "may include tax or shipping, or contain errors."
        )

    included_df = enriched.loc[included_mask].copy()
    if included_df.empty:
        warnings.append(
            "No rows matched Delivered status. Financial KPIs are reported as 0 or None."
        )

    all_start = enriched["order_date_dt"].min().strftime("%Y-%m-%d")
    all_end = enriched["order_date_dt"].max().strftime("%Y-%m-%d")
    months_covered = int(enriched["order_month"].nunique())

    excluded_counts_by_status = {
        "pending": int((enriched["order_status_norm"] == "Pending").sum()),
        "processing": int((enriched["order_status_raw"] == "processing").sum()),
        "cancelled": int((enriched["order_status_norm"] == "Cancelled").sum()),
        "unknown": int(unknown_mask.sum()),
    }
    separate_summary = _summarize_separate_statuses(enriched, cost_available=cost_available)

    overall_kpis = calculate_overall_kpis(included_df, cost_available=cost_available)
    product_kpis = calculate_product_kpis(included_df, top_n=top_n, cost_available=cost_available)
    category_kpis = calculate_category_kpis(included_df, cost_available=cost_available)
    channel_kpis = calculate_channel_kpis(
        enriched, included_statuses=included_statuses, cost_available=cost_available
    )
    monthly_kpis = calculate_monthly_kpis(included_df, cost_available=cost_available)
    status_breakdown = calculate_status_breakdown(enriched)

    if not included_df.empty and (included_df["net_revenue"] < 0).any():
        neg_cnt = int((included_df["net_revenue"] < 0).sum())
        warnings.append(
            f"Detected {neg_cnt} included order line(s) where discount exceeds gross sales (net_revenue < 0)."
        )

    logger.info(
        "KPI calculation succeeded for '%s': %d/%d rows included (%s discount, revenue=%s, cost_available=%s).",
        file_name,
        len(included_df),
        len(enriched),
        discount_unit,
        net_revenue_source,
        cost_available,
    )

    return {
        "status": "success",
        "errors": [],
        "warnings": warnings,
        "metadata": {
            "file_name": file_name,
            "discount_unit": discount_unit,
            "discount_source_column": discount_source,
            "cost_available": cost_available,
            "net_revenue_source": net_revenue_source,
            "reporting_period": {
                "start_date": all_start,
                "end_date": all_end,
                "months_covered": months_covered,
            },
            "row_summary": {
                "total_rows": int(len(enriched)),
                "included_rows": int(included_mask.sum()),
                "excluded_rows": int(excluded_mask.sum()),
                "separately_tracked_rows": int(separate_mask.sum()),
                "included_statuses": sorted(canonical_included),
                "excluded_statuses": list(EXCLUDED_STATUSES),
                "separately_tracked_statuses": list(SEPARATELY_TRACKED_STATUSES),
                "excluded_counts_by_status": excluded_counts_by_status,
            },
        },
        "overall_kpis": overall_kpis,
        "product_kpis": product_kpis,
        "category_kpis": category_kpis,
        "channel_kpis": channel_kpis,
        "monthly_kpis": monthly_kpis,
        "status_breakdown": status_breakdown,
        "separate_status_summary": separate_summary,
    }
