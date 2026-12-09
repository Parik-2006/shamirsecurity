-- =============================================================================
-- 002b — STORAGE LOCKDOWN for the legacy 'vault_shares' bucket (requires approval)
-- Run right after 002. Separate transaction on purpose.
-- The current code never uses this bucket. Objects are NOT deleted.
-- Rollback: recreate the three policies from supabase_migration.sql (re-opens S1).
-- =============================================================================
BEGIN;
DROP POLICY IF EXISTS "Allow Select for Vault Shares" ON storage.objects;
DROP POLICY IF EXISTS "Allow Insert for Vault Shares" ON storage.objects;
DROP POLICY IF EXISTS "Allow Update for Vault Shares" ON storage.objects;
UPDATE storage.buckets SET public = false WHERE id = 'vault_shares';

COMMIT;
