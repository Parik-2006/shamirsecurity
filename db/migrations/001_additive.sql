-- =============================================================================
-- 001 — ADDITIVE schema for the patched backend  (requires approval to apply)
--
-- Safe to apply while the OLD Render backend is still running: it only adds
-- nullable columns, new tables and one function. Nothing is dropped or rewritten.
-- New objects are locked down from the start (RLS on, no policies, no grants to
-- anon/authenticated) — only the service-role key used by the backend can use them.
-- Rollback: 001_additive_rollback.sql
-- =============================================================================
BEGIN;

-- pending_registrations: encrypted server-side material + one-time hand-off
ALTER TABLE public.pending_registrations ADD COLUMN IF NOT EXISTS secret_enc      TEXT;
ALTER TABLE public.pending_registrations ADD COLUMN IF NOT EXISTS nonce_hash      TEXT;
ALTER TABLE public.pending_registrations ADD COLUMN IF NOT EXISTS result_consumed BOOLEAN DEFAULT FALSE;
ALTER TABLE public.pending_registrations ADD COLUMN IF NOT EXISTS code_verifier   TEXT;
-- Production has DEFAULT 'nullable'::text here (a literal string, not NULL). Remove it so
-- a row without a PKCE verifier never carries a fake one.
ALTER TABLE public.pending_registrations ALTER COLUMN code_verifier DROP DEFAULT;

-- recovery_sessions: encrypted share1 candidates, browser binding, attempt counter
ALTER TABLE public.recovery_sessions ADD COLUMN IF NOT EXISTS share1_enc TEXT;
ALTER TABLE public.recovery_sessions ADD COLUMN IF NOT EXISTS nonce_hash TEXT;
ALTER TABLE public.recovery_sessions ADD COLUMN IF NOT EXISTS attempts   INTEGER DEFAULT 0;
-- Google step-up sessions (TOTP enrolment / key rotation) reuse this table:
--   purpose NULL = recovery; payload_enc / result_enc are encrypted with DATA_ENCRYPTION_KEY
ALTER TABLE public.recovery_sessions ADD COLUMN IF NOT EXISTS purpose     TEXT;
ALTER TABLE public.recovery_sessions ADD COLUMN IF NOT EXISTS payload_enc TEXT;
ALTER TABLE public.recovery_sessions ADD COLUMN IF NOT EXISTS result_enc  TEXT;

-- totp_secrets: replay protection + enrolment confirmation
--   confirmed IS NULL  -> legacy row (pre-fix; secret must be presumed exposed)
--   confirmed = FALSE  -> new enrolment, not yet proven with a code
--   confirmed = TRUE   -> proven; cannot be replaced via the API
ALTER TABLE public.totp_secrets ADD COLUMN IF NOT EXISTS last_used_step BIGINT;
ALTER TABLE public.totp_secrets ADD COLUMN IF NOT EXISTS confirmed      BOOLEAN;

-- vault_accounts: one row per vault (uniqueness lock, key verifier, Google binding)
CREATE TABLE IF NOT EXISTS public.vault_accounts (
    username    TEXT PRIMARY KEY,
    key_check   TEXT,                 -- HMAC(golden-key-derived key, constant); not the key
    google_sub  TEXT,                 -- Google account that owns the Drive share1
    session_epoch INTEGER NOT NULL DEFAULT 0,   -- bump = revoke every vault token
    created_at  DOUBLE PRECISION NOT NULL DEFAULT EXTRACT(EPOCH FROM NOW()),
    updated_at  DOUBLE PRECISION NOT NULL DEFAULT EXTRACT(EPOCH FROM NOW())
);
ALTER TABLE public.vault_accounts ADD COLUMN IF NOT EXISTS session_epoch INTEGER NOT NULL DEFAULT 0;
ALTER TABLE public.vault_accounts ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.vault_accounts FROM anon, authenticated;

-- Rate limiting shared by all stateless function instances
CREATE TABLE IF NOT EXISTS public.sv_rate_limits (
    bucket       TEXT PRIMARY KEY,    -- "<name>:<sha256(ip|username)>", never raw identifiers
    window_start DOUBLE PRECISION NOT NULL,
    count        INTEGER NOT NULL
);
ALTER TABLE public.sv_rate_limits ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.sv_rate_limits FROM anon, authenticated;

