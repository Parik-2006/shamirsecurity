-- =============================================================================
-- 000 — READ-ONLY exposure check (catalog only; reads NO user rows)
-- Run in the Supabase SQL editor of the ShamirSecurity project BEFORE anything else.
-- Every statement is a SELECT against system catalogs.
-- =============================================================================

-- 1. RLS state of every app table
SELECT n.nspname AS schema, c.relname AS table_name,
       c.relrowsecurity AS rls_enabled, c.relforcerowsecurity AS rls_forced
FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname = 'public' AND c.relkind = 'r'
ORDER BY 2;

-- 2. All policies on public + storage (look for roles {anon} / {public} with qual 'true')
SELECT schemaname, tablename, policyname, roles, cmd, qual, with_check
FROM pg_policies
WHERE schemaname IN ('public', 'storage')
ORDER BY 1, 2, 3;

-- 3. Table privileges granted to the API roles
SELECT table_schema, table_name, grantee, string_agg(privilege_type, ',' ORDER BY privilege_type) AS privs
FROM information_schema.role_table_grants
WHERE grantee IN ('anon', 'authenticated') AND table_schema = 'public'
GROUP BY 1, 2, 3 ORDER BY 2, 3;

-- 4. Storage buckets and object counts (counts only — no object names/contents)
SELECT b.id, b.public, count(o.id) AS objects
FROM storage.buckets b LEFT JOIN storage.objects o ON o.bucket_id = b.id
GROUP BY b.id, b.public ORDER BY b.id;

-- 5. Column definitions needed by the new backend (nullability of legacy columns)
SELECT table_name, column_name, data_type, is_nullable, column_default
FROM information_schema.columns
WHERE table_schema = 'public'
  AND table_name IN ('shares', 'pending_registrations', 'totp_secrets', 'recovery_sessions')
ORDER BY table_name, ordinal_position;

-- 6. Size of the sensitive legacy data (counts only)
SELECT
  (SELECT count(*) FROM public.pending_registrations WHERE coalesce(golden_key, '') <> '') AS pending_rows_with_golden_key,
  (SELECT count(*) FROM public.pending_registrations WHERE coalesce(share1, '') <> '')     AS pending_rows_with_share1,
  (SELECT count(*) FROM public.recovery_sessions   WHERE share1_temp IS NOT NULL)          AS recovery_rows_with_share1,
  (SELECT count(*) FROM public.totp_secrets)                                               AS totp_rows,
  (SELECT count(DISTINCT username) FROM public.shares WHERE share_data IS NOT NULL)        AS vault_users;

-- INTERPRETATION
--   If (1) shows rls_enabled = false for any table, OR (2) shows a policy for
--   roles {anon} or {public} with qual = 'true' on shares / pending_registrations /
--   totp_secrets / recovery_sessions, OR (4) shows vault_shares public = true or an
--   anon SELECT policy on storage.objects, the database is LIVE-READABLE with the
--   anon key (which is in git history). Treat as an incident: follow
--   docs/CONTAINMENT.md immediately.
