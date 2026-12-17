# Supabase anonymous-access containment runbook

**Status (2026-12-10): exposure confirmed and CONTAINED.** RLS is on for every app
table, anon/authenticated grants and all permissive policies are gone, the storage bucket
is private, and the Render backend `-098` is suspended (Render only ever had the anon key). The detailed incident
record is kept privately by the owner, outside this public repository. Every vault that
existed before containment must be treated as compromised (see Step 3).

**Update (2026-12-16):** `001_additive.sql` has also been applied to production (manually)
and verified, together with the RLS lockdown, by an encrypted, restore-tested backup
([RELEASE.md](RELEASE.md) §A.1). The patched application is not live yet, so production
is still offline for users. Containment does **not** make previously exposed secrets safe:
Step 3 (per-user key rotation, TOTP re-enrolment, changing stored passwords at the services)
still applies to every pre-containment vault, and `003` waits for it. Step 4 (legacy JWT key
rotation) is still open.

**Correction (2026-12-17):** the other Render services (`-709`, `-710`, `-1-aclh`) were found still running,
and `-710` had redeployed after a push to `main`. The database refuses their anon key, so the containment holds, but they must be
suspended too (RELEASE.md §0). **Resolved later the same day:** all of them now answer `suspend-by-user`.

**Ground rule:** the legacy Render code is **never** given the service-role / secret
key. Its unauthenticated endpoints (`/api/login`, `/api/register/complete`,
`/api/totp/verify`, …) would become a privileged path to every vault. Containment
therefore means **taking Render offline**, not upgrading its key.

## Why exposure is presumed critical

* The repo's own `supabase_migration.sql` creates `FOR ALL USING (true)` policies on
  `shares`, `totp_secrets` and `recovery_sessions`. It also gives anon SELECT/INSERT/UPDATE
  on the `vault_shares` storage bucket.
* The anon key was hardcoded in `backend/app.py` and `backend/.env.example`, and both are
  in git history. Assume the GitHub repo is readable.
* Legacy rows hold:
  * **plaintext golden keys and share1** (`pending_registrations`, `recovery_sessions.share1_temp`)
  * **share2** (`shares`)
  * **TOTP secrets** (`totp_secrets`)

---

## Step 1: confirm, read-only (about 5 minutes, no approval needed)

### 1a. Run Query A in the SQL Editor
1. Open the ShamirSecurity project at <https://supabase.com/dashboard>.
   **Check the project name before every step.**
2. Left sidebar → **SQL Editor** → **New query** (or "+" / new snippet).
3. Open `db/migrations/000_readonly_exposure_check.sql` locally. Copy **only Query A**,
   from `select jsonb_pretty(` through the first `as exposure_report;`.
   * Run one query at a time. With several statements, the editor shows only the last result.
4. Click **Run** (Ctrl/Cmd + Enter). You get one row with one cell, `exposure_report`.
5. Click the cell, copy its JSON and save it locally as `exposure-A.json`. Keep it
   **outside the repo**. The rollback of 002 needs it.
   * The JSON holds only catalog data: table names, booleans, policy expressions and
     counts. It has no keys, shares or rows, so it is **safe to paste back to me**.

### 1b. Run Query B
Replace the editor content with **only Query B** (`… as legacy_data_counts;`) and run
it. It returns counts only, so it is also safe to paste back.

### 1c. Optional cross-checks
* **Advisors → Security Advisor:** an independent, no-SQL check. Note any
  `rls_disabled_in_public`, `policy_exists_rls_disabled` or similar findings by lint
  name and table.
* **Logs → Logs Explorer:** paste Query C (commented at the bottom of the 000 file,
  without the `--` prefixes) to see REST traffic per table and method in the retained
  log window. The free plan keeps only a short window.

### 1d. Which key does Render use? (report the TYPE only, never the value)
In Render, open each ShamirSecurity backend service → **Environment** and look at
`SUPABASE_KEY`. Compare it **locally** with Supabase → *Project Settings → API Keys*.
Report only which one it is:
- `anon` (legacy JWT, or `sb_publishable_…`)
- `service_role` legacy JWT
- `sb_secret_…`
- other / unset

**Never paste back:** Table Editor rows, any value from *Project Settings → API Keys*,
connection strings, or database dumps.

### How to read Query A: the database is **EXPOSED** if any of these is true
- [ ] any app table has `"rls_enabled": false` while `"anon_select": true`
- [ ] any policy on `shares`, `totp_secrets`, `recovery_sessions` or
      `pending_registrations` has `"roles"` containing `anon`, `public` or `authenticated`, with
      `"using": "true"` (or `"check": "true"`)
- [ ] `buckets` shows `vault_shares` with `"public": true`, or `policies` has any
      `storage.objects` policy for `anon`
- [ ] `anon_executable_functions` lists any `sv_` function (only possible after 001)

### Decide with BOTH facts

| Query A | Render key (1d) | Action |
|---|---|---|
| EXPOSED | any | **Path A** now |
| locked | elevated (`service_role` JWT or `sb_secret_…`) | **Suspend Render urgently** (Path A step 1): its S3–S9 holes have privileged access. Rotating that key is then justified (separate approval, Step 4). Continue with Path B |
| locked | anon | Path B (Render is already broken against the locked DB) |

