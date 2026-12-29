-- Create least-privilege runtime and purge roles for BriefReady.
-- Idempotent for local dev / CI bootstrap.
-- In production (Neon), create these roles via Neon SQL editor with strong random passwords.

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'briefready_app') THEN
    CREATE ROLE briefready_app LOGIN PASSWORD 'briefready_app_dev' NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'briefready_purge') THEN
    CREATE ROLE briefready_purge LOGIN PASSWORD 'briefready_purge_dev' NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;
  END IF;
END
$$;
