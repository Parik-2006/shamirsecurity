-- =============================================================================
-- 003 — LEGACY SECRET CLEANUP  (DO NOT RUN until every precondition is signed off)
--
-- Irreversible. Removes plaintext golden keys / shares that the old code left behind.
--
-- PRECONDITIONS
--   [ ] 002_rls_lockdown applied and verified.
--   [ ] backend/scripts/audit_legacy_keys.py run in dry-run mode; report reviewed.
--   [ ] For every user with status OK: key_check backfilled (audit --backfill-key-check).
--   [ ] For every user with status ROTATED_REPAIRABLE: share2 repaired and the user
--       confirmed a successful unlock or recovery (audit --repair-rotated).
--   [ ] Users with status UNRECOVERABLE / NO_PENDING reviewed and accepted.
--   [ ] A Supabase backup / PITR point taken immediately before running this file
--       (stored with the same protection as the production DB — it contains the keys).
--   [ ] Written approval from the project owner.
-- =============================================================================
BEGIN;

-- Plaintext golden keys and share1 copies in registration rows (legacy writer).
UPDATE public.pending_registrations
SET golden_key = '', share1 = ''
WHERE coalesce(golden_key, '') <> '' OR coalesce(share1, '') <> '';

-- Plaintext share1 copies left in recovery sessions by the old callback.
UPDATE public.recovery_sessions SET share1_temp = NULL WHERE share1_temp IS NOT NULL;

-- Expired sessions / registrations (new code never needs them after their TTL).
DELETE FROM public.recovery_sessions     WHERE created_at < EXTRACT(EPOCH FROM NOW()) - 86400;
DELETE FROM public.pending_registrations WHERE created_at < EXTRACT(EPOCH FROM NOW()) - 86400
                                          AND coalesce(golden_key, '') = '';
DELETE FROM public.sv_rate_limits        WHERE window_start < EXTRACT(EPOCH FROM NOW()) - 86400;

COMMIT;

-- NOT covered here, needs a separate decision:
--   * storage bucket 'vault_shares' objects (legacy; unused by current code).
--   * legacy TOTP secrets (confirmed IS NULL): users re-enrol via the app; a forced
--     reset is: UPDATE public.totp_secrets SET confirmed = NULL WHERE ...;
