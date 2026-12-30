# Database (PostgreSQL 15 or newer)

The plan is in `POSTGRES_PLAN.md`. Steps 1 to 4 are built: the tables, sign-up, sign-in and
sign-out at `/api/auth/`, and files, results and decisions kept per user. The website has sign-up,
sign-in and sign-out.

The session cookie is only sent over a secure address (`localhost` counts in Chrome, Edge and
Firefox). `BUSINESSPULSE_COOKIE_SECURE=off` allows plain http, for local testing only.

## Set up

1. Install PostgreSQL, or create a hosted database.
2. Create an empty database, for example `selnum`, and a second one for tests,
   `selnum_test`.
3. Add these lines to `.env`, with your own passwords. Use letters and digits, or
   percent-encode other characters.

```text
DATABASE_ADMIN_URL=postgresql://postgres:ADMIN_PASSWORD@localhost:5432/selnum
DATABASE_URL=postgresql://selnum_app:APP_PASSWORD@localhost:5432/selnum
TEST_DATABASE_ADMIN_URL=postgresql://postgres:ADMIN_PASSWORD@localhost:5432/selnum_test
TEST_DATABASE_URL=postgresql://selnum_app:APP_PASSWORD@localhost:5432/selnum_test
```

Use the same `APP_PASSWORD` in both app lines: the two databases share the app user.

4. Install the driver and create the tables:

```powershell
pip install -r requirements.txt
```

```powershell
python database/setup.py
```

## Test the security rules

```powershell
python -m pytest tests/test_database_security.py tests/test_auth.py tests/test_database_storage.py -q
```

It uses the test database only, and is skipped when the `TEST_` lines are missing.

## What Row Level Security protects against here

The backend tells the database who is signed in. So the rules stop a mistake in a query from
showing another user's rows. They do not stop someone who has stolen `DATABASE_URL`: keep it
secret.

## Email: confirming accounts and resetting passwords

Both stay off until email is set up: new accounts work at once, and "Forgot password" says it is
not set up. Add to `.env`:

```text
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_USER=your-address@gmail.com
SMTP_PASSWORD=an app password from your email provider, not your normal password
SMTP_FROM=your-address@gmail.com
BUSINESSPULSE_APP_URL=http://localhost:3000
```

For trying it on your own computer only, `BUSINESSPULSE_EMAIL=console` writes the message and its
link into the backend log instead of sending it.

Once email is on, a new account must open the confirmation link before signing in. Accounts made
earlier count as confirmed.

## Sessions and wrong passwords

A sign-in ends after 7 days, or after one day without use. Five wrong passwords for an email block
it for 15 minutes. The count is kept in the database.

## After changing `schema.sql`

Run `python database/setup.py` again. It keeps the existing data.

## Administrators

`/admin` shows accounts, file names and dates, sign-in history, AI tokens per question and per login,
and an activity log kept for 90 days. It never shows passwords, question text, file contents or sales
figures. Only the database owner can make someone an
administrator, for example in Neon's SQL Editor:

```sql
UPDATE users SET is_admin = true WHERE email = 'you@example.com';
```
