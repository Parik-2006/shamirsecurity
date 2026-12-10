-- =============================================================================
-- 000 — READ-ONLY exposure check for the ShamirSecurity Supabase project
--
-- Three independent queries. Run them ONE AT A TIME in the SQL Editor: select the
-- query text (from "select" to its ";"), then "Run". Each returns a single cell.
-- They read system catalogs and COUNTS only — never a key, share, secret or row.
-- Nothing is created, changed or deleted.
-- =============================================================================


-- ---------------------------------------------------------------------------
-- QUERY A — access-control catalog (one JSON cell; safe to copy back)
-- ---------------------------------------------------------------------------
select jsonb_pretty(jsonb_build_object(
  'checked_at', now(),
  'postgres_version', current_setting('server_version'),

  -- RLS state and what the public API roles can do on each public table
  'tables', (
    select jsonb_agg(jsonb_build_object(
      'table', c.relname,
      'rls_enabled', c.relrowsecurity,
      'anon_select', has_table_privilege('anon', c.oid, 'SELECT'),
      'anon_insert', has_table_privilege('anon', c.oid, 'INSERT'),
      'anon_update', has_table_privilege('anon', c.oid, 'UPDATE'),
      'anon_delete', has_table_privilege('anon', c.oid, 'DELETE'),
      'authenticated_select', has_table_privilege('authenticated', c.oid, 'SELECT'),
      'policy_count', (select count(*) from pg_policies p where p.schemaname = 'public' and p.tablename = c.relname)
    ) order by c.relname)
    from pg_class c join pg_namespace n on n.oid = c.relnamespace
    where n.nspname = 'public' and c.relkind in ('r', 'p')),

  -- Every policy on public + storage (the USING/CHECK expressions, not data)
  'policies', (
    select jsonb_agg(jsonb_build_object(
      'schema', schemaname, 'table', tablename, 'policy', policyname,
      'roles', roles, 'cmd', cmd, 'using', qual, 'check', with_check
    ) order by schemaname, tablename, policyname)
    from pg_policies where schemaname in ('public', 'storage')),

  -- Storage buckets: public flag + object COUNT only (no names)
  'buckets', (
    select jsonb_agg(jsonb_build_object(
      'bucket', b.id, 'public', b.public,
      'objects', (select count(*) from storage.objects o where o.bucket_id = b.id)
    ) order by b.id)
    from storage.buckets b),

  -- Column definitions (names/types/nullability) of the app tables
  'columns', (
    select jsonb_agg(jsonb_build_object(
      'table', table_name, 'column', column_name, 'type', data_type,
      'nullable', is_nullable, 'default', column_default
    ) order by table_name, ordinal_position)
    from information_schema.columns
    where table_schema = 'public'
      and table_name in ('shares', 'pending_registrations', 'totp_secrets', 'recovery_sessions',
                         'vault_accounts', 'sv_rate_limits')),

  -- Functions in public that anon may execute
  'anon_executable_functions', (
    select jsonb_agg(p.proname order by p.proname)
    from pg_proc p join pg_namespace n on n.oid = p.pronamespace
    where n.nspname = 'public' and has_function_privilege('anon', p.oid, 'EXECUTE'))
)) as exposure_report;


-- ---------------------------------------------------------------------------
-- QUERY B — how much sensitive legacy data exists (COUNTS only; safe to copy back)
-- Uses to_jsonb(row) so it still works if a legacy column does not exist.
-- ---------------------------------------------------------------------------
select jsonb_pretty(jsonb_build_object(
  'vault_users',                   (select count(distinct username) from public.shares s where to_jsonb(s)->>'share_data' is not null),
  'vault_entries',                 (select count(*) from public.shares s where to_jsonb(s)->>'encrypted_password' is not null),
  'pending_rows_total',            (select count(*) from public.pending_registrations),
  'pending_rows_with_golden_key',  (select count(*) from public.pending_registrations p where coalesce(to_jsonb(p)->>'golden_key', '') <> ''),
  'pending_rows_with_share1',      (select count(*) from public.pending_registrations p where coalesce(to_jsonb(p)->>'share1', '') <> ''),
  'recovery_rows_total',           (select count(*) from public.recovery_sessions),
  'recovery_rows_with_share1',     (select count(*) from public.recovery_sessions r where to_jsonb(r)->>'share1_temp' is not null),
  'totp_rows',                     (select count(*) from public.totp_secrets),
  'shares_rows_with_golden_key',   (select count(*) from public.shares s where coalesce(to_jsonb(s)->>'golden_key', '') <> ''),
  'shares_rows_with_local_share',  (select count(*) from public.shares s where coalesce(to_jsonb(s)->>'local_share', '') <> ''),
  'shares_rows_with_email',        (select count(*) from public.shares s where coalesce(to_jsonb(s)->>'email', '') <> ''),
  'pending_rows_with_email',       (select count(*) from public.pending_registrations p where coalesce(to_jsonb(p)->>'email', '') <> ''),
  'storage_objects_total',         (select count(*) from storage.objects),
  'shares_id_is_identity',         (select is_identity from information_schema.columns
                                     where table_schema = 'public' and table_name = 'shares' and column_name = 'id')
)) as legacy_data_counts;


-- ---------------------------------------------------------------------------
-- QUERY C — run in Logs → Logs Explorer (NOT the SQL Editor). Counts REST API
-- requests per table path in the retained log window. The old Render backend also
-- uses the anon key, so its traffic appears here too: look for paths/methods the
-- app never used (e.g. GET on pending_registrations or totp_secrets without a
-- username filter, DELETE on shares) and for volume spikes.
-- ---------------------------------------------------------------------------
-- select
--   log_attributes['request.method'] as method,
--   log_attributes['request.path']   as path,
--   toInt32OrZero(log_attributes['response.status_code']) as status,
--   count() as requests
-- from logs
-- where source = 'edge_logs'
--   and log_attributes['request.path'] like '/rest/v1/%'
-- group by method, path, status
-- order by requests desc
-- limit 50;
