# URGENT: Supabase anonymous-access containment

**Status: presumed live exposure. Not confirmed from the catalog.** The Supabase
project used by ShamirSecurity isn't in the Supabase account connected to the
tooling, so its live RLS state couldn't be read. Nothing was tested with the anon key.

## Why this is presumed critical

* The repo's own `supabase_migration.sql` creates `FOR ALL USING (true)` policies
  on `shares`, `totp_secrets` and `recovery_sessions`, plus anon SELECT/INSERT/UPDATE
  on the `vault_shares` storage bucket.
* The anon key was hardcoded in `backend/app.py` and `backend/.env.example`, and
  both are in git history. The GitHub repo must be assumed readable.
* Legacy rows hold **plaintext golden keys and share1** (`pending_registrations`,
  `recovery_sessions.share1_temp`), **share2** (`shares`) and **TOTP secrets**
  (`totp_secrets`).

If those policies are live, anyone with the key can read every vault's master key and
decrypt every stored password, and can modify or delete any row.

## Step 1: confirm (read-only, ~2 minutes)

In the Supabase dashboard of the ShamirSecurity project: **SQL Editor →** paste
`db/migrations/000_readonly_exposure_check.sql` → Run. It reads only system catalogs and counts.

Exposure is confirmed if any of these is true:
- `rls_enabled = false` on any app table
- a policy for `{anon}` / `{public}` with `qual = true` on an app table
- `vault_shares.public = true`, or an anon policy on `storage.objects`

## Step 2: contain (in this order; each step needs owner approval)

1. **Switch every live backend to the server key first.** In Render → each live
   ShamirSecurity web service → Environment, set `SUPABASE_KEY` to the project's
   **legacy `service_role` JWT** (Supabase → Project Settings → API Keys → *Legacy API keys*).
   Use the JWT, not `sb_secret_…`: Render's build has unpinned dependencies and older
   supabase-py releases reject the new key format. (Only use `sb_secret_…` on
   Render if you've confirmed its installed supabase-py accepts it.) Save, let it redeploy, and check that a test
   account still unlocks. The old code reads `SUPABASE_KEY` from the environment, so no
   code change is needed. **Turn off Render auto-deploy** at the same time, so a later merge
   to `main` can't redeploy Render with code it has no configuration for.
2. **Then apply `db/migrations/002_rls_lockdown.sql`, then `002b_storage_lockdown.sql`.**
   They drop every policy on the app tables, enable RLS, revoke anon/authenticated
   privileges and make `vault_shares` private. Before running them, save the output of
   section 2 of the 000 check (needed by the rollback).
3. Re-run the 000 check and confirm no anon access remains.
4. **Key rotation, later, not now.** The anon key is public in git history, but after step 2
   it grants nothing. Supabase rotates/disables the legacy anon and service_role JWTs
   *together*, and Render now depends on the legacy service_role JWT. So rotate or disable
   the legacy keys **only after Render is retired** (Vercel uses an `sb_secret_…` key,
   which is unaffected). Confirm this behaviour in the dashboard before clicking.

Doing step 2 before step 1 takes production down, because the old backend uses the anon key.

## Step 3: treat existing secrets as compromised

Locking the database doesn't undo a past read. If exposure was live:
- **Golden keys, share1/share2 and TOTP secrets of every existing user must be presumed known.**
- Re-issuing a local share (recovery) is **not** revocation. See `docs/SECURITY.md`
  §"Recovery vs revocation". Real revocation means a new golden key plus re-encrypting
  every entry, and the user has to take part.
- The patched backend lets each legacy user re-enrol their authenticator (old TOTP
  secrets are treated as exposed).
- Plan the cleanup with `backend/scripts/audit_legacy_keys.py` (read-only by default),
  then `003_legacy_secret_cleanup.sql`. Don't delete anything before the audit has been reviewed.
- Check Supabase API logs (Dashboard → Logs → API) for anon-key `GET` requests on these
  tables from unknown IPs to estimate whether data was actually taken.

## Also rotate (found in git history)

- `FLASK_SECRET_KEY`: a real-looking value was committed in `backend/.env.example`.
  The patched code doesn't use it, but rotate it anywhere it's still set.
- Google OAuth client secret: checked. No commit in any branch contains
  `credentials.json`, `token.json` or `.env` (despite commit `0f56c6f`'s message). No
  rotation is needed on that account unless the JSON was shared elsewhere.
