# Login and database with plain PostgreSQL (plan, nothing built yet)

This replaces `SUPABASE_PLAN.md`: PostgreSQL only, with our own login.

## Design

```
Browser (Next.js)  -- session cookie -->  FastAPI  -->  PostgreSQL (Row Level Security)
```

- **Authentication:** email and password, built into FastAPI. Passwords are stored only as
  Argon2 hashes. Signing in sets a random session in an HttpOnly, SameSite cookie. Signing out
  deletes the session. Repeated wrong passwords are slowed down.
- **Authorization:** Row Level Security. For each request the backend tells the database who is
  signed in, inside one transaction, and the database returns only that user's rows.
- **Two database users:** the app's user cannot bypass RLS and owns no tables. The admin user is
  used only to set up the tables, never for a request.
- The agents and all calculations stay as they are.

## Data

| Table | Holds | Who can see a row |
| :--- | :--- | :--- |
| `users` | email, password hash | only reached through sign-up and sign-in functions |
| `sessions` | hashed session token, expiry | same |
| `stores` | store name, currency, current file; one per user | that user |
| `files` | CSV content, name, date, options, check result, report | that user |
| `decisions` | one saved decision per row | that user |

CSV files (at most 10 MB each) are kept in the database, so no file service or permanent disk
is needed.

## Keys (backend `.env` only, ignored by git)

| Variable | Used for |
| :--- | :--- |
| `DATABASE_URL` | every request (limited user) |
| `DATABASE_ADMIN_URL` | setting up tables only |

The website holds no keys.

## Steps (each one is tested before the next)

| Step | Work | Test |
| :--- | :--- | :--- |
| 0 | You install PostgreSQL, or create a hosted database, and fill `.env` | The backend connects |
| 1 | `database/schema.sql`: tables, app user, RLS | With two users: A cannot read, change or delete B's rows; no user gets nothing |
| 2 | Sign-up, sign-in, sign-out and sessions in the backend | Wrong password, expired and made-up sessions are refused |
| 3 | `backend/storage.py` keeps files, results and decisions in PostgreSQL | Existing route tests pass, plus two-user tests through the API |
| 4 | Website: sign up, sign in, sign out; dashboard only when signed in | In the browser with two accounts |
| 5 | Store name and currency in the database; AI question limit per user; README | All tests, typecheck, lint |

Without `DATABASE_URL` the backend refuses data requests; it never runs open.

## Compared with the Supabase plan

We build and look after login ourselves. **Password reset and email checking are not included**,
because they need an email service.

## Not included

Password reset, email checking, Google sign-in, more than one store per account, moving old
browser data, and deployment.
