-- Tables and Row Level Security. Run by database/setup.py as the admin user; safe to run again.
-- The app signs in as selnum_app, which owns nothing and cannot bypass these rules.
-- For each request the backend sets app.user_id inside its transaction.

CREATE OR REPLACE FUNCTION app_user_id() RETURNS uuid
LANGUAGE sql STABLE
AS $$ SELECT nullif(current_setting('app.user_id', true), '')::uuid $$;

CREATE TABLE IF NOT EXISTS users (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    email text NOT NULL,
    password_hash text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS users_email ON users (lower(email));

CREATE TABLE IF NOT EXISTS sessions (
    token_hash bytea PRIMARY KEY,
    user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
    expires_at timestamptz NOT NULL
);

CREATE TABLE IF NOT EXISTS files (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id uuid NOT NULL DEFAULT app_user_id() REFERENCES users ON DELETE CASCADE,
    name text NOT NULL,
    uploaded_at timestamptz NOT NULL DEFAULT now(),
    currency text NOT NULL CHECK (currency IN ('PKR', 'USD', 'EUR', 'GBP')),
    exclude_faulty_rows boolean NOT NULL DEFAULT false,
    csv bytea NOT NULL CHECK (octet_length(csv) <= 10485760),
    check_result jsonb NOT NULL,
    report jsonb,
    UNIQUE (id, user_id)
);
CREATE INDEX IF NOT EXISTS files_of_user ON files (user_id, uploaded_at DESC);

CREATE TABLE IF NOT EXISTS stores (
    user_id uuid PRIMARY KEY DEFAULT app_user_id() REFERENCES users ON DELETE CASCADE,
    name text NOT NULL DEFAULT 'My store' CHECK (length(name) BETWEEN 1 AND 60),
    currency text NOT NULL DEFAULT 'PKR' CHECK (currency IN ('PKR', 'USD', 'EUR', 'GBP')),
    current_file uuid,
    -- The current file must be one of the same user's files.
    FOREIGN KEY (current_file, user_id) REFERENCES files (id, user_id) ON DELETE SET NULL (current_file)
);

CREATE TABLE IF NOT EXISTS decisions (
    user_id uuid NOT NULL DEFAULT app_user_id() REFERENCES users ON DELETE CASCADE,
    id text NOT NULL,
    data jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, id)
);

-- Row Level Security: a signed-in user reaches only their own rows.
ALTER TABLE users ENABLE ROW LEVEL SECURITY;
ALTER TABLE sessions ENABLE ROW LEVEL SECURITY;
ALTER TABLE files ENABLE ROW LEVEL SECURITY;
ALTER TABLE files FORCE ROW LEVEL SECURITY;
ALTER TABLE stores ENABLE ROW LEVEL SECURITY;
ALTER TABLE stores FORCE ROW LEVEL SECURITY;
ALTER TABLE decisions ENABLE ROW LEVEL SECURITY;
ALTER TABLE decisions FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS own_rows ON files;
CREATE POLICY own_rows ON files USING (user_id = app_user_id()) WITH CHECK (user_id = app_user_id());
DROP POLICY IF EXISTS own_rows ON stores;
CREATE POLICY own_rows ON stores USING (user_id = app_user_id()) WITH CHECK (user_id = app_user_id());
DROP POLICY IF EXISTS own_rows ON decisions;
CREATE POLICY own_rows ON decisions USING (user_id = app_user_id()) WITH CHECK (user_id = app_user_id());

-- users and sessions have no policy and no grant: the app reaches them only through these.
CREATE OR REPLACE FUNCTION register_user(new_email text, new_hash text) RETURNS uuid
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp
AS $$
DECLARE new_id uuid;
BEGIN
    INSERT INTO users (email, password_hash) VALUES (new_email, new_hash) RETURNING id INTO new_id;
    PERFORM set_config('app.user_id', new_id::text, true);
    INSERT INTO stores (user_id) VALUES (new_id);
    RETURN new_id;
END $$;

CREATE OR REPLACE FUNCTION find_login(wanted text) RETURNS TABLE (id uuid, password_hash text)
LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp
AS $$ SELECT u.id, u.password_hash FROM users u WHERE lower(u.email) = lower(wanted) $$;

