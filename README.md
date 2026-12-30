# BusinessPulse Analytics

An e-commerce owner uploads a sales CSV and gets clear insights: what happened in the business, why, and what to do next.

**Problem:** small online businesses see their sales, but often do not know their real profit, their weak products, or why performance changes. This is true when sales are good or average, not only when they fall.

**Users:** e-commerce owners (Shopify, WooCommerce, Instagram shops, small online retailers).

## The four questions the app answers

| Question | How |
| :--- | :--- |
| What happened? | KPIs, monthly trends, problems and good news |
| Why might it have happened? | Root-cause analysis of products, prices, discounts and costs |
| What should I do? | Specific suggestions with an estimated monthly effect, and a what-if simulator |
| Did it work? | Saved decisions are compared with results before and after |

## How it works

1. **Upload:** the owner uploads a CSV file.
2. **Agent 1, data validation:** cleans the file, matches column names, and checks values and date range. If something is wrong, the owner gets instructions to fix it.
3. **Agent 2, business analyst:** calculates results, finds problems and their causes, runs what-if scenarios and suggests actions.
4. **Decision tracking:** the owner saves a decision and later sees if it worked.

All figures are calculated in Python. The app works without an API key. Simple questions on the **Ask** page are always answered by built-in rules, which use no tokens. With a Gemini key, other questions go to an AI agent: Gemini chooses which Python function to call and words the result, and an answer with a number that is not in the results is rejected. Questions, earlier answers and calculated results, including product names, are then sent to Google. See `AI_AGENT_PLAN.md`.

## Scope

Not part of the application:

- Customer retention analysis (a `customer_id` column is kept in the data but not analysed)
- Business Health Score out of 100
- Asking the owner to confirm business rules for shipping, taxes and other expenses
- Approve / Reject / Change buttons on each suggestion (the owner saves a decision with a form instead)

Profit means **gross profit**: sales after discounts minus product cost. Delivery, advertising, payment fees and taxes are not deducted.

## Project structure

```text
Business_Pulse_Analytic/
├── main.py                    # Command line entry point for Agent 1
├── agent2.py                  # Command line entry point for Agent 2
├── config.py                  # Columns, order statuses, limits, detection settings
├── data_agent/                # Agent 1
│   ├── agent.py               # Runs the validation workflow
│   ├── cleaning/              # Column names, date/currency/discount formats, cleaning
│   ├── validation/            # Checks and readiness: ready, partial or blocked
│   └── reports/               # JSON and client reports
├── business_agent/            # Agent 2
│   ├── agent.py               # Runs all modules; analyze_dataset is shared with the backend
│   ├── kpi_calculator.py      # Revenue, cost, profit, margin, products, months
│   ├── performance_detector.py  # Runs the detectors and ranks the result
│   ├── detection/             # One detector per area: overall, products, categories, channels, months
│   ├── recent_performance.py  # Last 3 months vs a fair baseline, margin breakdown
│   ├── root_cause_investigator.py  # Runs the investigation
│   ├── investigation/         # Its steps: scope, SQL totals, factors, issue, charts
│   ├── what_if_simulator.py
│   ├── recommendation_engine.py
│   ├── decision_tracker.py
│   ├── ai_explainer.py        # Plain-language summary and questions
│   └── safe_math.py           # Division and percentage helpers
├── backend/                   # FastAPI: the agents' results in plain words for the dashboard
│   ├── app.py                 # The API routes
│   ├── analysis.py            # Runs both agents on one file
│   ├── report.py              # Joins the parts below into one report
│   ├── overview.py, breakdown.py, problems.py, good_news.py, file_check.py
│   ├── what_if.py, decisions.py
│   ├── ai_agent.py, ai_tools.py  # The Ask page's AI agent and the functions it may call
│   ├── answers.py             # Built-in Ask answers, used without a key or when the AI fails
│   ├── pdf_report.py          # The report as a PDF to download
│   ├── problem_text.py, action_text.py, reasons.py, plain_text.py  # Wording for owners
│   ├── auth.py, db.py         # Sign-in, and database connections as the app user
│   └── storage.py             # Each user's files and decisions in PostgreSQL
├── database/                  # Tables, Row Level Security and the setup script
├── frontend/                  # Next.js website and dashboard, see frontend/README.md
├── scripts/                   # export_sample_data.py writes the website's sample figures
├── integrations/              # Gemini connection
├── tests/
├── test_datasets/             # Sample CSV files
└── reports/                   # Generated output, not in git
```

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

A file can have up to 5,000 rows and must cover 6 to 36 months. Without `unit_cost`, sales analysis still works and profit analysis is turned off. Only `completed` and `delivered` orders count as sales.

## Setup

Requires Python 3.10 or newer.

```powershell
pip install -r requirements.txt
```

For the AI agent on the Ask page, create a `.env` file with `GEMINI_API_KEY`. `GEMINI_MODEL` is optional, and `BUSINESSPULSE_ASK_AI=off` turns the agent off. Each browser gets 30 AI questions an hour. Never commit `.env`.

## Usage

### Run the website and dashboard

Requires Node.js. Install once:

```powershell
npm install --prefix frontend
```

Start the results service in one terminal, and keep it open:

```powershell
python -m uvicorn backend.app:app --port 8000
```

Start the website in a second terminal:

```powershell
npm run dev --prefix frontend
```

Open http://localhost:3000, choose a CSV file and press **See my results**. The dashboard is at http://localhost:3000/dashboard. **Download report** on the Overview page saves the results as a PDF.

Each user signs in, and their files, results and decisions are kept in PostgreSQL, where Row Level Security returns only their own rows. See `database/README.md` for the setup. The website has sign-up and sign-in pages; the dashboard needs an account, while the home page and demo stay public.

An earlier Streamlit version of the app is kept on the `streamlit-frontend` branch.

### Run the agents from the command line

```powershell
python main.py test_datasets\noor_threads_sales.csv
```

```powershell
python agent2.py test_datasets\noor_threads_sales.csv
```

`main.py` writes a validation report, a client report and, for ready or partial files, a cleaned CSV to `reports/`. `agent2.py` checks the file first, then prints the main results and writes a full JSON report there. Set `BUSINESSPULSE_REPORTS_DIR` to use another folder.

### Use Agent 2 from Python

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

## Tests

```powershell
pip install pytest
```

```powershell
python -m pytest tests -q --ignore=tests/test_gemini_connection.py --ignore=tests/test_gemini_agent2_integration.py
```

The two ignored files call the live Gemini API and need `GEMINI_API_KEY`.
