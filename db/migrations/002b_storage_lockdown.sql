-- =============================================================================
-- 002b — STORAGE LOCKDOWN for the legacy 'vault_shares' bucket (requires approval)
-- Run right after 002. Separate transaction on purpose.
-- The current code never uses this bucket. Objects are NOT deleted.
-- Rollback: recreate the three policies from supabase_migration.sql (re-opens S1).
-- =============================================================================
BEGIN;
-- Production (000 Query A, 2026-12-10) has SEVEN policies on storage.objects for the
-- API roles, including "Allow All" (SELECT, anon+authenticated, USING true — every
-- bucket) and "Allow Public Insert and Update 1a7zz1d_0/1/2". The app uses no storage
-- at all, so every policy granting anything to anon / authenticated / public is dropped.
DO $$
DECLARE r RECORD;
BEGIN
  FOR r IN
    SELECT policyname FROM pg_policies
    WHERE schemaname = 'storage' AND tablename = 'objects'
      AND roles && ARRAY['anon', 'authenticated', 'public']::name[]
  LOOP
    EXECUTE format('DROP POLICY %I ON storage.objects', r.policyname);
  END LOOP;
END $$;
UPDATE storage.buckets SET public = false WHERE id = 'vault_shares';

COMMIT;