---

## Path A: EXPOSED → contain now (accept downtime)

Each numbered step needs the owner's explicit approval.

1. **Suspend every ShamirSecurity Render service**: the backend web service(s) *and*
   the static frontend.
   * Dashboard: open the service → **Settings** → bottom of the page → **Suspend**
     (confirm the dialog). Render's docs describe Suspend/Resume in the API
     (`POST /v1/services/{serviceId}/suspend`, reversible with `/resume`) but not the
     dashboard label, so check the exact button text there.
   * Also set **Settings → Auto-Deploy → Off**, so a later push to `main` can't wake
     an old build.
   * If a static site can't be suspended: it only serves JavaScript that talks to the
     suspended backend, and the anon key embedded in old bundles grants nothing after
     step 2. Leave it, and decide on deletion separately.
   * **If Render cannot be suspended within minutes, do step 2 anyway.** Containment
     takes priority. A running old backend that uses the **anon** key (1d) just stops
     working; it gains nothing. If 1d showed an **elevated** key, step 2 does not stop
     Render, so suspension is mandatory and that key must be rotated (Step 4).
2. **Apply `db/migrations/002_rls_lockdown.sql`** in the SQL Editor: paste the whole
   file, then Run.
3. **Apply `db/migrations/002b_storage_lockdown.sql`** the same way.
   * If it fails with `must be owner of table objects`, use **Storage →** `vault_shares`
     **→ Policies**, delete the three *"… for Vault Shares"* policies, and set the
     bucket to **private** in its settings.
4. **Re-run Query A.** Expect:
   * `rls_enabled: true` and all `anon_*` / `authenticated_select` values `false` on
     every app table
   * no `public` policies on the app tables and no `storage` policies
   * `vault_shares.public: false`
5. **Downtime starts here.** ShamirSecurity is offline until the patched Vercel
   deployment is live. That needs `001_additive.sql`, the Vercel production env vars
   and promotion, each a separate approval (`docs/DEPLOYMENT.md`).
   * **Render is not a rollback target.** Un-suspending it gives a broken app, because
     its anon key can no longer read anything, and it must never get the service key.
   * The rollback for Vercel problems is "stay offline". `002_rls_lockdown_rollback.sql`
     re-opens the exposure and is for emergencies only.

## Path B: already locked → no urgency (minimal downtime)

1. Apply `001_additive.sql` (approval). It is additive, and Render ignores the new objects.
2. Deploy the patched code to a **Vercel preview** that uses the **staging** Supabase
   project (`docs/DEPLOYMENT.md` §Staging isolation) and test it end to end.
3. At cutover: suspend Render → apply `002` / `002b` (they are idempotent, so they
   are safe to run even though the database is already locked) → promote Vercel
   production. Downtime is only the minutes between suspension and promotion.

---

## Step 3: treat existing secrets as compromised (after containment)

**Superseded on 2026-12-18 for this project.** The pre-containment vaults were the owner's own test
accounts and have been removed from production instead of migrated ([RELEASE.md](RELEASE.md) §F), and the application now refuses any such
vault ([SECURITY.md](SECURITY.md), "Legacy vaults: one rule"). The repair, the `key_check` backfill
and `003` are therefore not needed. What still holds from the text below: the old data is
compromised for good, and passwords that were stored in those vaults must be changed at the services.

Locking the database doesn't undo a past read. If exposure was live:
- **Assume every existing user's golden key, share1, share2 and TOTP secret is known.**
- Re-issuing a local share (recovery) is **not** revocation. The patched app has
  **Rotate vault key** in the vault's Security panel: a new golden key, new shares and
  every entry re-encrypted. Ask affected users to use it. Rotation protects future
  data only: anything read during the exposure can still be decrypted with the old key,
  so **affected users must also change the passwords stored in their vault** at the
  services themselves.
- Legacy TOTP secrets are treated as exposed. Users re-enrol, which requires
  password + local share **and** a Google confirmation.
- Plan the cleanup with `backend/scripts/audit_legacy_keys.py` (read-only by default),
  then `003_legacy_secret_cleanup.sql`, which is guarded and irreversible. Delete
  nothing before the audit has been reviewed and approved.
- Use Query C (Logs Explorer) to estimate whether data was actually taken.

## Step 4: key rotation (separate approval, independent of Render)

**Status 2026-12-18: deferred by the owner, UNRESOLVED.** A previously exposed or shared privileged
key keeps full access to the database until it is replaced; removing old vaults does not change that.

Render never receives the elevated key, so rotation doesn't wait for Render's retirement.
- After 002, the public anon key grants nothing on app data. To rotate the **legacy JWT
  keys** anyway, rotate them in *Project Settings → API Keys / JWT* once production
  Vercel uses an `sb_secret_…` key, which is unaffected. Confirm in the dashboard which
  keys a rotation invalidates before clicking.
- `FLASK_SECRET_KEY`: a real-looking value was committed in `backend/.env.example`. The
  patched code doesn't use it; remove or rotate it wherever it is still set.
- Google OAuth client secret: no commit in any branch contains `credentials.json`,
  `token.json` or `.env` (despite the message of commit `0f56c6f`). No rotation is needed
  unless the JSON was shared elsewhere.
