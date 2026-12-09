-- =============================================================================
-- 002 — RLS LOCKDOWN  (URGENT containment; requires approval to apply)
--
-- PRECONDITION (or production goes down): every backend that talks to this
-- database — including the still-running Render service(s) — must already use the
-- server-side secret / service_role key, NOT the anon key.
--   * Render (old code): set env SUPABASE_KEY = the LEGACY service_role JWT (eyJ...).
--     Old unpinned supabase-py builds may reject the newer sb_secret_ format.
--   * Vercel (new code): SUPABASE_SERVICE_ROLE_KEY = an sb_secret_ key.
-- Verify with a test account that unlock still works on every live backend, THEN run this.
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

-- Storage bucket lockdown is in 002b_storage_lockdown.sql (separate transaction, so a
-- storage permission problem can never roll back this table lockdown).

COMMIT;

-- Post-check (expect: rls_enabled = true everywhere, zero policies, zero anon grants):
--   re-run sections 1-4 of 000_readonly_exposure_check.sql
