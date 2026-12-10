-- Rollback for 002_rls_lockdown.sql — EMERGENCY ONLY.
-- This RE-OPENS the critical anonymous-access vulnerability (finding S1): anyone with
-- the public anon key can again read every share and secret. There is NO legitimate
-- backend that needs it (Render must stay suspended; Vercel uses the server key).
-- Re-runnable: each policy is dropped before it is recreated.
BEGIN;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.shares, public.pending_registrations,
      public.totp_secrets, public.recovery_sessions TO anon;
DROP POLICY IF EXISTS "Allow all for anon"    ON public.shares;
DROP POLICY IF EXISTS "totp_secrets_all"      ON public.totp_secrets;
DROP POLICY IF EXISTS "recovery_sessions_all" ON public.recovery_sessions;
CREATE POLICY "Allow all for anon"    ON public.shares            FOR ALL TO anon USING (true) WITH CHECK (true);
CREATE POLICY "totp_secrets_all"      ON public.totp_secrets      FOR ALL USING (true) WITH CHECK (true);
CREATE POLICY "recovery_sessions_all" ON public.recovery_sessions FOR ALL USING (true) WITH CHECK (true);
-- pending_registrations: the pre-002 production policy (000 Query A, 2026-12-10).
DROP POLICY IF EXISTS "nice" ON public.pending_registrations;
CREATE POLICY "nice" ON public.pending_registrations FOR SELECT USING (true);
COMMIT;
