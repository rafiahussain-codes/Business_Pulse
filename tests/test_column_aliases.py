"""Tests for the Universal Column Alias Mapping System."""

from __future__ import annotations

import hashlib
import json
import logging
import sys
from pathlib import Path

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from config import DEFAULT_REPORTS_DIR, TEST_DATASETS_DIR
from data_agent.agent import run_data_agent
from data_agent.cleaning.column_aliases import (
    ALIAS_TO_STANDARD,
    COLUMN_ALIAS_CONFIG,
    STANDARD_COLUMNS,
    map_columns,
    normalize_column_name,
)

DATASETS_DIR = TEST_DATASETS_DIR
REPORTS_DIR = DEFAULT_REPORTS_DIR

VALID_MAPPING_STATUSES = {"automatic", "unchanged", "ambiguous", "unknown", "conflict"}


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_header_normalization() -> tuple[str, bool]:
    cases = {
        "  Order ID ": "order_id",
        "order-date": "order_date",
        "  Product__Name  ": "product_name",
        "unit  -- price": "unit_price",
        "Discount-Pct": "discount_pct",
        "OrderStatus": "order_status",
        "SKU": "sku",
    }
    ok = all(normalize_column_name(raw) == exp for raw, exp in cases.items())
    return ("header_normalization_rules", ok)


def test_all_10_required_columns_have_aliases() -> tuple[str, bool]:
    ok = set(COLUMN_ALIAS_CONFIG.keys()) == set(STANDARD_COLUMNS)
    for std_col in STANDARD_COLUMNS:
        aliases = COLUMN_ALIAS_CONFIG[std_col]
        if len(aliases) < 5:
            ok = False
        for alias in aliases:
            if ALIAS_TO_STANDARD.get(alias) != std_col:
                ok = False
    return ("all_10_standard_columns_alias_coverage", ok)


def test_each_required_column_alias_mapping() -> tuple[str, bool]:
    sample_aliases = [
        ("Order No", "order_id"),
        ("Sale-Date", "order_date"),
        ("SKU", "product_id"),
        ("Item Name", "product_name"),
        ("Department", "category"),
        ("Qty", "quantity"),
        ("Selling Price", "unit_price"),
        ("Cost Price", "unit_cost"),
        ("Discount Pct", "discount"),
        ("Fulfillment Status", "order_status"),
    ]
    raw_headers = [raw for raw, _ in sample_aliases]
    res = map_columns(raw_headers)
    ok = (
        res.mapped_headers == [std for _, std in sample_aliases]
        and not res.column_conflicts
        and not res.duplicate_columns
        and all(e["mapping_status"] == "automatic" for e in res.mapping_report)
        and len(res.automatic_renames) == 10
    )
    return ("each_of_10_required_columns_mapped_by_alias", ok)


def test_unchanged_and_unknown_preserved() -> tuple[str, bool]:
    headers = list(STANDARD_COLUMNS) + ["Customer Region", "Order Notes"]
    res = map_columns(headers)
    statuses = {e["original_column"]: e["mapping_status"] for e in res.mapping_report}
    ok = (
        all(statuses[col] == "unchanged" for col in STANDARD_COLUMNS)
        and statuses["Customer Region"] == "unknown"
        and statuses["Order Notes"] == "unknown"
        and "customer_region" in res.mapped_headers
        and "order_notes" in res.mapped_headers
        and not res.automatic_renames
    )
    return ("unchanged_and_unknown_columns_preserved", ok)


def test_ambiguous_aliases_not_auto_mapped() -> tuple[str, bool]:
    headers = [
        "order_id",
        "order_date",
        "product_id",
        "product_name",
        "category",
        "quantity",
        "unit_price",
        "unit_cost",
        "discount",
        "payment_status",
        "cost",
        "total_amount",
    ]
    res = map_columns(headers)
    status_by_raw = {e["original_column"]: e["mapping_status"] for e in res.mapping_report}
    std_by_raw = {e["original_column"]: e["standard_column"] for e in res.mapping_report}
    ok = (
        status_by_raw["payment_status"] == "ambiguous"
        and std_by_raw["payment_status"] is None
        and status_by_raw["cost"] == "ambiguous"
        and std_by_raw["cost"] is None
        and status_by_raw["total_amount"] == "ambiguous"
        and std_by_raw["total_amount"] is None
        and "order_status" not in res.mapped_headers
        and len(res.ambiguous_columns) == 3
    )
    return ("ambiguous_aliases_blocked_from_auto_mapping", ok)


def test_duplicate_alias_conflict_detection() -> tuple[str, bool]:
    headers = [
        "order_id",
        "order_date",
        "product_id",
        "product_name",
        "category",
        "qty",
        "Units Sold",
        "unit_price",
        "Selling Price",
        "unit_cost",
        "discount_pct",
        "discount_amount",
        "order_status",
    ]
    res = map_columns(headers)
    status_by_raw = {e["original_column"]: e["mapping_status"] for e in res.mapping_report}
    conflict_targets = {c["target_column"] for c in res.column_conflicts}
    ok = (
        conflict_targets == {"quantity", "unit_price", "discount"}
        and status_by_raw["qty"] == "conflict"
        and status_by_raw["Units Sold"] == "conflict"
        and status_by_raw["unit_price"] == "conflict"
        and status_by_raw["Selling Price"] == "conflict"
        and status_by_raw["discount_pct"] == "conflict"
        and status_by_raw["discount_amount"] == "conflict"
        and set(res.duplicate_columns) == {"quantity", "unit_price", "discount"}
    )
    return ("duplicate_alias_mapping_conflicts_detected", ok)


