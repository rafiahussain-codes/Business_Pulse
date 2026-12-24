# BusinessPulse frontend

The BusinessPulse website and dashboard. Next.js (App Router), TypeScript and Tailwind CSS.

```powershell
npm install
npm run dev
```

Open http://localhost:3000. The dashboard is at `/dashboard`.

The dashboard needs the results service. Start it from the project folder in another terminal:

```powershell
python -m uvicorn backend.app:app --port 8000
```

Requests to `/api` are passed to `http://127.0.0.1:8000`. Set `BUSINESSPULSE_API_URL` to use another address.

| Command | What it does |
| :--- | :--- |
| `npm test` | Unit tests for the CSV check, demo, calculations and API calls |
| `npm run lint` | ESLint |
| `npm run typecheck` | TypeScript |
| `npm run build` | Production build |

```text
src/
├── app/                  # Routes, layout, theme colours (globals.css)
├── app/dashboard/        # Dashboard routes
├── components/dashboard/ # Dashboard pages and the report they share
├── components/ui/        # Shared: buttons, container, accordion
├── components/website/   # Public website sections; demo/ is the dashboard demo
├── content/              # Website text
├── data/                 # Sample figures, written by scripts/export_sample_data.py
└── lib/                  # API calls, report types, CSV check, formatting
tests/
```

`src/data/sample-store.json` is generated. Do not edit it by hand; run `python scripts/export_sample_data.py` from the project folder.
