"""Command line entry point for Agent 2 (Business Analyst).

Usage:
    python agent2.py
    python agent2.py path/to/sales.csv
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path
from typing import Any

from business_agent.agent import run_business_agent
from config import TEST_DATASETS_DIR
from data_agent.agent import run_data_agent

DEFAULT_DATASET_PATH: Path = TEST_DATASETS_DIR / "noor_threads_sales.csv"

SCENARIOS: list[dict[str, Any]] = [
    {"scenario_name": "Price +5%", "price_change_pct": 5.0},
    {"scenario_name": "Discounts reduced by half", "discount_change_pct": -50.0},
    {"scenario_name": "Items sold +10%", "quantity_change_pct": 10.0},
]

QUESTIONS: dict[str, str] = {
    "what_happened": "What happened?",
    "why_might_it_have_happened": "Why might it have happened?",
    "what_should_i_do": "What should I do?",
    "did_it_work": "Did it work?",
}


def _number(value: float | None, spec: str = ",.2f") -> str:
    return "not available" if value is None else format(value, spec)


def print_report(result: dict[str, Any]) -> None:
    """Print the main figures, scenarios, recommendations and the four answers."""
    kpis = result["module_01_kpis"]
    totals = kpis["overall_kpis"]
    period = kpis["metadata"]["reporting_period"]
    health = result["module_02_detection"]["overall_performance_summary"]

    print(f"Business analysis: {result['file_name']}")
    print("=" * 80)
    print(f"Period        : {period['start_date']} to {period['end_date']} ({period['months_covered']} months)")
    print(f"Net revenue   : {_number(totals['net_revenue'])}")
    print(f"Discounts     : {_number(totals['total_discounts'])}")
    print(f"Product cost  : {_number(totals['total_cost'])}")
    print(f"Gross profit  : {_number(totals['gross_profit'])} (margin {_number(totals['profit_margin_pct'])}%)")
    print(f"Orders, units : {totals['total_orders']}, {totals['total_units_sold']}")
    print(f"Health        : {health['health_status']} ({health['summary']})")

    print("\nWhat-if scenarios (calculations, not predictions):")
    for scenario in result["module_04_simulations"]:
        if scenario["status"] != "success":
            print(f"  - {scenario['scenario_name']}: {'; '.join(scenario['errors'])}")
            continue
        change = scenario["financial_differences"]
        print(
            f"  - {scenario['scenario_name']}: revenue {_number(change['revenue_difference'], '+,.2f')}, "
            f"profit {_number(change['gross_profit_difference'], '+,.2f')}"
        )

    print("\nTop recommendations:")
    for rec in result["module_05_recommendations"]["recommendations"][:3]:
        print(
            f"  {rec['priority_rank']}. {rec['title']} "
            f"(estimated profit effect: {_number(rec['estimated_profit_impact'], '+,.2f')})"
        )

    answers = result["module_07_explanation"]["decision_center"]
    for key, question in QUESTIONS.items():
        print(f"\n{question}\n  {answers[key]['answer']}")
    print(f"\nFull JSON report: {result['report_path']}")


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s: %(message)s")
    args = argv if argv is not None else sys.argv[1:]
    csv_path = Path(args[0]) if args else DEFAULT_DATASET_PATH
    if not csv_path.exists():
        print(f"File not found: {csv_path}")
        return 1

    validation = run_data_agent(csv_path)
    result = run_business_agent(validation, scenarios=SCENARIOS)
    if result["status"] != "success":
        print("This file cannot be analysed: " + "; ".join(result["errors"]))
        return 1
    print_report(result)
    return 0


if __name__ == "__main__":
    sys.exit(main())
