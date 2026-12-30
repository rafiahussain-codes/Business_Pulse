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
python main.py test_datasets\noor_threads_sales.csv
python agent2.py test_datasets\noor_threads_sales.csv
python -m pytest tests -q --ignore=tests/test_gemini_connection.py --ignore=tests/test_gemini_agent2_integration.py
```

The two ignored test files call the live Gemini API.

Website and dashboard need both servers, each in its own terminal:

```powershell
python -m uvicorn backend.app:app --port 8000
npm run dev --prefix frontend
```

Frontend, run in `frontend/`: `npm run dev`, `npm test`, `npm run lint`, `npm run typecheck`, `npm run build`.

## Architecture

- `data_agent/` (Agent 1) cleans and validates, and returns a report with `analysis_readiness`: `ready`, `partial` or `blocked`.
- `business_agent/` (Agent 2) only takes Agent 1's report, through `load_validated_inputs`. `business_agent/agent.py` runs the modules in order: KPIs, detection, root cause, what-if, recommendations, decisions, explanation.
- `business_agent/agent.py::analyze_dataset` is the shared step used by both the backend and `run_business_agent`. Change the pipeline there, not in the backend. Put calculations in the agents.
- `performance_detector.py` and `root_cause_investigator.py` coordinate; their logic is in `detection/` and `investigation/`. Use `safe_math.py` for divisions and percentages.
- `backend/` (FastAPI) runs the agents through `backend/analysis.py` and joins the results into one report in `backend/report.py`. All sentences for owners are written here, in `problem_text.py`, `action_text.py`, `reasons.py` and `plain_text.py`.
- The Ask page answers simple questions first with `answers.sure`, which uses no tokens. Other questions go to an AI agent: `backend/ai_agent.py` lets Gemini call the functions in `backend/ai_tools.py`, checks the numbers, and returns nothing on any problem so `backend/answers.py` answers instead. `GEMINI_API_KEY` turns it on; `BUSINESSPULSE_ASK_AI=off` turns it off, as `tests/conftest.py` does.
- `backend/pdf_report.py` makes the PDF for the Download report button from that same report. Its font has Latin letters only; other letters appear as ? with a note.
- `backend/auth.py` handles sign-in with a session cookie, email confirmation and password reset (`backend/mailer.py`, off until SMTP is set); `backend/account.py` deletes a user's data or account. `backend/events.py` writes the activity log (sign-ins, actions, errors, AI tokens; never question text, passwords or file contents). `backend/admin.py` serves `/admin` to users marked `is_admin` in the database; it must never return passwords, file contents or sales figures. The privacy page is `frontend/src/app/privacy/`; keep it true when data handling changes. `backend/storage.py` keeps each user's files and decisions in PostgreSQL as that user, so Row Level Security applies; `database/` holds the tables and rules. Never use `DATABASE_ADMIN_URL` for a request. The website's `/signin` and `/signup` pages use `components/auth/auth-form.tsx`, and the dashboard sends signed-out visitors to `/signin`.
- `frontend/` is the Next.js website and dashboard. The dashboard (`src/app/dashboard/`, `src/components/dashboard/`) only displays the backend's report; do not calculate figures there. `/api` is passed to `BUSINESSPULSE_API_URL`, by default `http://127.0.0.1:8000`. Read `frontend/AGENTS.md` before changing it. Text is in `src/content/`, shared UI in `src/components/ui/`, colours in `src/app/globals.css`. Figures in `src/data/` come from `scripts/export_sample_data.py`; never type them by hand.
- Deployment is two Vercel projects (see `DEPLOY.md`): the root `app.py`, `vercel.json` and `.python-version` are the backend's. Vercel allows 4.5 MB per request and writes only to `/tmp`, so keep uploads at 4 MB and keep no state in memory or on disk that must last.
- `config.py` holds shared columns, order statuses, limits and detection settings.

## Rules

- All figures come from Python, never from the language model. AI text must pass the numeric check in `ai_explainer.py`, and the app must work without an API key.
- Never guess a missing cost or change the uploaded file. When a format is assumed, show the owner a note or warning.
- Profit is gross profit (sales after discounts minus product cost). Say so wherever it could be misread.
- Only completed and delivered orders count as sales.
- Compare recent months with the same months last year when the data allows it, so seasons are not reported as problems.
- Suggested gains are per month and for the affected items only.
- Each upload is its own row in the `files` table, so stores with the same file name do not mix.
- Text for owners is short, plain English without technical terms. Technical detail goes in collapsible sections.
- Never print or commit `.env`.

## Tests

- Add a test for each bug fix. File format cases go in `tests/test_customer_files.py`; advice and causes in `tests/test_insights.py`.
- Backend routes are tested in `tests/test_backend_api.py` and its wording in `tests/test_backend_text.py`, and the PDF in `tests/test_backend_pdf.py`. The AI agent is tested with a stand-in model in `tests/test_ai_agent.py`.
- Route tests use the folder stand-in in `tests/folder_store.py`. `tests/test_database_*.py` and `tests/test_auth.py` use the real test database named by `TEST_DATABASE_URL` in `.env`.
- `tests/conftest.py` makes older tests that return a result tuple really fail. Keep it.
- Tests write to a temporary folder set through `BUSINESSPULSE_REPORTS_DIR` in `conftest.py`, never to `reports/`. Separate pytest runs can go in parallel.
- `reports/` is generated and ignored by git, but `reports/decisions_ledger.json` holds the owner's saved decisions, and `reports/workspaces/` holds dashboard files and decisions. Do not delete them.

## Working with the user

- Reply in simple Roman Urdu. Code, comments and documentation are in English.
- The user approves designs before they are built.
- Branches: `streamlit-frontend` (the retired Streamlit app, kept as a copy), `nextjs-frontend`, `fastapi-backend`.
- Website, login and dashboard designs are approved. The website, dashboard and FastAPI backend are built. Next: login and a database. The Streamlit app has been removed; do not bring it back unless the user asks.
- One account has one store for now. What if uses the last three months so its figures agree with Problems.
