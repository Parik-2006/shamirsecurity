-- Rollback for 002_rls_lockdown.sql — EMERGENCY ONLY.
-- This RE-OPENS the critical anonymous-access vulnerability (finding S1). Use it only
-- if a backend that cannot be switched to the service-role key must keep working,
-- and re-apply 002 as soon as possible. Prefer fixing the backend's key instead.
BEGIN;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.shares, public.pending_registrations,
      public.totp_secrets, public.recovery_sessions TO anon;
CREATE POLICY "Allow all for anon"    ON public.shares            FOR ALL TO anon USING (true) WITH CHECK (true);
CREATE POLICY "totp_secrets_all"      ON public.totp_secrets      FOR ALL USING (true) WITH CHECK (true);
CREATE POLICY "recovery_sessions_all" ON public.recovery_sessions FOR ALL USING (true) WITH CHECK (true);
-- pending_registrations had policies that are not in the repo; restore them from the
-- output of 000_readonly_exposure_check.sql section 2 captured BEFORE applying 002.
COMMIT;
