# Selnum

**Upload a sales CSV. See what happened, why, and what to do next.**

[**Open the live app**](https://selnum.vercel.app) · [File format guide](https://selnum.vercel.app/guide) · [Deploy](DEPLOY.md) · [Database setup](database/README.md)

![Next.js](https://img.shields.io/badge/Next.js-16-000000?logo=nextdotjs)
![FastAPI](https://img.shields.io/badge/FastAPI-Python-009688?logo=fastapi&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-Row%20Level%20Security-4169E1?logo=postgresql&logoColor=white)
![Gemini](https://img.shields.io/badge/Gemini-optional%20AI%20agent-8E75B2?logo=googlegemini&logoColor=white)

Small online stores see their sales, but often do not know their real profit, their weak products, or why results change. This is true when sales are good or average, not only when they fall.

| Question | What the app gives |
| :--- | :--- |
| 📊 What happened? | Key figures, monthly trends, problems and good news |
| 🔍 Why might it have happened? | Causes across products, prices, discounts and costs |
| ✅ What should I do? | Suggestions with an estimated monthly effect, and a what-if simulator |
| 🔁 Did it work? | Saved decisions compared before and after |

## How it works

```mermaid
flowchart LR
    A([Sign up]) --> B[Upload CSV]
    B --> C{"Agent 1<br/>file usable?"}
    C -- No --> D[Show what to fix] --> B
    C -- Yes --> E["Agent 2<br/>analyse the business"]
    E --> F[Dashboard and PDF]
    F --> G[Save a decision]
    G --> H[Add a newer file]
    H --> I([Did it work?])
```

All figures are calculated in Python. The two agents are rule-based: the same file always gives the same results.

## Architecture

```mermaid
flowchart TB
    U([Store owner]) --> W["Website and dashboard<br/>Next.js on Vercel"]
    W -- "/api" --> B["Backend<br/>FastAPI on Vercel, Singapore"]
    B --> A1["Agent 1: validation"]
    A1 --> A2["Agent 2: analysis"]
    B <--> DB[("PostgreSQL on Neon<br/>Row Level Security")]
    B -. "harder questions" .-> G["Google Gemini"]
```

## The Ask page: an AI agent

Simple questions are answered by built-in rules and use no AI tokens. For other questions, Gemini chooses which Python function to call.

```mermaid
flowchart TD
    Q([Question]) --> S{Simple?}
    S -- Yes --> R[Built-in answer]
    S -- No --> K{"AI available?<br/>key set, under 30 an hour"}
    K -- No --> R
    K -- Yes --> T["Gemini picks a function<br/>overview, months, products, problems, what-if"]
    T --> P[Python returns the figures]
    P --> W[Gemini writes a short answer]
    W --> N{"Every number<br/>in the results?"}
    N -- Yes --> OK([Show the answer])
    N -- No --> R
```

Questions, earlier answers and calculated results, including product names, are sent to Google when the AI is used. See [AI_AGENT_PLAN.md](AI_AGENT_PLAN.md).

## Data model

```mermaid
erDiagram
    users ||--o{ sessions : has
    users ||--o| stores : owns
    users ||--o{ files : uploads
    users ||--o{ decisions : saves
    users ||--o{ events : "is logged in"
    users ||--o{ ai_asks : "is counted in"
    users ||--o{ email_tokens : receives
```

A separate `login_failures` table counts wrong passwords by email.

## Features

| Area | What is included |
| :--- | :--- |
| Dashboard | Overview, Problems, What if, Decisions, Ask, Files, Settings, PDF report |
| Accounts | Sign up and sign in, delete my data or account, privacy page |
| Email | Confirmation and password reset, off until SMTP is set |
| Admin | `/admin`: users, sign-ins, AI tokens and activity log, without passwords or file contents |
| Sellers | [Guide](https://selnum.vercel.app/guide), empty file format and example store |

**Security:** passwords are stored as Argon2 hashes, the session cookie cannot be read by page scripts, the database returns each user only their own rows, and five wrong passwords block an email for 15 minutes.

## Sales file

A CSV of up to 5,000 rows and 4 MB, covering 6 to 36 months. Only `completed` and `delivered` orders count as sales.

| Column | Rule | Also recognised |
| :--- | :--- | :--- |
| `order_id` | Repeats for each product in an order | `order_no`, `invoice_id`, `txn_id` |
| `order_date` | `YYYY-MM-DD` | `sale_date`, `purchase_date`, `date` |
| `product_id` | Your own code | `sku`, `item_id`, `product_code` |
| `product_name` | Text | `item_name`, `product_title` |
| `category` | Text | `product_category`, `department` |
| `quantity` | Whole number above 0 | `qty`, `units_sold` |
| `unit_price` | 0 or more | `price`, `selling_price`, `rate` |
| `unit_cost` | 0 or more; without it profit is not shown | `cost_price`, `cost_per_unit` |
| `discount` | Percent 0-100, or a fixed amount | `discount_pct`, `discount_amount` |
| `order_status` | `completed`, `delivered`, `shipped`, `pending`, `processing`, `cancelled`, `returned`, `refunded` | `status`, `delivery_status` |

Extra columns such as `sales_channel` or `city` are kept. Unclear names such as `cost` or `total_amount` are never matched without confirmation.

**Profit means gross profit:** sales after discounts minus product cost. Delivery, advertising, payment fees and taxes are not deducted.

**Not included:** customer retention analysis, a business health score, shipping and tax rules, and approve or reject buttons on suggestions.

## Run it on your computer

Needs Python 3.10 or newer, Node.js, and a PostgreSQL 15+ database.

**1. Install**

```powershell
pip install -r requirements.txt
```

```powershell
npm install --prefix frontend
```

**2. Settings.** Put these in a `.env` file, which is never committed:

| Variable | Needed for |
| :--- | :--- |
| `DATABASE_URL`, `DATABASE_ADMIN_URL` | Accounts and storage, see [database/README.md](database/README.md) |
| `GEMINI_API_KEY` | Optional: the AI agent. `BUSINESSPULSE_ASK_AI=off` turns it off |

**3. Create the tables**

```powershell
python database/setup.py
```

**4. Start**, each in its own terminal

```powershell
python -m uvicorn backend.app:app --port 8000
```

```powershell
npm run dev --prefix frontend
```

Open http://localhost:3000.

The agents also run from the command line:

```powershell
python main.py test_datasets\noor_threads_sales.csv
```

```powershell
python agent2.py test_datasets\noor_threads_sales.csv
```

## Project structure

```text
├── data_agent/        Agent 1: column names, cleaning, validation, reports
├── business_agent/    Agent 2: KPIs, detection, root cause, what-if, recommendations, decisions
├── backend/           FastAPI: routes, sign-in, storage, plain wording, PDF, AI agent, admin
├── database/          Tables, Row Level Security and setup script
├── frontend/          Next.js website, dashboard and admin panel
├── integrations/      Gemini connection
├── tests/             Python tests
├── test_datasets/     Sample CSV files
├── app.py             Where Vercel starts the backend
└── config.py          Shared columns, statuses and limits
```

## Tests

```powershell
pip install pytest
```

```powershell
python -m pytest tests -q --ignore=tests/test_gemini_connection.py --ignore=tests/test_gemini_agent2_integration.py
```

The two ignored files call the live Gemini API. Database tests are skipped unless the `TEST_DATABASE_URL` settings are present. Website checks: `npm test`, `npm run lint` and `npm run typecheck` in `frontend/`.
