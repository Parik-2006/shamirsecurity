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

-- recovery_sessions: encrypted share1 candidates, browser binding, attempt counter
ALTER TABLE public.recovery_sessions ADD COLUMN IF NOT EXISTS share1_enc TEXT;
ALTER TABLE public.recovery_sessions ADD COLUMN IF NOT EXISTS nonce_hash TEXT;
ALTER TABLE public.recovery_sessions ADD COLUMN IF NOT EXISTS attempts   INTEGER DEFAULT 0;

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
    created_at  DOUBLE PRECISION NOT NULL DEFAULT EXTRACT(EPOCH FROM NOW()),
    updated_at  DOUBLE PRECISION NOT NULL DEFAULT EXTRACT(EPOCH FROM NOW())
);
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

CREATE INDEX IF NOT EXISTS idx_sv_rate_limits_window ON public.sv_rate_limits (window_start);

-- The backend's server key (service_role) must be able to use the new objects.
GRANT ALL ON public.vault_accounts, public.sv_rate_limits TO service_role;

COMMIT;

-- Refresh PostgREST's schema cache so the new columns/function are visible immediately
-- (the rate limiter fails closed: a stale cache would refuse every request).
NOTIFY pgrst, 'reload schema';
