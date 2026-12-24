# BusinessPulse Analytics

A modular, deterministic Python analytics system for e-commerce sales datasets. It separates **data ingestion, cleaning, alias mapping, validation, and readiness gating (Agent 1)** from **business analysis, problem detection, SQL root-cause investigation, and what-if simulation (Agent 2)**.

All financial calculations, validation checks, detections, root-cause breakdowns, and simulations run in pure Python, Pandas, NumPy, and SQLite—never guessing missing values, never mutating uploaded files, and never delegating core math to an LLM.

---

## Architecture Overview

### Agent 1 — Data Validation & Cleaning Agent (`data_agent/`)
Processes uploaded CSV files through an 8-step workflow controlled by `data_agent/agent.py`:
1. **Initial Cleaning & Universal Column Alias Mapping** (`data_agent/cleaning/`) — Normalizes headers to `snake_case`, maps recognized aliases for all 10 mandatory columns, preserves extra/unknown columns, detects mapping conflicts without choosing arbitrarily, flags semantically ambiguous columns (e.g., `payment_status`, `cost`, `total_amount`), preserves discount unit metadata (`percentage` vs. `fixed_amount`), trims whitespace, detects exact duplicate rows (while allowing multi-item orders with shared `order_id`), and safely normalizes unambiguous date formats to `YYYY-MM-DD`.
2. **File Limits** — Enforces a maximum of `5,000` original rows (checked before deduplication).
3. **Required Column Validation** — Verifies all 10 mandatory columns and reports missing, duplicate, conflicting, and extra columns.
4. **Data Validation** — Validates data types, positive quantities, non-negative prices/costs, valid discount bounds, allowed order statuses, and empty values without assuming missing numbers are zero.
5. **Date History Validation** — Requires `6` to `36` calendar months (`3` years) of valid `order_date` history; rejects invalid or ambiguous numeric dates.
6. **IF/ELSE Readiness Engine** (`data_agent/validation/readiness_engine.py`) — Classifies datasets as `ready`, `partial` (e.g., missing `unit_cost` blocks profit analysis while revenue remains possible), or `blocked`, with actionable client correction instructions.
7. **Final Cleaning** — Removes exact duplicate rows on a working copy, canonicalizes types, and records a complete `cleaning_log`.
8. **Final Quality Check & Reporting** (`data_agent/reports/report_generator.py`) — Re-validates the cleaned DataFrame and writes JSON validation reports, client-facing text reports, and cleaned CSVs into `reports/`.

### Agent 2 — Business Analyst Agent (`business_agent/`)
Operates strictly on validated, analysis-ready datasets and Agent 1 metadata:
- **Module 1: KPI Calculator** (`business_agent/kpi_calculator.py`) — Calculates 10 overall business KPIs, product-level KPIs (including best/lowest performers), category-level KPIs, and chronological monthly KPIs. Respects Agent 1's `discount_metadata.unit` (percentage vs. fixed-amount per line), counts orders by unique `order_id`, includes `completed`/`delivered` orders in financial KPIs, excludes `pending`/`processing`/`cancelled`, and tracks `shipped`/`returned`/`refunded` separately.
- **Module 2: Performance Detector** (`business_agent/performance_detector.py`) — Detects overall, product, category, and monthly issues (declining revenue/profit/margin/AOV, negative profit, low margins, high discounts with weak profitability, volume drops, and robust MAD z-score anomalies) using configurable thresholds (`DEFAULT_DETECTION_THRESHOLDS`). Assigns `Critical`, `Warning`, or `Informational` severity and generates 5 Matplotlib charts.
- **Module 3: Root-Cause Investigator** (`business_agent/root_cause_investigator.py`) — Investigates only the problems detected by Module 2 using in-memory SQLite SQL queries and Pandas. Computes product/category contributions to period-over-period changes, tracks quantity/price/cost/discount shifts, flags incomplete months, avoids claiming correlation proves causation, explicitly returns `"Insufficient data to determine."` when evidence is lacking, and generates 5 investigation charts.
- **Module 4: What-If Simulator** (`business_agent/what_if_simulator.py`) — Simulates percentage changes to selling price, discount (`relative` or `percentage_points`), sales quantity, and unit cost for a single product or the entire business. Reuses Module 1 formulas, enforces range validation, never mutates the input DataFrame, and clearly labels outputs as arithmetic scenarios rather than predictions.

---

## Project Structure

