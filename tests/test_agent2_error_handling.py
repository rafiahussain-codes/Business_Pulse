"""Agent 2 modules refuse bad input with an error instead of a wrong answer."""

from __future__ import annotations

from pathlib import Path

import pytest

import agent2
from business_agent import (
    answer_business_question,
    approve_and_save_decision,
    calculate_kpis,
    detect_performance_issues,
    investigate_root_causes,
    load_validated_inputs,
    simulate_scenario,
)
from config import TEST_DATASETS_DIR
from data_agent.agent import run_data_agent


@pytest.fixture(scope="module")
def dataset():
    return load_validated_inputs(run_data_agent(TEST_DATASETS_DIR / "noor_threads_sales.csv", write_outputs=True))


def test_missing_discount_unit_stops_every_later_module(dataset) -> None:
    df, _ = dataset
    kpis = calculate_kpis(df, {"file_name": "no_unit.csv", "analysis_readiness": "ready"})
    detection = detect_performance_issues(kpis)
    assert kpis["status"] == "error"
    assert detection["status"] == "error"
    assert investigate_root_causes(df, kpis, detection)["status"] == "error"


def test_simulation_rejects_bad_percentage_and_unknown_product(dataset) -> None:
    df, metadata = dataset
    assert simulate_scenario(df, metadata, price_change_pct=-150.0)["status"] == "error"
    assert simulate_scenario(df, metadata, price_change_pct=5.0, product_id="INVALID_SKU")["status"] == "error"


def test_invalid_decision_and_empty_question_are_rejected(tmp_path: Path) -> None:
    decision = approve_and_save_decision(
        decision_title="",
        reason="",
        decision_date="invalid-date",
        target_kpi="unknown_kpi",
        baseline_kpi_result={"status": "error"},
        store_path=tmp_path / "decisions.json",
    )
    assert decision["status"] == "error"
    assert answer_business_question("", kpi_result={"status": "success"})["status"] == "error"


@pytest.mark.parametrize(
    ("file_name", "exit_code"),
    [
        ("noor_threads_sales.csv", 0),
        ("sitara_wear_sales.csv", 0),
        ("agent_missing_unit_cost.csv", 0),
        ("agent_missing_columns.csv", 1),
        ("does_not_exist.csv", 1),
    ],
)
def test_command_line_works_for_any_store(file_name: str, exit_code: int, capsys) -> None:
    assert agent2.main([str(TEST_DATASETS_DIR / file_name)]) == exit_code
    assert capsys.readouterr().out