CREATE OR REPLACE FUNCTION start_session(who uuid, hashed bytea, until timestamptz) RETURNS void
LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp
AS $$ INSERT INTO sessions (token_hash, user_id, expires_at) VALUES (hashed, who, until) $$;

CREATE OR REPLACE FUNCTION session_owner(hashed bytea) RETURNS uuid
LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp
AS $$ SELECT user_id FROM sessions WHERE token_hash = hashed AND expires_at > now() $$;

CREATE OR REPLACE FUNCTION end_session(hashed bytea) RETURNS void
LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp
AS $$ DELETE FROM sessions WHERE token_hash = hashed $$;

-- Email checks, password reset, idle sessions and wrong-password counting.
-- Accounts made before email checks existed count as checked.
DO $$ BEGIN
    IF NOT EXISTS (SELECT 1 FROM information_schema.columns
                   WHERE table_schema = 'public' AND table_name = 'users' AND column_name = 'verified_at') THEN
        ALTER TABLE users ADD COLUMN verified_at timestamptz;
        UPDATE users SET verified_at = now();
    END IF;
END $$;
ALTER TABLE sessions ADD COLUMN IF NOT EXISTS last_seen timestamptz NOT NULL DEFAULT now();

CREATE TABLE IF NOT EXISTS email_tokens (
    token_hash bytea PRIMARY KEY,
    user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
    purpose text NOT NULL CHECK (purpose IN ('verify', 'reset')),
    created_at timestamptz NOT NULL DEFAULT now(),
    expires_at timestamptz NOT NULL
);
CREATE TABLE IF NOT EXISTS login_failures (
    email text NOT NULL,
    failed_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS login_failures_email ON login_failures (email, failed_at);
ALTER TABLE email_tokens ENABLE ROW LEVEL SECURITY;
ALTER TABLE login_failures ENABLE ROW LEVEL SECURITY;

-- A session ends at its expiry date, or after one day without use.
CREATE OR REPLACE FUNCTION session_owner(hashed bytea) RETURNS uuid
LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp
AS $$ UPDATE sessions SET last_seen = now()
      WHERE token_hash = hashed AND expires_at > now() AND last_seen > now() - interval '1 day'
      RETURNING user_id $$;

CREATE OR REPLACE FUNCTION is_verified(who uuid) RETURNS boolean
LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp
AS $$ SELECT verified_at IS NOT NULL FROM users WHERE id = who $$;

-- False when a link of this kind was made for the user in the last two minutes.
CREATE OR REPLACE FUNCTION create_email_token(who uuid, kind text, hashed bytea, until timestamptz)
RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp
AS $$
BEGIN
    IF EXISTS (SELECT 1 FROM email_tokens
               WHERE user_id = who AND purpose = kind AND created_at > now() - interval '2 minutes') THEN
        RETURN false;
    END IF;
    DELETE FROM email_tokens WHERE user_id = who AND purpose = kind;
    INSERT INTO email_tokens (token_hash, user_id, purpose, expires_at) VALUES (hashed, who, kind, until);
    RETURN true;
END $$;

-- A link works once. NULL when it is unknown, used or out of date.
CREATE OR REPLACE FUNCTION use_verify_token(hashed bytea) RETURNS uuid
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp
AS $$
DECLARE who uuid;
BEGIN
    DELETE FROM email_tokens WHERE token_hash = hashed AND purpose = 'verify' AND expires_at > now()
        RETURNING user_id INTO who;
    UPDATE users SET verified_at = now() WHERE id = who;
    RETURN who;
END $$;

-- A new password signs the user out everywhere. The link also proves the email is theirs.
CREATE OR REPLACE FUNCTION use_reset_token(hashed bytea, new_hash text) RETURNS uuid
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp
AS $$
DECLARE who uuid;
BEGIN
    DELETE FROM email_tokens WHERE token_hash = hashed AND purpose = 'reset' AND expires_at > now()
        RETURNING user_id INTO who;
    IF who IS NOT NULL THEN
        UPDATE users SET password_hash = new_hash, verified_at = coalesce(verified_at, now()) WHERE id = who;
        DELETE FROM sessions WHERE user_id = who;
        DELETE FROM login_failures WHERE email = (SELECT lower(email) FROM users WHERE id = who);
    END IF;
    RETURN who;
END $$;

-- Wrong passwords in the last 15 minutes. Kept here so a server restart does not forget them.
CREATE OR REPLACE FUNCTION recent_failures(wanted text) RETURNS bigint
LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp
AS $$ SELECT count(*) FROM login_failures
      WHERE email = lower(wanted) AND failed_at > now() - interval '15 minutes' $$;

CREATE OR REPLACE FUNCTION record_failure(wanted text) RETURNS void
LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp
AS $$ DELETE FROM login_failures WHERE failed_at < now() - interval '1 day';
      INSERT INTO login_failures (email) VALUES (lower(wanted)) $$;

CREATE OR REPLACE FUNCTION clear_failures(wanted text) RETURNS void
LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp
AS $$ DELETE FROM login_failures WHERE email = lower(wanted) $$;

-- Removes the signed-in user. Their sessions, files, store and decisions go with them.
CREATE OR REPLACE FUNCTION delete_own_account() RETURNS void
LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp
AS $$ DELETE FROM users WHERE id = app_user_id() $$;

-- The signed-in user's own password hash, to confirm a deletion.
CREATE OR REPLACE FUNCTION own_password_hash() RETURNS text
LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp
AS $$ SELECT password_hash FROM users WHERE id = app_user_id() $$;

-- Administrators are marked by hand in the database; the app has no way to change this column.
ALTER TABLE users ADD COLUMN IF NOT EXISTS is_admin boolean NOT NULL DEFAULT false;

CREATE OR REPLACE FUNCTION is_admin() RETURNS boolean
LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp
AS $$ SELECT coalesce((SELECT u.is_admin FROM users u WHERE u.id = app_user_id()), false) $$;

-- What an administrator may see: no passwords, file contents or sales figures. Empty for others.
CREATE OR REPLACE FUNCTION admin_users()
RETURNS TABLE (id uuid, email text, joined timestamptz, confirmed boolean, decisions bigint)
LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp
AS $$ SELECT u.id, u.email, u.created_at, u.verified_at IS NOT NULL,
             (SELECT count(*) FROM decisions d WHERE d.user_id = u.id)
      FROM users u WHERE is_admin() ORDER BY u.created_at DESC $$;

CREATE OR REPLACE FUNCTION admin_files()
RETURNS TABLE (user_id uuid, name text, uploaded_at timestamptz)
LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp
AS $$ SELECT f.user_id, f.name, f.uploaded_at FROM files f WHERE is_admin() ORDER BY f.uploaded_at DESC $$;

-- Activity log: sign-ins, actions, errors and AI tokens. No question text, file contents or passwords.
-- session_id groups what happened during one sign-in; it is not the secret token.
ALTER TABLE sessions ADD COLUMN IF NOT EXISTS id uuid NOT NULL DEFAULT gen_random_uuid();

CREATE TABLE IF NOT EXISTS events (
    id bigserial PRIMARY KEY,
    at timestamptz NOT NULL DEFAULT now(),
    user_id uuid REFERENCES users ON DELETE CASCADE,
    session_id uuid,
    kind text NOT NULL,
    detail text NOT NULL DEFAULT '',
    input_tokens integer NOT NULL DEFAULT 0,
    output_tokens integer NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS events_at ON events (at DESC);
CREATE INDEX IF NOT EXISTS events_user ON events (user_id, at DESC);
ALTER TABLE events ENABLE ROW LEVEL SECURITY;

-- Adds one line, for the session of the given token hash. Lines older than 90 days are removed.
CREATE OR REPLACE FUNCTION log_event(who uuid, hashed bytea, what text, note text, tokens_in integer, tokens_out integer)
RETURNS void
LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp
AS $$ DELETE FROM events WHERE at < now() - interval '90 days';
      INSERT INTO events (user_id, session_id, kind, detail, input_tokens, output_tokens)
      VALUES (who, (SELECT id FROM sessions WHERE token_hash = hashed), what, left(note, 200),
              tokens_in, tokens_out) $$;

-- The rest is for administrators only: empty for anyone else.
CREATE OR REPLACE FUNCTION admin_events(kinds text[], newest integer)
RETURNS TABLE (at timestamptz, email text, kind text, detail text, input_tokens integer, output_tokens integer,
               login_tokens bigint)
LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp
AS $$ SELECT e.at, u.email, e.kind, e.detail, e.input_tokens, e.output_tokens,
             (SELECT coalesce(sum(t.input_tokens + t.output_tokens), 0) FROM events t
              WHERE t.session_id = e.session_id)
      FROM events e LEFT JOIN users u ON u.id = e.user_id
      WHERE is_admin() AND (kinds IS NULL OR e.kind = ANY (kinds))
      ORDER BY e.at DESC, e.id DESC LIMIT newest $$;

CREATE OR REPLACE FUNCTION admin_usage()
RETURNS TABLE (user_id uuid, sign_ins bigint, last_sign_in timestamptz, questions bigint,
               input_tokens bigint, output_tokens bigint)
LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp
AS $$ SELECT e.user_id,
             count(*) FILTER (WHERE e.kind = 'sign_in'),
             max(e.at) FILTER (WHERE e.kind = 'sign_in'),
             count(*) FILTER (WHERE e.kind = 'ask'),
             coalesce(sum(e.input_tokens), 0), coalesce(sum(e.output_tokens), 0)
      FROM events e WHERE is_admin() AND e.user_id IS NOT NULL GROUP BY e.user_id $$;

CREATE OR REPLACE FUNCTION admin_failed_sign_ins(days integer) RETURNS bigint
LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp
AS $$ SELECT count(*) FROM events
      WHERE is_admin() AND kind = 'sign_in_failed' AND at > now() - make_interval(days => days) $$;

-- AI questions of the last hour, so that one user cannot use up the quota.
CREATE TABLE IF NOT EXISTS ai_asks (
    user_id uuid NOT NULL DEFAULT app_user_id() REFERENCES users ON DELETE CASCADE,
    asked_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ai_asks_of_user ON ai_asks (user_id, asked_at);
ALTER TABLE ai_asks ENABLE ROW LEVEL SECURITY;
ALTER TABLE ai_asks FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS own_rows ON ai_asks;
CREATE POLICY own_rows ON ai_asks USING (user_id = app_user_id()) WITH CHECK (user_id = app_user_id());

-- Only the app may call them.
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM PUBLIC, selnum_app;
REVOKE ALL ON FUNCTION register_user(text, text), find_login(text), start_session(uuid, bytea, timestamptz),
    session_owner(bytea), end_session(bytea) FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO selnum_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON files, stores, decisions TO selnum_app;
GRANT EXECUTE ON FUNCTION register_user(text, text), find_login(text), start_session(uuid, bytea, timestamptz),
    session_owner(bytea), end_session(bytea) TO selnum_app;
REVOKE ALL ON FUNCTION is_verified(uuid), create_email_token(uuid, text, bytea, timestamptz),
    use_verify_token(bytea), use_reset_token(bytea, text), recent_failures(text), record_failure(text),
    clear_failures(text), delete_own_account(), own_password_hash() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION is_verified(uuid), create_email_token(uuid, text, bytea, timestamptz),
    use_verify_token(bytea), use_reset_token(bytea, text), recent_failures(text), record_failure(text),
    clear_failures(text), delete_own_account(), own_password_hash() TO selnum_app;
REVOKE ALL ON FUNCTION is_admin(), admin_users(), admin_files() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION is_admin(), admin_users(), admin_files() TO selnum_app;
REVOKE ALL ON FUNCTION log_event(uuid, bytea, text, text, integer, integer), admin_events(text[], integer),
    admin_usage(), admin_failed_sign_ins(integer) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION log_event(uuid, bytea, text, text, integer, integer), admin_events(text[], integer),
    admin_usage(), admin_failed_sign_ins(integer) TO selnum_app;
GRANT SELECT, INSERT, DELETE ON ai_asks TO selnum_app;
