-- =============================================================================
-- LOCAL / STAGING STUB of the ShamirSecurity Supabase schema — NOT for production.
--
-- Reproduces the PRE-FIX state so migrations 001-003 can be tested on a throwaway
-- Postgres (backend/tests/test_migrations_pg.py) and used to bootstrap an isolated
-- staging project.
--   * roles anon / authenticated / service_role (BYPASSRLS) and Supabase's DEFAULT
--     PRIVILEGES (new public tables/functions are granted to the API roles — that is
--     why the REVOKEs in 001/002 matter);
--   * a minimal storage schema (buckets, objects);
--   * the legacy tables with the old permissive policies (supabase_migration.sql).
-- The shares / pending_registrations DDL is RECONSTRUCTED from the old code (it was
-- never in the repo): confirm it against Query A ("columns") of 000 before relying on it.
-- =============================================================================
DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN CREATE ROLE anon NOLOGIN; END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN CREATE ROLE authenticated NOLOGIN; END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN CREATE ROLE service_role NOLOGIN BYPASSRLS; END IF;
END $$;

GRANT USAGE ON SCHEMA public TO anon, authenticated, service_role;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON TABLES    TO anon, authenticated, service_role;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON SEQUENCES TO anon, authenticated, service_role;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON FUNCTIONS TO anon, authenticated, service_role;

CREATE SCHEMA IF NOT EXISTS storage;
GRANT USAGE ON SCHEMA storage TO anon, authenticated, service_role;
CREATE TABLE IF NOT EXISTS storage.buckets (id TEXT PRIMARY KEY, name TEXT, public BOOLEAN DEFAULT FALSE);
CREATE TABLE IF NOT EXISTS storage.objects (id BIGSERIAL PRIMARY KEY, bucket_id TEXT REFERENCES storage.buckets(id), name TEXT);
ALTER TABLE storage.objects ENABLE ROW LEVEL SECURITY;
GRANT ALL ON storage.buckets, storage.objects TO anon, authenticated, service_role;
INSERT INTO storage.buckets (id, name, public) VALUES ('vault_shares', 'vault_shares', TRUE) ON CONFLICT DO NOTHING;

-- Legacy tables (reconstructed)
CREATE TABLE IF NOT EXISTS public.shares (
    id                 BIGSERIAL PRIMARY KEY,
    username           TEXT NOT NULL,
    share_data         TEXT,
    service_name       TEXT,
    service_username   TEXT,
    encrypted_password TEXT,
    created_at         TIMESTAMPTZ DEFAULT NOW()
);
CREATE TABLE IF NOT EXISTS public.pending_registrations (
    id          BIGSERIAL PRIMARY KEY,
    reg_id      TEXT UNIQUE,
    username    TEXT,
    share1      TEXT,
    golden_key  TEXT,
    local_share TEXT,
    completed   BOOLEAN DEFAULT FALSE,
    created_at  DOUBLE PRECISION DEFAULT EXTRACT(EPOCH FROM NOW())
);
-- From supabase_migration.sql
CREATE TABLE IF NOT EXISTS public.totp_secrets (
    id          BIGSERIAL PRIMARY KEY,
    username    TEXT NOT NULL UNIQUE,
    secret      TEXT NOT NULL,
    created_at  DOUBLE PRECISION NOT NULL DEFAULT EXTRACT(EPOCH FROM NOW())
);
CREATE TABLE IF NOT EXISTS public.recovery_sessions (
    id          BIGSERIAL PRIMARY KEY,
    recovery_id TEXT NOT NULL UNIQUE,
    username    TEXT NOT NULL,
    created_at  DOUBLE PRECISION NOT NULL DEFAULT EXTRACT(EPOCH FROM NOW()),
    oauth_done  BOOLEAN NOT NULL DEFAULT FALSE,
    totp_done   BOOLEAN NOT NULL DEFAULT FALSE,
    completed   BOOLEAN NOT NULL DEFAULT FALSE,
    code_verifier TEXT,
    share1_temp TEXT
);
ALTER TABLE public.pending_registrations ADD COLUMN IF NOT EXISTS code_verifier TEXT;

-- The vulnerable policies (state before containment)
ALTER TABLE public.shares                ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.totp_secrets          ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.recovery_sessions     ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS "Allow all for anon" ON public.shares;
CREATE POLICY "Allow all for anon" ON public.shares FOR ALL TO anon USING (true) WITH CHECK (true);
DROP POLICY IF EXISTS "totp_secrets_all" ON public.totp_secrets;
CREATE POLICY "totp_secrets_all" ON public.totp_secrets FOR ALL USING (true) WITH CHECK (true);
DROP POLICY IF EXISTS "recovery_sessions_all" ON public.recovery_sessions;
CREATE POLICY "recovery_sessions_all" ON public.recovery_sessions FOR ALL USING (true) WITH CHECK (true);
-- pending_registrations: RLS state unknown in production; modelled as RLS off (worst case)
DROP POLICY IF EXISTS "Allow Select for Vault Shares" ON storage.objects;
DROP POLICY IF EXISTS "Allow Insert for Vault Shares" ON storage.objects;
DROP POLICY IF EXISTS "Allow Update for Vault Shares" ON storage.objects;
CREATE POLICY "Allow Select for Vault Shares" ON storage.objects FOR SELECT TO anon USING (bucket_id = 'vault_shares');
CREATE POLICY "Allow Insert for Vault Shares" ON storage.objects FOR INSERT TO anon WITH CHECK (bucket_id = 'vault_shares');
CREATE POLICY "Allow Update for Vault Shares" ON storage.objects FOR UPDATE TO anon USING (bucket_id = 'vault_shares');
