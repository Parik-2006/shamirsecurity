-- Rollback for 001_additive.sql.
-- WARNING: run only if the patched backend is NOT serving traffic. Dropping these
-- objects breaks registration/unlock/recovery on the patched backend and discards
-- key verifiers and Google bindings (recoverable only by re-running the audit).
BEGIN;
DROP FUNCTION IF EXISTS public.sv_rotate_vault(TEXT, TEXT, TEXT, TEXT, JSONB);
DROP FUNCTION IF EXISTS public.sv_rate_limit_hit(TEXT, INTEGER, INTEGER);
DROP TABLE IF EXISTS public.sv_rate_limits;
DROP TABLE IF EXISTS public.vault_accounts;
ALTER TABLE public.totp_secrets        DROP COLUMN IF EXISTS confirmed;
ALTER TABLE public.totp_secrets        DROP COLUMN IF EXISTS last_used_step;
ALTER TABLE public.recovery_sessions   DROP COLUMN IF EXISTS result_enc;
ALTER TABLE public.recovery_sessions   DROP COLUMN IF EXISTS payload_enc;
ALTER TABLE public.recovery_sessions   DROP COLUMN IF EXISTS purpose;
ALTER TABLE public.recovery_sessions   DROP COLUMN IF EXISTS attempts;
ALTER TABLE public.recovery_sessions   DROP COLUMN IF EXISTS nonce_hash;
ALTER TABLE public.recovery_sessions   DROP COLUMN IF EXISTS share1_enc;
ALTER TABLE public.pending_registrations DROP COLUMN IF EXISTS result_consumed;
ALTER TABLE public.pending_registrations DROP COLUMN IF EXISTS nonce_hash;
ALTER TABLE public.pending_registrations DROP COLUMN IF EXISTS secret_enc;
-- code_verifier pre-existed (old supabase_migration.sql) and is intentionally kept.
COMMIT;