def test_discount_unit_metadata_percentage_vs_fixed() -> tuple[str, bool]:
    pct_res = map_columns(["discount_pct"])
    amt_res = map_columns(["discount_amount"])
    ok = (
        pct_res.discount_metadata["unit"] == "percentage"
        and pct_res.discount_metadata["source_column"] == "discount_pct"
        and amt_res.discount_metadata["unit"] == "fixed_amount"
        and amt_res.discount_metadata["source_column"] == "discount_amount"
    )
    return ("discount_unit_metadata_preserved", ok)


def test_end_to_end_alias_valid_csv() -> tuple[str, bool]:
    csv_path = DATASETS_DIR / "agent_aliases_valid.csv"
    before_hash = _sha256(csv_path)
    report = run_data_agent(csv_path, reports_dir=REPORTS_DIR, write_outputs=True)
    after_hash = _sha256(csv_path)

    cleaned_path = Path(report["artifacts"]["cleaned_csv"])
    cleaned_df = pd.read_csv(cleaned_path)
    json_data = json.loads(Path(report["artifacts"]["json_report"]).read_text(encoding="utf-8"))

    mapping_statuses = {e["mapping_status"] for e in json_data["mapping_report"]}
    ok = (
        before_hash == after_hash
        and report["analysis_readiness"] == "ready"
        and report["missing_columns"] == []
        and report["extra_columns"] == ["customer_city", "sales_channel"]
        and report["discount_metadata"]["unit"] == "fixed_amount"
        and report["discount_metadata"]["source_column"] == "Discount Amount"
        and mapping_statuses.issubset(VALID_MAPPING_STATUSES)
        and "automatic" in mapping_statuses
        and "unknown" in mapping_statuses
        and any("Automatically mapped column" in entry for entry in report["cleaning_log"])
        and set(STANDARD_COLUMNS).issubset(cleaned_df.columns)
        and "customer_city" in cleaned_df.columns
        and "sales_channel" in cleaned_df.columns
    )
    return ("end_to_end_all_aliases_and_fixed_discount_ready", ok)


def test_end_to_end_alias_conflict_and_ambiguous_csv() -> tuple[str, bool]:
    csv_path = DATASETS_DIR / "agent_alias_conflict.csv"
    before_hash = _sha256(csv_path)
    report = run_data_agent(csv_path, reports_dir=REPORTS_DIR, write_outputs=True)
    after_hash = _sha256(csv_path)

    statuses = {e["original_column"]: e["mapping_status"] for e in report["mapping_report"]}
    ok = (
        before_hash == after_hash
        and report["analysis_readiness"] == "blocked"
        and "order_status" in report["missing_columns"]
        and "unit_price" in report["duplicate_columns"]
        and len(report["column_conflicts"]) == 1
        and statuses["unit_price"] == "conflict"
        and statuses["Selling Price"] == "conflict"
        and statuses["payment_status"] == "ambiguous"
        and statuses["discount_pct"] == "automatic"
        and report["artifacts"]["cleaned_csv"] is None
    )
    return ("end_to_end_conflict_and_ambiguous_payment_status_blocked", ok)


def test_noor_threads_real_dataset_if_present() -> tuple[str, bool]:
    csv_path = DATASETS_DIR / "noor_threads_sales.csv"
    if not csv_path.exists():
        return ("real_dataset_noor_threads_check", True)

    before_hash = _sha256(csv_path)
    report = run_data_agent(csv_path, reports_dir=REPORTS_DIR, write_outputs=True)
    after_hash = _sha256(csv_path)

    statuses = {e["original_column"]: e["mapping_status"] for e in report["mapping_report"]}
    ok = (
        before_hash == after_hash
        and report["analysis_readiness"] == "ready"
        and report["missing_columns"] == []
        and report["cleaned_rows"] == report["original_rows"]
        and statuses["discount_pct"] == "automatic"
        and report["discount_metadata"]["unit"] == "percentage"
        and statuses["cost"] == "ambiguous"
        and report["blocked_analyses"] == []
        and report["artifacts"]["cleaned_csv"] is not None
    )
    return ("real_dataset_noor_threads_alias_and_ambiguity", ok)


def main() -> int:
    logging.basicConfig(level=logging.CRITICAL, format="%(levelname)s: %(message)s")

    tests = [
        test_header_normalization,
        test_all_10_required_columns_have_aliases,
        test_each_required_column_alias_mapping,
        test_unchanged_and_unknown_preserved,
        test_ambiguous_aliases_not_auto_mapped,
        test_duplicate_alias_conflict_detection,
        test_discount_unit_metadata_percentage_vs_fixed,
        test_end_to_end_alias_valid_csv,
        test_end_to_end_alias_conflict_and_ambiguous_csv,
        test_noor_threads_real_dataset_if_present,
    ]

    print("=" * 85)
    print("BusinessPulse Analytics - Universal Column Alias Mapping Test Suite")
    print("=" * 85)
    passed_count = 0
    for fn in tests:
        name, ok = fn()
        if ok:
            passed_count += 1
        print(f"{name:<60} : {'PASS' if ok else 'FAIL'}")

    print("-" * 85)
    total = len(tests)
    print(f"Summary: {passed_count}/{total} alias mapping tests passed -> {'PASS' if passed_count == total else 'FAIL'}")
    print("=" * 85)
    return 0 if passed_count == total else 1


if __name__ == "__main__":
    sys.exit(main())