CREATE OR REPLACE FUNCTION public.sv_rate_limit_hit(p_bucket TEXT, p_window_seconds INTEGER, p_max INTEGER)
RETURNS BOOLEAN
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = public
AS $$
DECLARE
  now_s DOUBLE PRECISION := EXTRACT(EPOCH FROM clock_timestamp());
  c     INTEGER;
BEGIN
  INSERT INTO public.sv_rate_limits AS r (bucket, window_start, count)
  VALUES (p_bucket, now_s, 1)
  ON CONFLICT (bucket) DO UPDATE SET
    count        = CASE WHEN r.window_start <= now_s - p_window_seconds THEN 1 ELSE r.count + 1 END,
    window_start = CASE WHEN r.window_start <= now_s - p_window_seconds THEN now_s ELSE r.window_start END
  RETURNING r.count INTO c;
  RETURN c <= p_max;
END;
$$;
REVOKE ALL ON FUNCTION public.sv_rate_limit_hit(TEXT, INTEGER, INTEGER) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.sv_rate_limit_hit(TEXT, INTEGER, INTEGER) TO service_role;

-- Master-key rotation: ONE transaction. Refuses (raises, nothing changes) if the stored
-- key verifier is not the old key's, or if a vault entry changed since the backend read it.
CREATE OR REPLACE FUNCTION public.sv_rotate_vault(p_username TEXT, p_old_check TEXT, p_new_check TEXT,
                                                  p_new_share2 TEXT, p_entries JSONB)
RETURNS INTEGER
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = public
AS $$
DECLARE
  cur_check TEXT;
  n_db      INTEGER;
  n_in      INTEGER := jsonb_array_length(p_entries);
  n_upd     INTEGER;
  new_epoch INTEGER;
BEGIN
  SELECT key_check INTO cur_check FROM public.vault_accounts WHERE username = p_username FOR UPDATE;
  IF cur_check IS NULL OR cur_check <> p_old_check THEN
    RAISE EXCEPTION 'SV_KEY_CHANGED';
  END IF;
  -- lock this vault's rows so no entry can be added or changed mid-rotation
  PERFORM 1 FROM public.shares WHERE username = p_username FOR UPDATE;
  SELECT count(*) INTO n_db FROM public.shares WHERE username = p_username AND encrypted_password IS NOT NULL;
  IF n_db <> n_in THEN
    RAISE EXCEPTION 'SV_ENTRIES_CHANGED';
  END IF;
  UPDATE public.shares s SET encrypted_password = e.value->>'encrypted_password'
    FROM jsonb_array_elements(p_entries) e
   WHERE s.username = p_username AND s.encrypted_password IS NOT NULL
     AND s.id::text = e.value->>'id'
     AND s.encrypted_password = e.value->>'old_encrypted_password';
  GET DIAGNOSTICS n_upd = ROW_COUNT;
  IF n_upd <> n_in THEN
    RAISE EXCEPTION 'SV_ENTRIES_CHANGED';
  END IF;
  UPDATE public.shares SET share_data = p_new_share2 WHERE username = p_username AND share_data IS NOT NULL;
  GET DIAGNOSTICS n_upd = ROW_COUNT;
  IF n_upd <> 1 THEN
    RAISE EXCEPTION 'SV_SHARE2_STATE';
  END IF;
  UPDATE public.vault_accounts
     SET key_check = p_new_check, session_epoch = session_epoch + 1,
         updated_at = EXTRACT(EPOCH FROM NOW())
   WHERE username = p_username
  RETURNING session_epoch INTO new_epoch;
  RETURN new_epoch;
END;
$$;
REVOKE ALL ON FUNCTION public.sv_rotate_vault(TEXT, TEXT, TEXT, TEXT, JSONB) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.sv_rotate_vault(TEXT, TEXT, TEXT, TEXT, JSONB) TO service_role;

CREATE INDEX IF NOT EXISTS idx_sv_rate_limits_window ON public.sv_rate_limits (window_start);

-- The backend's server key (service_role) must be able to use the new objects.
GRANT ALL ON public.vault_accounts, public.sv_rate_limits TO service_role;

COMMIT;

-- Refresh PostgREST's schema cache so the new columns/function are visible immediately
-- (the rate limiter fails closed: a stale cache would refuse every request).
NOTIFY pgrst, 'reload schema';
