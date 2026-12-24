"""Write the sample store figures used by the frontend, calculated by the real agents.

Usage (from the project folder):
    python scripts/export_sample_data.py
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from business_agent import calculate_kpis, detect_performance_issues, load_validated_inputs  # noqa: E402
from config import TEST_DATASETS_DIR  # noqa: E402
from data_agent.agent import run_data_agent  # noqa: E402

SAMPLE_CSV = TEST_DATASETS_DIR / "noor_threads_sales.csv"
OUTPUT_PATH = PROJECT_ROOT / "frontend" / "src" / "data" / "sample-store.json"


def build_sample() -> dict[str, Any]:
    with tempfile.TemporaryDirectory() as reports_dir:
        df, metadata = load_validated_inputs(run_data_agent(SAMPLE_CSV, reports_dir=reports_dir))
    kpis = calculate_kpis(df, metadata)
    recent = detect_performance_issues(kpis, validated_df=df)["recent_performance"]

    in_recent_months = df["order_date"].astype(str).str[:7].isin(recent["recent_months"])
    recent_totals = calculate_kpis(df[in_recent_months].copy(), metadata)["overall_kpis"]
    month_count = len(recent["recent_months"])

    return {
        "months": [
            {
                "month": row["month"],
                "sales": round(row["net_revenue"]),
                "profit": round(row["gross_profit"]),
                "marginPct": round(row["profit_margin_pct"], 1),
            }
            for row in kpis["monthly_kpis"]
        ],
        "recentMonth": {
            "sales": round(recent_totals["net_revenue"] / month_count),
            "productCost": round(recent_totals["total_cost"] / month_count),
        },
    }


def main() -> None:
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(json.dumps(build_sample(), indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"Saved {OUTPUT_PATH.relative_to(PROJECT_ROOT)}")


if __name__ == "__main__":
    main()
