# Putting Selnum online

| Part | Where |
| :--- | :--- |
| Website (`frontend/`) | Vercel project 1 |
| Backend (FastAPI and the agents) | Vercel project 2, Singapore |
| Database | Neon, Singapore |

Both deploy from the `main` branch. Type keys only into Vercel, never into a file in the
repository.

## Before you start

- The database tables are up to date: `python database/setup.py` has been run for the live database.
- Have these ready from your `.env`: `DATABASE_URL` (the `selnum_app` user, **not** the admin
  address) and `GEMINI_API_KEY`. In Neon, the address with **Connection pooling** on suits Vercel.

## 1. Backend

1. Sign in at https://vercel.com with GitHub, then **Add New**, **Project**, this repository.
2. Name it `selnum-api`. Leave **Root Directory** as the main folder.
3. Add the environment variables `DATABASE_URL` and `GEMINI_API_KEY`.
4. Deploy, then open `https://YOUR-BACKEND.vercel.app/api/health`. It should show
   `{"status":"ok"}`.

`app.py`, `vercel.json` and `.python-version` hold the settings.

## 2. Website

1. **Add New**, **Project**, the same repository again.
2. Set **Root Directory** to `frontend`.
3. Add `BUSINESSPULSE_API_URL` with the backend's address (the production one, from step 1).
4. Deploy. If the address changes, deploy again: it is read when the site is built.

## 3. Finish

In the backend project, add `BUSINESSPULSE_APP_URL` with the website's address and deploy it again.

## 4. Test the live site

1. Sign up, then upload `test_datasets/noor_threads_sales.csv`.
2. Open Overview, Problems, What if and Decisions, and download the PDF.
3. Ask one simple question and one in your own words.
4. Sign out and sign in again.

## Limits

- A file can be at most 4 MB (Vercel refuses larger requests).
- The first request after a quiet time is slower.
- Vercel's free plan is for non-commercial use.
- Email stays off unless the `SMTP_` settings are added; this has not been tried on Vercel.
- There is no limit on new sign-ups yet. Add one before sharing the link widely.

`render.yaml` is kept in case the backend moves to Render.