```text
Business_Pulse_Analytic/
├── config.py                              # Shared schema, row limits (5,000), date limits (6–36 months), paths
├── main.py                                # CLI entry point for Agent 1
├── requirements.txt                       # Python dependencies
├── README.md
├── data_agent/                            # Agent 1: Data Validation & Cleaning
│   ├── __init__.py
│   ├── agent.py                           # Central 8-step workflow coordinator
│   ├── cleaning/
│   │   ├── __init__.py
│   │   ├── column_aliases.py              # Universal alias config, ambiguity & conflict detection
│   │   └── data_cleaner.py                # Initial & final cleaning on working copies
│   ├── validation/
│   │   ├── __init__.py
│   │   ├── csv_validator.py               # Standalone 10-column CSV schema validator
│   │   ├── data_validator.py              # Limits, schema, value, and date-history validation
│   │   └── readiness_engine.py            # IF/ELSE readiness & per-analysis gating
│   └── reports/
│       ├── __init__.py
│       └── report_generator.py            # JSON & client-facing report generation
├── business_agent/                        # Agent 2: Business Analyst Modules
│   ├── __init__.py
│   ├── kpi_calculator.py                  # Module 1: KPI calculations
│   ├── performance_detector.py            # Module 2: Performance detection & charts
│   ├── root_cause_investigator.py         # Module 3: SQL/Pandas root-cause investigation & charts
│   └── what_if_simulator.py               # Module 4: Deterministic what-if simulation
├── tests/                                 # Automated test suites
│   ├── __init__.py
│   ├── test_validator.py                  # Standalone CSV validator tests
│   ├── test_agent.py                      # 13-scenario Agent 1 tests
│   ├── test_column_aliases.py             # Universal column alias mapping tests
│   ├── test_kpi_calculator.py             # Module 1 tests
│   ├── test_performance_detector.py       # Module 2 tests
│   ├── test_root_cause_investigator.py    # Module 3 tests
│   └── test_what_if_simulator.py          # Module 4 tests
├── test_datasets/                         # Sample & real-world test CSV datasets
└── reports/                               # Generated JSON reports, client reports, cleaned CSVs
    └── visualizations/                    # Generated Matplotlib PNG charts
```

---

## Standard 10-Column CSV Schema

| Column | Type | Rule | Example Recognized Aliases |
| :--- | :--- | :--- | :--- |
| `order_id` | string | Non-empty (may repeat across items in the same order) | `order_no`, `invoice_id`, `transaction_id`, `txn_id` |
| `order_date` | date | Valid date (`YYYY-MM-DD`; 6–36 months history) | `sale_date`, `purchase_date`, `invoice_date`, `date` |
| `product_id` | string | Non-empty identifier | `sku`, `prod_id`, `item_id`, `product_code` |
| `product_name` | string | Non-empty string | `item_name`, `product_title`, `prod_name` |
| `category` | string | Non-empty string | `product_category`, `department`, `cat` |
| `quantity` | integer | Positive integer (`> 0`) | `qty`, `units_sold`, `order_qty`, `units` |
| `unit_price` | float | Non-negative finite number (`>= 0`) | `price`, `selling_price`, `sale_price`, `rate` |
| `unit_cost` | float | Non-negative finite number (`>= 0`) | `cost_price`, `cost_per_unit`, `cogs_per_unit` |
| `discount` | float | Percentage `[0, 100]` or fixed currency amount `>= 0` | `discount_pct` (%), `discount_amount` (fixed) |
| `order_status` | string | `completed`, `delivered`, `shipped`, `pending`, `processing`, `cancelled`, `returned`, `refunded` | `status`, `fulfillment_status`, `delivery_status` |

Extra columns (such as `region`, `city`, `sales_channel`, `payment_method`) are preserved automatically. Semantically ambiguous headers (such as `payment_status`, `cost`, `total_amount`, `ship_date`) are never auto-mapped without confirmation.

---

## Setup & Installation

Requires **Python 3.10+**.

```powershell
pip install -r requirements.txt
```


---

## Usage

### 1. Run Agent 1 (CLI)

Validate, clean, and generate reports for any CSV file:

```powershell
python main.py test_datasets\noor_threads_sales.csv
```

Optionally specify a custom output directory:

```powershell
python main.py path\to\sales.csv reports
```

Outputs saved in `reports/`:
- `<name>_validation_report.json` — Structured validation, alias mapping, and readiness JSON report.
- `<name>_client_report.txt` — Human-readable client summary and correction instructions.
- `<name>_cleaned.csv` — Cleaned dataset (generated only when `analysis_readiness == "ready"` and Step 8 quality verification passes).

### 2. Run Agent 2 Modules (Python)

```python
from data_agent.agent import run_data_agent
from business_agent import (
    load_validated_inputs,
    calculate_kpis,
    detect_performance_issues,
    investigate_root_causes,
    simulate_scenario,
)

# Step 1: Validate & clean with Agent 1
a1_report = run_data_agent("test_datasets/noor_threads_sales.csv")
df, metadata = load_validated_inputs(a1_report)

# Module 1: Calculate KPIs
kpis = calculate_kpis(df, metadata)

# Module 2: Detect performance issues & generate charts
detection = detect_performance_issues(kpis, validated_df=df, generate_charts=True)

# Module 3: Investigate detected problems with SQL + Pandas & generate charts
root_causes = investigate_root_causes(df, kpis, detection, generate_charts=True)

# Module 4: Run a deterministic what-if simulation
sim = simulate_scenario(
    df,
    metadata,
    scenario_name="Increase Price by 5%",
    price_change_pct=5.0,
)
```

---

## Running the App

```powershell
streamlit run app.py
```

## Running Tests

```powershell
python -m pytest tests -q
```

The tests in `test_gemini_connection.py` and `test_gemini_agent2_integration.py` call the live Gemini API and need `GEMINI_API_KEY` in `.env`.

Useful places to look:
- `tests/test_customer_files.py`: file formats real stores export (dates, currency labels, encodings, faulty rows)
- `tests/test_insights.py`: advice is current, for the right reason, and the right amount
- `business_agent/recent_performance.py`: recent months compared with a fair baseline, and the margin breakdown
