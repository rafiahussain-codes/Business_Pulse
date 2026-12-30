# Login and database with Supabase (plan, nothing built yet)

## Design

```
Browser (Next.js)  -- sign in -->  Supabase Auth
Browser            -- request + user's token -->  FastAPI
FastAPI            -- same token + publishable key -->  Supabase database and Storage
                                                        (Row Level Security applies)
```

- **Authentication:** email and password. FastAPI checks each token's signature, expiry and
  issuer against the project's public keys.
- **Authorization:** Row Level Security (RLS). The database itself only returns the signed-in
  user's rows and files. There is one role: the owner.
- **No `service_role` or secret key anywhere.** The app only needs the publishable key.
- The agents and all calculations stay as they are.

## Data

| Place | Holds | Rule |
| :--- | :--- | :--- |
| `stores` table | store name, currency, current file; one per user | `user_id` is the signed-in user |
| `files` table | file name, date, options, check result, report | same |
| `decisions` table | one saved decision per row | same |
| `sales-files` bucket (private) | `<user_id>/<file_id>/sales.csv` | first folder is the user's id |

RLS is on for every table, with policies for read, add, change and delete. Visitors who are not
signed in get nothing. Cleaned files are rebuilt from the original in a temporary folder when
needed, so the server needs no permanent disk.

## Keys (environment variables only)

| File | Variable |
| :--- | :--- |
| `.env` (backend) | `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY` |
| `frontend/.env.local` | `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY` |

Both files are ignored by git. The publishable key is meant to be seen by the browser; RLS is
what protects the data.

## Steps (each one is tested before the next)

| Step | Work | Test |
| :--- | :--- | :--- |
| 0 | You create the Supabase project and put the two values in the env files | Project answers |
| 1 | `supabase/schema.sql`: tables, bucket, RLS. You run it in the SQL Editor | With two test users: A cannot read, change or delete B's rows or files; a visitor gets nothing |
| 2 | `backend/auth.py`: check the token; replace the `X-Workspace-Id` header | No, expired, forged and wrong-project tokens get 401 |
| 3 | `backend/storage.py`: keep files, results and decisions in Supabase | Existing route tests pass with a stand-in; the two-user test passes against Supabase |
| 4 | Website: sign up, sign in, sign out; dashboard only when signed in | In the browser with two accounts |
| 5 | Store name and currency in the database; AI question limit per user; README | All tests, typecheck, lint |

Without the Supabase settings the backend refuses data requests; it never runs open. Automated
tests use a stand-in store.

## Not included

Password reset, Google sign-in, more than one store per account, moving old browser data,
and deployment.
