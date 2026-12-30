"""Files the way real stores export them must give the same totals as the clean file."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

import pandas as pd
import pytest

from business_agent import calculate_kpis, load_validated_inputs
from data_agent.agent import run_data_agent

COLUMNS = ["order_id", "order_date", "product_id", "product_name", "category",
           "quantity", "unit_price", "unit_cost", "discount_pct", "order_status"]


@pytest.fixture(scope="module")
def clean() -> pd.DataFrame:
    source = Path(__file__).resolve().parent.parent / "test_datasets" / "noor_threads_sales.csv"
    return pd.read_csv(source, dtype=str)[COLUMNS].iloc[::10].reset_index(drop=True)


def analyse(raw: bytes, tmp_path: Path, **options: Any) -> tuple[dict[str, Any], dict[str, Any] | None]:
    path = tmp_path / "sales.csv"
    path.write_bytes(raw)
    report = run_data_agent(path, reports_dir=tmp_path / "out", **options)
    if not report["artifacts"]["cleaned_csv"]:
        return report, None
    return report, calculate_kpis(*load_validated_inputs(report))


def expected(df: pd.DataFrame) -> tuple[float, float]:
    d = df[df["order_status"].str.lower() == "delivered"]
    q, price, cost, disc = (d[c].astype(float) for c in ("quantity", "unit_price", "unit_cost", "discount_pct"))
    revenue = (q * price * (1 - disc / 100)).sum()
    return round(revenue, 2), round(revenue - (q * cost).sum(), 2)


def to_csv(df: pd.DataFrame, **kw: Any) -> bytes:
    return df.to_csv(index=False, **kw).encode()


FORMATS: dict[str, Callable[[pd.DataFrame], bytes]] = {
    "clean": to_csv,
    "day_first_dates": lambda d: to_csv(d.assign(order_date=pd.to_datetime(d.order_date).dt.strftime("%d/%m/%Y"))),
    "month_first_dates": lambda d: to_csv(d.assign(order_date=pd.to_datetime(d.order_date).dt.strftime("%m/%d/%Y"))),
    "thousands_commas": lambda d: to_csv(d.assign(unit_price=d.unit_price.astype(int).map("{:,}".format))),
    "currency_labels": lambda d: to_csv(d.assign(unit_price="Rs " + d.unit_price, unit_cost="PKR " + d.unit_cost)),
    "percent_signs": lambda d: to_csv(d.assign(discount_pct=d.discount_pct + "%")),
    "fraction_discounts": lambda d: to_csv(d.assign(discount_pct=(d.discount_pct.astype(float) / 100).astype(str))),
    "decimal_quantity": lambda d: to_csv(d.assign(quantity=d.quantity + ".0")),
    "trailing_blank_rows": lambda d: to_csv(d) + b"\n,,,,,,,,,\n\n",
    "semicolons": lambda d: to_csv(d, sep=";"),
    "excel_encoding": lambda d: d.assign(product_name=d.product_name + " é").to_csv(index=False).encode("cp1252"),
    "repeated_rows": lambda d: to_csv(pd.concat([d, d])),
    "wrong_revenue_column": lambda d: to_csv(d.assign(revenue="999999")),
    "renamed_product": lambda d: to_csv(d.assign(product_name=d.product_name.where(d.index < 150, d.product_name + " v2"))),
}


@pytest.mark.parametrize("name", FORMATS)
def test_format_does_not_change_the_totals(name: str, clean: pd.DataFrame, tmp_path: Path) -> None:
    report, kpi = analyse(FORMATS[name](clean), tmp_path)
    assert report["analysis_readiness"] == "ready", report["failed_requirements"]
    assert kpi is not None
    revenue, profit = expected(clean)
    assert kpi["overall_kpis"]["net_revenue"] == pytest.approx(revenue, abs=0.05)
    assert kpi["overall_kpis"]["gross_profit"] == pytest.approx(profit, abs=0.05)
    assert len(kpi["product_kpis"]["by_product"]) <= clean["product_id"].nunique()


def test_ambiguous_dates_are_not_guessed(clean: pd.DataFrame, tmp_path: Path) -> None:
    report, _ = analyse(to_csv(clean.assign(order_date="03/04/2026")), tmp_path)
    assert report["analysis_readiness"] == "blocked"


def test_mixed_currencies_are_rejected(clean: pd.DataFrame, tmp_path: Path) -> None:
    prices = clean["unit_price"].where(clean.index % 2 == 0, "$" + clean["unit_price"])
    prices = prices.where(clean.index % 2 == 1, "Rs " + clean["unit_price"])
    report, _ = analyse(to_csv(clean.assign(unit_price=prices)), tmp_path)
    assert report["analysis_readiness"] != "ready"


def test_repeated_rows_are_counted_once_without_costs(clean: pd.DataFrame, tmp_path: Path) -> None:
    no_cost = clean.drop(columns="unit_cost")
    _, kpi = analyse(to_csv(pd.concat([no_cost, no_cost])), tmp_path)
    assert kpi is not None
    assert kpi["overall_kpis"]["net_revenue"] == pytest.approx(expected(clean)[0], abs=0.05)
    assert kpi["overall_kpis"]["gross_profit"] is None


def test_one_missing_cost_hides_profit_but_keeps_sales(clean: pd.DataFrame, tmp_path: Path) -> None:
    broken = clean.copy()
    broken.loc[3, "unit_cost"] = ""
    _, kpi = analyse(to_csv(broken), tmp_path)
    assert kpi is not None
    assert kpi["overall_kpis"]["net_revenue"] == pytest.approx(expected(clean)[0], abs=0.05)
    assert kpi["overall_kpis"]["gross_profit"] is None


def test_faulty_rows_are_left_out_only_on_request(clean: pd.DataFrame, tmp_path: Path) -> None:
    broken = clean.copy()
    broken.loc[5, "quantity"] = "abc"
    broken.loc[9, "order_date"] = "not a date"
    blocked, kpi = analyse(to_csv(broken), tmp_path)
    assert kpi is None
    assert blocked["can_exclude_faulty_rows"] and blocked["faulty_row_count"] == 2

    report, kpi = analyse(to_csv(broken), tmp_path, exclude_faulty_rows=True)
    assert report["excluded_row_count"] == 2 and kpi is not None
    assert kpi["overall_kpis"]["net_revenue"] == pytest.approx(expected(clean.drop(index=[5, 9]))[0], abs=0.05)


def test_mostly_faulty_file_cannot_be_forced(clean: pd.DataFrame, tmp_path: Path) -> None:
    broken = clean.assign(quantity=clean["quantity"].where(clean.index % 2 == 0, "abc"))
    report, kpi = analyse(to_csv(broken), tmp_path, exclude_faulty_rows=True)
    assert kpi is None and report["excluded_row_count"] == 0


def test_plain_discount_column_uses_revenue_as_evidence(clean: pd.DataFrame, tmp_path: Path) -> None:
    d = clean.drop(columns="discount_pct").assign(discount="50")
    q, p = d["quantity"].astype(int), d["unit_price"].astype(int)
    report, kpi = analyse(to_csv(d.assign(revenue=(q * p - 50).astype(str))), tmp_path)
    assert report["discount_metadata"]["unit"] == "fixed_amount"
    delivered = d["order_status"].str.lower() == "delivered"
    assert kpi["overall_kpis"]["net_revenue"] == pytest.approx((q * p - 50)[delivered].sum())


@pytest.mark.parametrize("word", ["NA", "None", "null", "N/A", "nan"])
def test_names_that_look_like_empty_values_are_kept(word: str, clean: pd.DataFrame, tmp_path: Path) -> None:
    named = clean.assign(category=word, product_name=clean["product_name"].where(clean.index % 2 == 0, word))
    _, kpi = analyse(to_csv(named), tmp_path)
    assert kpi is not None and kpi["status"] == "success", kpi
    assert [c["category"] for c in kpi["category_kpis"]] == [word]
    assert kpi["overall_kpis"]["net_revenue"] == pytest.approx(expected(clean)[0], abs=0.05)


def test_codes_keep_their_leading_zeros(clean: pd.DataFrame, tmp_path: Path) -> None:
    coded = clean.assign(product_id="00" + clean["product_id"].str.extract(r"(\d+)")[0], order_id="000" + clean.index.astype(str))
    report, kpi = analyse(to_csv(coded), tmp_path)
    rows, _ = load_validated_inputs(report)
    assert set(rows["order_id"]) <= set(coded["order_id"])
    assert {p["product_id"] for p in kpi["product_kpis"]["by_product"]} <= set(coded["product_id"])


@pytest.mark.parametrize("name", ["selnum-template.csv", "selnum-sample-store.csv"])
def test_the_files_offered_on_the_website_are_accepted(name: str, tmp_path: Path) -> None:
    public = Path(__file__).resolve().parent.parent / "frontend" / "public"
    report, kpi = analyse((public / name).read_bytes(), tmp_path)
    assert report["analysis_readiness"] in ("ready", "partial"), report
    assert kpi is not None and kpi["status"] == "success"
    assert kpi["overall_kpis"]["gross_profit"] is not None
