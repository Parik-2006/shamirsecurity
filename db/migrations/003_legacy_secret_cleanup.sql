-- =============================================================================
-- 003 — LEGACY SECRET CLEANUP  (DO NOT RUN until every precondition is signed off)
--
-- IRREVERSIBLE. Removes plaintext golden keys / shares the old code left behind.
--
-- PRECONDITIONS (human sign-off)
--   [ ] 002 + 002b applied and verified (000 Query A shows no anon access).
--   [ ] backend/scripts/audit_legacy_keys.py run in dry-run mode; report reviewed.
--   [ ] Every OK user: key_check backfilled (audit --backfill-key-check).
--   [ ] Every ROTATED_REPAIRABLE user: share2 repaired and a successful unlock or
--       recovery confirmed (audit --repair-rotated).
--   [ ] UNRECOVERABLE / NO_PENDING users reviewed and accepted.
--   [ ] Backup taken immediately before (the Free plan has NO dashboard backups:
--       `supabase db dump --data-only` needs Docker, or pg_dump 17 on the session
--       pooler URL). The dump CONTAINS THE KEYS: encrypt it at once
--       (age -p / gpg -c), keep it OUTSIDE the repo, delete it once the cleanup is
--       confirmed. Never upload it anywhere.
--   [ ] Written approval from the project owner.
--
-- To run: replace YYYY-MM-DD below with TODAY's date (UTC) — the guard refuses
-- any other value — then run the whole file.
-- =============================================================================
BEGIN;
SELECT set_config('sv.cleanup_approved', 'YYYY-MM-DD', true);

-- Machine-checked preconditions: abort (nothing changes) unless all hold.
DO $$
DECLARE t TEXT;
BEGIN
  IF current_setting('sv.cleanup_approved', true) IS DISTINCT FROM to_char(now() AT TIME ZONE 'UTC', 'YYYY-MM-DD') THEN
    RAISE EXCEPTION '003 refused: set sv.cleanup_approved to today''s UTC date';
  END IF;
  IF to_regclass('public.vault_accounts') IS NULL OR to_regclass('public.sv_rate_limits') IS NULL THEN
    RAISE EXCEPTION '003 refused: 001_additive.sql is not applied';
  END IF;
  FOREACH t IN ARRAY ARRAY['shares', 'pending_registrations', 'totp_secrets', 'recovery_sessions'] LOOP
    IF NOT (SELECT relrowsecurity FROM pg_class WHERE oid = ('public.' || t)::regclass) THEN
      RAISE EXCEPTION '003 refused: RLS is not enabled on %', t;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_policies WHERE schemaname = 'public' AND tablename = t) THEN
      RAISE EXCEPTION '003 refused: % still has policies (002 not applied?)', t;
    END IF;
    IF has_table_privilege('anon', 'public.' || t, 'SELECT') THEN
      RAISE EXCEPTION '003 refused: anon can still read %', t;
    END IF;
  END LOOP;
  IF EXISTS (SELECT 1 FROM public.shares s WHERE s.share_data IS NOT NULL
             AND NOT EXISTS (SELECT 1 FROM public.vault_accounts a WHERE a.username = s.username AND a.key_check IS NOT NULL)
             AND EXISTS (SELECT 1 FROM public.shares e WHERE e.username = s.username AND e.encrypted_password IS NOT NULL)) THEN
    RAISE EXCEPTION '003 refused: some vaults with entries have no key_check yet (run the audit backfill)';
  END IF;
END $$;

-- 0. Production's shares table also has legacy golden_key / local_share columns
--    (000 Query A, 2026-12-10). Blank them if present (to_jsonb keeps this portable).
DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema = 'public'
             AND table_name = 'shares' AND column_name = 'golden_key') THEN
    EXECUTE 'UPDATE public.shares SET golden_key = NULL WHERE golden_key IS NOT NULL';
  END IF;
  IF EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema = 'public'
             AND table_name = 'shares' AND column_name = 'local_share') THEN
    EXECUTE 'UPDATE public.shares SET local_share = NULL WHERE local_share IS NOT NULL';
  END IF;
END $$;

-- 1. Plaintext share1 copies left in recovery sessions by the old callback.
UPDATE public.recovery_sessions SET share1_temp = NULL WHERE share1_temp IS NOT NULL;

-- 2. Registration rows. INTENDED: after the audit, NO pending row older than a day is
--    needed — legacy rows held the plaintext golden key / share1 and a password-
--    encrypted copy of share3 (an offline-guessing target). Rows newer than a day
--    (possibly in-flight registrations) are kept but stripped of plaintext.
DELETE FROM public.pending_registrations WHERE created_at < EXTRACT(EPOCH FROM NOW()) - 86400;
UPDATE public.pending_registrations
   SET golden_key = '', share1 = ''
 WHERE coalesce(golden_key, '') <> '' OR coalesce(share1, '') <> '';

-- 3. Finished / expired sessions and old rate-limit windows.
DELETE FROM public.recovery_sessions WHERE created_at < EXTRACT(EPOCH FROM NOW()) - 86400;
DELETE FROM public.sv_rate_limits    WHERE window_start < EXTRACT(EPOCH FROM NOW()) - 86400;

COMMIT;

-- NOT covered here, needs a separate decision:
--   * objects in the legacy storage bucket 'vault_shares' (unused by current code).
--   * legacy TOTP secrets (confirmed IS NULL): users re-enrol via the app (Google
--     step-up required).
