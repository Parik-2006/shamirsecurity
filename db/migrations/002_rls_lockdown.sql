-- =============================================================================
-- 002 — RLS LOCKDOWN  (URGENT containment; requires approval to apply)
--
-- PRECONDITION: NO vulnerable backend may be running against this database.
--   * Every ShamirSecurity Render service (backend AND static frontend) is SUSPENDED
--     first (docs/CONTAINMENT.md). The legacy Render code is NEVER given the
--     service-role key: it would turn its unauthenticated endpoints into a
--     privileged path to the data.
--   * After this file, only the patched backend (Vercel, SUPABASE_SERVICE_ROLE_KEY =
--     an sb_secret_ key) can reach the data. Until it is live the site is down — that
--     downtime is the accepted cost of containment.
--   * Do NOT un-suspend Render after this: with the anon key it can no longer read
--     anything (broken app), and it must never get the service-role key.
--
-- Effect: anon/authenticated can no longer read or write any app table or the
-- vault_shares bucket. The service role bypasses RLS, so the backend is unaffected.
-- Rollback: 002_rls_lockdown_rollback.sql (re-opens the vulnerability — emergency only).
-- =============================================================================
BEGIN;

-- 1. Drop every existing policy on the app tables (including any that are not in
--    the repo, e.g. on pending_registrations).
DO $$
DECLARE r RECORD;
BEGIN
  FOR r IN
    SELECT schemaname, tablename, policyname FROM pg_policies
    WHERE schemaname = 'public'
      AND tablename IN ('shares', 'pending_registrations', 'totp_secrets', 'recovery_sessions',
                        'vault_accounts', 'sv_rate_limits')
  LOOP
    EXECUTE format('DROP POLICY %I ON %I.%I', r.policyname, r.schemaname, r.tablename);
  END LOOP;
END $$;

-- 2. RLS on, with no policies = deny all for anon/authenticated.
ALTER TABLE public.shares                ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.pending_registrations ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.totp_secrets          ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.recovery_sessions     ENABLE ROW LEVEL SECURITY;

-- 3. Defence in depth: remove table privileges from the public API roles.
REVOKE ALL ON public.shares, public.pending_registrations, public.totp_secrets,
              public.recovery_sessions FROM anon, authenticated;
DO $$ BEGIN
  EXECUTE 'REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM anon, authenticated';
END $$;

-- 4. The backend's server key keeps explicit access (do not rely on defaults).
GRANT SELECT, INSERT, UPDATE, DELETE ON public.shares, public.pending_registrations,
      public.totp_secrets, public.recovery_sessions TO service_role;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO service_role;

-- 5. Functions in public are not callable by the API roles (covers 001's functions
--    whether 001 runs before or after this file).
DO $$
DECLARE f RECORD;
BEGIN
  FOR f IN SELECT p.oid::regprocedure AS sig FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
           WHERE n.nspname = 'public' AND p.proname IN ('sv_rate_limit_hit', 'sv_rotate_vault')
  LOOP
    EXECUTE format('REVOKE ALL ON FUNCTION %s FROM PUBLIC, anon, authenticated', f.sig);
  END LOOP;
END $$;

-- Storage bucket lockdown is in 002b_storage_lockdown.sql (separate transaction, so a
-- storage permission problem can never roll back this table lockdown).

COMMIT;

-- Post-check (expect: rls_enabled = true everywhere, zero policies, zero anon grants):
--   re-run sections 1-4 of 000_readonly_exposure_check.sql
