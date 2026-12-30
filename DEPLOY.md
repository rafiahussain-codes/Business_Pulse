# Putting Selnum online

| Part | Where |
| :--- | :--- |
| Website (`frontend/`) | Vercel |
| Backend (FastAPI and the agents) | Render, Singapore |
| Database | Neon, Singapore |

Both deploy from the `main` branch. Type keys only into Render and Vercel, never into a file in
the repository.

## Before you start

- The database tables exist: `python database/setup.py` has been run for the live database.
- Have these ready from your `.env`: `DATABASE_URL` (the `selnum_app` user, **not** the admin
  address) and `GEMINI_API_KEY`. Use a long database password.

## 1. Backend on Render

1. Sign in at https://render.com with GitHub.
2. **New**, then **Blueprint**, and choose this repository. Render reads `render.yaml`.
3. Enter `DATABASE_URL` and `GEMINI_API_KEY`. Leave `BUSINESSPULSE_APP_URL` empty for now.
4. Deploy. When it is live, open `https://YOUR-SERVICE.onrender.com/api/health`. It should show
   `{"status":"ok"}`.

## 2. Website on Vercel

1. Sign in at https://vercel.com with GitHub, then **Add New**, **Project**, this repository.
2. Set **Root Directory** to `frontend`.
3. Add the environment variable `BUSINESSPULSE_API_URL` with your Render address.
4. Deploy. If you change the address later, deploy again: it is read when the site is built.

## 3. Finish

In Render, set `BUSINESSPULSE_APP_URL` to your Vercel address and save.

## 4. Test the live site

1. Sign up, then upload `test_datasets/noor_threads_sales.csv`.
2. Open Overview, Problems, What if and Decisions, and download the PDF.
3. Ask one simple question and one in your own words.
4. Sign out and sign in again.
5. Try a CSV file of several MB. This has not been tested through Vercel.

To make your live account an administrator, see `database/README.md`. If you signed up with the
same database on your computer, that account already works online.

## Limits of the free plans

- Render sleeps after 15 minutes without visitors; the next visit takes about a minute.
- Render's free plan blocks SMTP, so confirmation and password-reset emails cannot be sent. Leave
  the `SMTP_` settings unset.
- Vercel's free plan is for non-commercial use.
- There is no limit on new sign-ups yet. Add one before sharing the link widely.
