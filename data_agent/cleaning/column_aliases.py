"""Universal Column Alias Mapping System for BusinessPulse Analytics.

Centralizes header normalization, alias configuration for all 10 mandatory
columns, semantic ambiguity handling, conflict detection, discount unit
metadata tracking, and structured mapping report generation.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from config import STANDARD_COLUMNS

# Centralized, easily extensible alias dictionary for all 10 standard columns.
# All aliases must be written in normalized lowercase snake_case.
COLUMN_ALIAS_CONFIG: dict[str, tuple[str, ...]] = {
    "order_id": (
        "order_id",
        "order_no",
        "order_number",
        "order_num",
        "order_code",
        "invoice_id",
        "invoice_no",
        "invoice_number",
        "transaction_id",
        "txn_id",
        "receipt_id",
        "sales_id",
        "sale_id",
    ),
    "order_date": (
        "order_date",
        "sale_date",
        "sales_date",
        "purchase_date",
        "transaction_date",
        "txn_date",
        "invoice_date",
        "order_dt",
        "order_created_at",
        "created_at",
        "order_timestamp",
        "date_of_order",
        "date",
    ),
    "product_id": (
        "product_id",
        "prod_id",
        "item_id",
        "sku",
        "product_sku",
        "item_sku",
        "product_code",
        "item_code",
        "sku_id",
        "sku_code",
    ),
    "product_name": (
        "product_name",
        "prod_name",
        "item_name",
        "product_title",
        "item_title",
        "product_description",
        "item_description",
        "product",
        "item",
        "title",
    ),
    "category": (
        "category",
        "product_category",
        "item_category",
        "category_name",
        "cat",
        "department",
        "product_type",
        "item_type",
    ),
    "quantity": (
        "quantity",
        "qty",
        "order_qty",
        "order_quantity",
        "units",
        "units_sold",
        "unit_sold",
        "item_qty",
        "item_quantity",
        "qty_ordered",
        "quantity_ordered",
        "count",
    ),
    "unit_price": (
        "unit_price",
        "price",
        "selling_price",
        "sale_price",
        "sales_price",
        "item_price",
        "product_price",
        "unit_rate",
        "rate",
        "list_price",
        "retail_price",
        "price_per_unit",
    ),
    "unit_cost": (
        "unit_cost",
        "cost_price",
        "cost_per_unit",
        "item_cost",
        "product_cost",
        "cogs_per_unit",
        "unit_cogs",
        "purchase_cost",
        "wholesale_price",
        "wholesale_cost",
        "buying_price",
    ),
    "discount": (
        "discount",
        "discount_pct",
        "discount_percent",
        "discount_percentage",
        "disc_pct",
        "discount_rate",
        "promo_discount_pct",
        "pct_discount",
        "discount_amount",
        "discount_amt",
        "disc_amount",
        "discount_value",
        "fixed_discount",
        "flat_discount",
    ),
    "order_status": (
        "order_status",
        "status",
        "fulfillment_status",
        "order_state",
        "delivery_status",
        "shipment_status",
    ),
}

# Preserve discount unit semantics so downstream validation & analytics interpret values safely.
DISCOUNT_UNIT_BY_ALIAS: dict[str, str] = {
    "discount": "percentage",
    "discount_pct": "percentage",
    "discount_percent": "percentage",
    "discount_percentage": "percentage",
    "disc_pct": "percentage",
    "discount_rate": "percentage",
    "promo_discount_pct": "percentage",
    "pct_discount": "percentage",
    "discount_amount": "fixed_amount",
    "discount_amt": "fixed_amount",
    "disc_amount": "fixed_amount",
    "discount_value": "fixed_amount",
    "fixed_discount": "fixed_amount",
    "flat_discount": "fixed_amount",
}

# Semantically ambiguous columns that must NOT be auto-mapped without confirmation.
AMBIGUOUS_ALIAS_CONFIG: dict[str, tuple[str, str]] = {
    "payment_status": (
        "order_status",
        "Payment status does not automatically confirm order fulfillment status.",
    ),
    "pay_status": (
        "order_status",
        "Payment status does not automatically confirm order fulfillment status.",
    ),
    "billing_status": (
        "order_status",
        "Billing status does not automatically confirm order fulfillment status.",
    ),
    "cost": (
        "unit_cost",
        "Generic 'cost' may represent line total cost rather than per-unit cost.",
    ),
    "total_cost": (
        "unit_cost",
        "'total_cost' represents line total cost rather than per-unit cost.",
    ),
    "cogs": (
        "unit_cost",
        "'cogs' may represent line total COGS rather than per-unit cost.",
    ),
    "amount": (
        "unit_price",
        "Generic 'amount' may represent line total revenue rather than per-unit price.",
    ),
    "total_amount": (
        "unit_price",
        "'total_amount' represents line total rather than per-unit price.",
    ),
    "total_price": (
        "unit_price",
        "'total_price' represents line total rather than per-unit price.",
    ),
    "ship_date": (
        "order_date",
        "'ship_date' is shipment date, not order creation date.",
    ),
    "shipping_date": (
        "order_date",
        "'shipping_date' is shipment date, not order creation date.",
    ),
    "delivery_date": (
        "order_date",
        "'delivery_date' is delivery date, not order creation date.",
    ),
    "payment_date": (
        "order_date",
        "'payment_date' is payment date, not order creation date.",
    ),
    "sub_category": (
        "category",
        "'sub_category' is a secondary classification rather than primary category.",
    ),
    "subcategory": (
        "category",
        "'subcategory' is a secondary classification rather than primary category.",
    ),
    "description": (
        "product_name",
        "Generic 'description' may describe the order or promotion rather than product_name.",
    ),
    "discount_type": (
        "discount",
        "'discount_type' indicates discount category rather than numeric discount value.",
    ),
}


def build_alias_lookup(
    alias_config: dict[str, tuple[str, ...]] = COLUMN_ALIAS_CONFIG,
) -> dict[str, str]:
    """Build a reverse lookup dictionary from normalized alias -> standard column."""
    lookup: dict[str, str] = {}
    for standard_col, aliases in alias_config.items():
        lookup[standard_col] = standard_col
        for alias in aliases:
            if alias in lookup and lookup[alias] != standard_col:
                raise ValueError(
                    f"Alias configuration conflict: '{alias}' mapped to both "
                    f"'{lookup[alias]}' and '{standard_col}'."
                )
            lookup[alias] = standard_col
    return lookup


ALIAS_TO_STANDARD: dict[str, str] = build_alias_lookup()


def normalize_column_name(header: str) -> str:
    """Normalize a header before mapping: lowercase, trim, snake_case, dedup separators."""
    cleaned = header.strip()
    cleaned = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", cleaned)
    cleaned = re.sub(r"[\s\-\./]+", "_", cleaned)
    cleaned = re.sub(r"_+", "_", cleaned)
    return cleaned.strip("_").lower()


@dataclass
class ColumnMappingResult:
    """Full mapping outcome for a CSV header row."""

    raw_headers: list[str]
    normalized_headers: list[str]
    mapped_headers: list[str]
    mapping_report: list[dict[str, Any]]
    duplicate_columns: list[str]
    column_conflicts: list[dict[str, Any]]
    ambiguous_columns: list[dict[str, Any]]
    discount_metadata: dict[str, Any] = field(default_factory=dict)
    automatic_renames: list[str] = field(default_factory=list)


def map_columns(raw_headers: list[str]) -> ColumnMappingResult:
    """Normalize and map raw CSV headers onto the 10 standard columns.

    Preserves all unknown/extra and ambiguous columns, flags conflicts when two
    or more source columns map to the same standard or normalized column, and
    preserves discount unit metadata.
    """
    normalized_headers = [normalize_column_name(h) for h in raw_headers]

    # First pass: determine initial classification per column index.
    initial_entries: list[dict[str, Any]] = []
    standard_targets: dict[str, list[int]] = {}
    normalized_counts: dict[str, list[int]] = {}

    for idx, (raw_col, norm_col) in enumerate(zip(raw_headers, normalized_headers)):
        normalized_counts.setdefault(norm_col, []).append(idx)

        if norm_col in STANDARD_COLUMNS:
            status = "unchanged"
            standard_col: str | None = norm_col
            note = "Matches standard column name."
            standard_targets.setdefault(standard_col, []).append(idx)
        elif norm_col in ALIAS_TO_STANDARD:
            status = "automatic"
            standard_col = ALIAS_TO_STANDARD[norm_col]
            note = f"Mapped alias '{norm_col}' to standard column '{standard_col}'."
            standard_targets.setdefault(standard_col, []).append(idx)
        elif norm_col in AMBIGUOUS_ALIAS_CONFIG:
            candidate, reason = AMBIGUOUS_ALIAS_CONFIG[norm_col]
            status = "ambiguous"
            standard_col = None
            note = f"Ambiguous column (possible candidate: '{candidate}'). {reason}"
        else:
            status = "unknown"
            standard_col = None
            note = "Extra/unknown column preserved as-is."

        entry: dict[str, Any] = {
            "original_column": raw_col,
            "normalized_column": norm_col,
            "standard_column": standard_col,
            "mapping_status": status,
            "notes": note,
        }
        if norm_col in AMBIGUOUS_ALIAS_CONFIG:
            entry["possible_standard_column"] = AMBIGUOUS_ALIAS_CONFIG[norm_col][0]
        if standard_col == "discount":
            entry["discount_unit"] = DISCOUNT_UNIT_BY_ALIAS.get(norm_col, "percentage")

        initial_entries.append(entry)

    # Second pass: detect mapping conflicts and duplicate normalized columns.
    conflicting_indices: set[int] = set()
    column_conflicts: list[dict[str, Any]] = []
    duplicate_columns: list[str] = []

    for std_col, indices in standard_targets.items():
        if len(indices) > 1:
            conflicting_indices.update(indices)
            source_cols = [raw_headers[i] for i in indices]
            column_conflicts.append(
                {
                    "target_column": std_col,
                    "source_columns": source_cols,
                    "normalized_columns": [normalized_headers[i] for i in indices],
                    "reason": (
                        f"Multiple source columns {source_cols} map to standard column "
                        f"'{std_col}'. Cannot arbitrarily choose one."
                    ),
                }
            )
            if std_col not in duplicate_columns:
                duplicate_columns.append(std_col)

    for norm_col, indices in normalized_counts.items():
        if len(indices) > 1:
            # Skip if already recorded via standard_targets with the same name.
            if norm_col not in duplicate_columns:
                duplicate_columns.append(norm_col)
                conflicting_indices.update(indices)
                source_cols = [raw_headers[i] for i in indices]
                column_conflicts.append(
                    {
                        "target_column": norm_col,
                        "source_columns": source_cols,
                        "normalized_columns": [norm_col] * len(indices),
                        "reason": (
                            f"Multiple source columns {source_cols} normalize to the same "
                            f"column name '{norm_col}'."
                        ),
                    }
                )

    # Finalize mapping report, mapped headers, ambiguous list, discount metadata, and logs.
    mapped_headers: list[str] = []
    ambiguous_columns: list[dict[str, Any]] = []
    automatic_renames: list[str] = []
    discount_metadata: dict[str, Any] = {
        "source_column": None,
        "normalized_column": None,
        "unit": None,
    }

    for idx, entry in enumerate(initial_entries):
        if idx in conflicting_indices:
            entry["mapping_status"] = "conflict"
            target_label = entry["standard_column"] or entry["normalized_column"]
            entry["notes"] = (
                f"Conflict: multiple columns target '{target_label}'. "
                "Preserved without choosing one."
            )
            mapped_headers.append(entry["normalized_column"])
            continue

        if entry["mapping_status"] == "automatic":
            std_col = entry["standard_column"]
            mapped_headers.append(std_col)
            unit_suffix = (
                f" (discount unit: {entry['discount_unit']})"
                if "discount_unit" in entry
                else ""
            )
            automatic_renames.append(
                f"Automatically mapped column '{entry['original_column']}' "
                f"(normalized: '{entry['normalized_column']}') -> '{std_col}'{unit_suffix}."
            )
        elif entry["mapping_status"] == "unchanged":
            mapped_headers.append(entry["standard_column"])
        else:
            mapped_headers.append(entry["normalized_column"])
            if entry["mapping_status"] == "ambiguous":
                ambiguous_columns.append(
                    {
                        "original_column": entry["original_column"],
                        "normalized_column": entry["normalized_column"],
                        "possible_standard_column": entry.get("possible_standard_column"),
                        "notes": entry["notes"],
                    }
                )

        if entry["standard_column"] == "discount":
            discount_metadata = {
                "source_column": entry["original_column"],
                "normalized_column": entry["normalized_column"],
                "unit": entry.get("discount_unit", "percentage"),
            }

    return ColumnMappingResult(
        raw_headers=raw_headers,
        normalized_headers=normalized_headers,
        mapped_headers=mapped_headers,
        mapping_report=initial_entries,
        duplicate_columns=duplicate_columns,
        column_conflicts=column_conflicts,
        ambiguous_columns=ambiguous_columns,
        discount_metadata=discount_metadata,
        automatic_renames=automatic_renames,
    )
