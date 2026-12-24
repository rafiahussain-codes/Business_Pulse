# CLAUDE.md

Guidance for Claude Code in this repository. See `README.md` for the product overview, CSV schema and project structure.

## Product

BusinessPulse Analytics: an e-commerce owner uploads a sales CSV and learns what happened, why, what to do, and whether it worked. The owner may have good, average or falling sales; do not assume the problem is low profit.

## Out of scope

The user decided to leave these out. Do not build, suggest or mention them in the UI unless the user asks:

- Customer retention analysis
- Business Health Score out of 100
- Confirming business rules for shipping, taxes and other expenses
- Approve / Reject / Change buttons on each suggestion

The existing form that saves a decision and checks it later stays.

## Commands

```powershell
streamlit run app.py
python main.py test_datasets\noor_threads_sales.csv
python agent2.py test_datasets\noor_threads_sales.csv
python -m pytest tests -q --ignore=tests/test_gemini_connection.py --ignore=tests/test_gemini_agent2_integration.py
```

The two ignored test files call the live Gemini API.

## Architecture

- `data_agent/` (Agent 1) cleans and validates, and returns a report with `analysis_readiness`: `ready`, `partial` or `blocked`.
- `business_agent/` (Agent 2) only takes Agent 1's report, through `load_validated_inputs`. `business_agent/agent.py` runs the modules in order: KPIs, detection, root cause, what-if, recommendations, decisions, explanation.
- `app.py` holds page setup and navigation. `ui/state.py` runs the agents on an upload, `ui/components.py` has shared display helpers, and `ui/screens/` has one file per screen. The UI displays results; put calculations in the agents.
- `business_agent/agent.py::analyze_dataset` is the shared step used by both the app and `run_business_agent`. Change the pipeline there, not in the UI.
- `performance_detector.py` and `root_cause_investigator.py` coordinate; their logic is in `detection/` and `investigation/`. Use `safe_math.py` for divisions and percentages.
- `config.py` holds shared columns, order statuses, limits and detection settings.

## Rules

- All figures come from Python, never from the language model. AI text must pass the numeric check in `ai_explainer.py`, and the app must work without an API key.
- Never guess a missing cost or change the uploaded file. When a format is assumed, show the owner a note or warning.
- Profit is gross profit (sales after discounts minus product cost). Say so wherever it could be misread.
- Only completed and delivered orders count as sales.
- Compare recent months with the same months last year when the data allows it, so seasons are not reported as problems.
- Suggested gains are per month and for the affected items only.
- Each upload gets its own folder in `reports/runs/`, so stores with the same file name do not mix.
- Text for owners is short, plain English without technical terms. Technical detail goes in expanders.
- Never print or commit `.env`.

## Tests

- Add a test for each bug fix. File format cases go in `tests/test_customer_files.py`; advice and causes in `tests/test_insights.py`.
- `tests/conftest.py` makes older tests that return a result tuple really fail. Keep it.
- Tests write to a temporary folder set through `BUSINESSPULSE_REPORTS_DIR` in `conftest.py`, never to `reports/`. Separate pytest runs can go in parallel.
- `reports/` is generated and ignored by git, but `reports/decisions_ledger.json` holds the owner's saved decisions. Do not delete it.

## Working with the user

- Reply in simple Roman Urdu. Code, comments and documentation are in English.
- The user approves designs before they are built.
- Next: finish the website design, then a FastAPI backend and Next.js frontend. Streamlit is retired later.
