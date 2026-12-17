# Production release runbook

The single ordered runbook for taking the patched application live on
`https://shamirsecurity.vercel.app`. Background: [DEPLOYMENT.md](DEPLOYMENT.md),
[SECURITY.md](SECURITY.md), [CONTAINMENT.md](CONTAINMENT.md), test evidence: [TESTING.md](TESTING.md).

## 0. Current status (2026-12-17)

**The new application is NOT live in production.** Deployed code under test on staging: `15aa4da`
(later commits change documentation, the offline audit script and its tests, not the app). Automated
testing and the staging deployment are done; next: the owner's staging browser tests (§E), then the
production deployment approval (§C).

| Item | Status | Evidence |
|---|---|---|
| Containment: `002_rls_lockdown.sql`, `002b_storage_lockdown.sql` on production | Done (2026-12-10) | CONTAINMENT.md |
| Render services | **All suspended** (2026-12-17): `-098`, `-709`, `-710`, `-1-aclh` and the older `shamirsecurity` host answer HTTP 503 `suspend-by-user`. Auto-deploy *off* is not visible from outside: owner to confirm | HTTP checks |
| `001_additive.sql` on production | Executed manually; **verified PASS** 2026-12-15 19:39 UTC | §A.1 result |
| RLS / permission lockdown | **Verified PASS** (all 12 checks) | §A.1 result |
| Production backup + isolated restore test | **PASS** (backup `20261215-193909Z`, POST-MIGRATION-001). The earlier attempt `20261215-183758Z` failed only because of a tool defect, now fixed; both are kept | §A.1 result |
| Data encrypted with a `DATA_ENCRYPTION_KEY` | **0 rows**: fresh `JWT_SECRET` / `DATA_ENCRYPTION_KEY` may be generated | §A.1 result |
| `003_legacy_secret_cleanup.sql` | **Not run on production.** Rehearsed on the real backup 2026-12-17: PASS (§F.2). Needs the repair, affected-user remediation, a fresh verified backup and separate approval | §F |
| Production database audit | **PASS** 2026-12-17, read-only: all 6 tables (count + md5 + RLS) and the whole `public` schema, grants and functions are identical to backup `20261215-193909Z`; 11/11 permission checks; no orphaned or malformed rows | §F.2 |
| Legacy vault audit | 2026-12-17: 4 of 6 vaults (every vault that has entries) need the share2 repair; 2 are empty and cannot be opened with their current share. **No vault with entries passes the new app's Drive recovery until the repair** | §F.2 |
| `main` / `security/vercel-migration` | Both at `e16db3b` on 2026-12-17; later commits go to `security/vercel-migration` only until the gate (§B). Since `928464c`: documentation, the Search Console file, `semver` 6.3.2 (build-time), and `regions: ["bom1"]` | `git log` |
| Function region | **`bom1`** (Mumbai), next to both Supabase projects (staging ap-south-1; production confirmed by its pooler host, 2026-12-17); set per deployment by `vercel.json`, the project default is still `iad1`). From the default `iad1` every Supabase call got Cloudflare 526 and the backend failed closed | TESTING.md |
| Staging deployment | `dpl_BoBiBDCU…` (`15aa4da`, `bom1`) on the branch URL `shamirsecurity-git-secur-27df4b-…`; staging client, callback and database confirmed. Previous target `dpl_GaBEAi6…` (`d925227`) kept | TESTING.md |
| GitHub CI | Green on every release-branch commit | GitHub Actions |
| Public domain | Still serves the **previous** application (`/api/health` → 404). `main` pushes are *"Canceled by Ignored Build Step"* | HTTP check and GitHub commit status |
| Vercel project settings (§A.0) | Read through the Vercel CLI API, 2026-12-16: Ignored Build Step is `exit 0` (**every** Git build is skipped, on all branches); production branch `main`; Deployment Protection *Standard* (`all_except_custom_domains`), password protection off | `vercel api /v9/projects`, `vercel project protection` |
| Production domain | `shamirsecurity.vercel.app` → `dpl_Bh8SN…` (old `003188a`, 2026-04-05). Production builds of `928464c` and `a3bb79a` are CANCELED, never aliased; no production deployment of the new code exists | `vercel api` deployments + alias |
| Previews (incl. `git-main` alias) | Protected (redirect to Vercel login) | HTTP check 2026-12-15 |
| Production env vars (§A.4) | **Done and verified 2026-12-16** (see §A.4 result): exactly the six required, all Production-only; nine obsolete ones removed | `vercel env list` |
| Preview env vars | Six, all scoped to `security/vercel-migration`, staging values; not changed by this step. Note: Preview `JWT_SECRET`/`DATA_ENCRYPTION_KEY` were replaced on 2026-12-15 19:54–19:55 UTC (see §A.4 result) | `vercel env list` |
| Google OAuth (§A.5) | Done by the owner; the client ID and callback are confirmed only by the first production sign-in (§D) | owner |
| Supabase legacy API keys | **Deadline:** Supabase ends the legacy `anon`/`service_role` keys at the end of 2026. If Production still holds a legacy `service_role` key (starts with `eyJ`), **the released app stops working when Supabase ends them**, so this is a release-gate item (§B). Create the new keys, set Production (and Preview) `SUPABASE_SERVICE_ROLE_KEY` to the new `sb_secret_…` key (the app accepts it), then *disable the legacy keys*. That also invalidates the anon key in Git history and the possibly exposed server key (CONTAINMENT Step 4). Owner decision; not done. 2026-12-17: production has `sb_secret_` keys and one was used successfully for the audit (REST and Storage), but **which key type Vercel Production holds is still unverified**: the variable is Sensitive, last changed 2026-12-11 | Supabase docs: *Migrating to publishable and secret API keys* |
| Search Console verification file | Integrated (`frontend/public/google05f0b85c667049b9.html`); *Verify* after the production deployment | §A.5, §D |
| Browser acceptance tests on staging | Automated UI audit 72/72 (TESTING.md). Steps needing Google sign-in, an authenticator or Drive: **owner, §E** | TESTING.md |

**Branch rule:** `main` follows `security/vercel-migration` by fast-forward only
(`git push origin security/vercel-migration:main`; no merge, no force). While the current Ignored
Build Step is in place, a `main` push builds nothing, so production cannot be rebuilt with the old
Production variables.

**Free-tier limitation:** Supabase pauses a free project after one week without activity and can restore it
for up to one year. A paused database makes the app fail closed. Check the project is active before a
release, and after quiet weeks.

## A. Before deployment (owner, in this order)

### A.0 Read the Vercel project state (dashboard, read-only) — done 2026-12-16 (see §0)

Project `shamirsecurity`, scope `parikshith-b-bilchodes-projects`:

1. **Deployments**, filter Branch = `main`: confirm the `928464c` build shows *Canceled* (GitHub
   already reports "Canceled by Ignored Build Step"), and note any older Ready production deployment.
2. **Settings → Environments → Production**: *Branch Tracking* branch name.
3. **Settings → Git**: the **current Ignored Build Step command** (copy it as text; it is not secret)
   and whether the Git repository is connected.
4. **Settings → Deployment Protection**: *Standard Protection* (previews protected, production domain public).

Report the four answers (no values of any variable). **Any production deployment built before A.4
must never be promoted** (its functions carry the old environment).

### A.1 Production backup and migration-001 verification

Local tool (Git-ignored, never committed): `backups\tools\backup-post-001.ps1`. Needs Docker
Desktop. Run in your own PowerShell window:

```
powershell -ExecutionPolicy Bypass -File "P:\SHAMIRSECURITY\shamirsecurity\backups\tools\backup-post-001.ps1"
```

It prompts (hidden) for the production Session-pooler connection string, the production
service-role / `sb_secret_` key and a new backup passphrase (16+ characters, saved in your password
manager first). It refuses the staging project, works read-only against production, and writes to
`P:\SHAMIRSECURITY\shamirsecurity-backups\post-migration-001\<UTC>\` (outside the repository):

- `shamirsecurity-PRODUCTION-post-migration-001-<UTC>.bundle.enc`: AES-256-GCM, scrypt passphrase
- `manifest.json`: label, hashes, checks, counts, restore result; no secrets, no rows

Checks it performs (all read-only):

| Check | Expected |
|---|---|
| Migration 001 columns, `vault_accounts`, `sv_rate_limits`, `sv_rate_limit_hit`, `sv_rotate_vault` | present; `code_verifier` default dropped |
| RLS on every public table; no anon/authenticated table grants; no anon/authenticated/public policies in `public`/`storage`; no public bucket | PASS |
| `sv_` functions: not executable by anon/authenticated, executable by `service_role` | PASS |
| `service_role` can read every app table | PASS |
| Rows already encrypted with a `DATA_ENCRYPTION_KEY` | 0 (otherwise the existing key must be reused, see A.3) |
| Counts: vault users 6, entries 9, pending 13, recovery 5, TOTP 4, Storage objects 1 | match |
| Restore into an isolated (`--network none`) PostgreSQL: every table count + md5 + RLS, every Storage file sha256 | match |

This backup is **post-migration-001**. No pre-migration backup exists; do not describe it as one.
A count mismatch is investigated read-only; nothing is deleted or changed.

Equivalent manual cross-check in the SQL editor (read-only): `db/migrations/000_readonly_exposure_check.sql`
Query A (catalog only) and Query B (counts only).

#### A.1 result (2026-12-15, verified from the manifest)

Backup `P:\SHAMIRSECURITY\shamirsecurity-backups\post-migration-001\20261215-193909Z\`, label
*PRODUCTION backup created AFTER migration 001_additive.sql*, project `tacsrdvzgcsucparujcr`.
Both backup folders are kept read-only; the encrypted files stay outside the repository.

| Check | Result |
|---|---|
| Overall | **PASS** (backup verified, checks passed, counts match) |
| Migration 001 objects, RLS on all 6 public tables, grants, policies, buckets, `sv_` function rights | 12/12 PASS |
| Counts: vault users 6, entries 9, pending 13, recovery 5, TOTP 4, Storage objects 1 | all match |
| Restore (PostgreSQL 17, no network): 6/6 table fingerprints (row count + md5 + RLS) | all match; `pg_restore` exit 0, 0 error lines |
| Production unchanged during the dump (fingerprints before = after) | yes |
| Storage object (bucket `vault_shares`) | 0 bytes; production metadata size 0; content md5 = production eTag; sha256 of restored file matches; it is a Supabase `.emptyFolderPlaceholder`, not a share |
| Encrypted archive | SSBK1 format, sha256 `c95f2f68…008cd` = manifest; decrypted dump hash verified during the run |
| Rows encrypted with a data key | 0 |
| Production session defaults | PostgreSQL 17.6, `extra_float_digits=0`, `TimeZone=UTC` |

**Why attempt 1 (`20261215-183758Z`) failed:** production sessions default to `extra_float_digits=0`,
which prints `DOUBLE PRECISION` values rounded to 15 significant digits, while the restore container
prints them exactly. The tool hashed the printed text, so the three tables with float `created_at`
columns hashed differently although the data was identical. The tool now pins all output settings
(exact floats) on both sides; this was reproduced and regression-tested on synthetic data, including
detection of a 1-ulp float change, missing/extra rows, NULL/empty-string swaps and RLS changes. The
`shares` table (no float columns) has the same fingerprint in both attempts.

### A.2 Supabase server key (recommended)

Production → *Settings → API keys* → create a **secret** key (`sb_secret_…`) for Vercel production.
It is independent of the legacy JWT keys, so a later legacy-key rotation (CONTAINMENT Step 4) does
not break production.

### A.3 Generate production secrets (your own terminal, never in chat or logs)

Only if A.1 reported **0** rows encrypted with a data key. Otherwise stop: the existing
`DATA_ENCRYPTION_KEY` must be found and reused.

Each command copies the value straight to the clipboard, so it is never shown. First check that
*Settings → System → Clipboard → Clipboard history* and *Share across devices* are **off** (otherwise
the secrets are kept on the machine or synced; if they were on, clear the clipboard history afterwards):

```
backend\.venv\Scripts\python.exe -c "import secrets,subprocess;subprocess.run('clip',input=secrets.token_urlsafe(48).encode())"
backend\.venv\Scripts\python.exe -c "import subprocess;from cryptography.fernet import Fernet;subprocess.run('clip',input=Fernet.generate_key())"
```

After each one: paste into a new password-manager entry (`ShamirSecurity PROD JWT_SECRET` /
`… DATA_ENCRYPTION_KEY`), then paste into Vercel (A.4), then clear the clipboard. Values must
differ from the staging ones. `DATA_ENCRYPTION_KEY` must never change later without a re-encryption plan.

### A.4 Vercel Production environment variables

*Settings → Environment Variables*. Each variable targets **Production only**, type **Sensitive**.

| Variable | Value | Check |
|---|---|---|
| `SUPABASE_URL` | `https://tacsrdvzgcsucparujcr.supabase.co` | production ref; no `/rest/v1/`, no trailing path |
| `SUPABASE_SERVICE_ROLE_KEY` | the `sb_secret_…` key from A.2 (or the production service-role JWT) | the app refuses anon/publishable keys at startup |
| `GOOGLE_CREDENTIALS_JSON` | the **existing production** OAuth client JSON (project `shamirproject-485013`) | top-level key `web`; its `client_id` is the original production client |
| `JWT_SECRET` | from A.3 | ≥ 32 characters |
| `DATA_ENCRYPTION_KEY` | from A.3 | Fernet key |
| `FRONTEND_URL` | `https://shamirsecurity.vercel.app` | no trailing slash |

**Delete from Production** (the code does not use them, and the two `…REDIRECT_URI` ones would
override the callback with a stale Render URL): `GOOGLE_REDIRECT_URI`, `GOOGLE_RECOVERY_REDIRECT_URI`
(if present), `VITE_API_URL`, `SUPABASE_KEY`, `FLASK_SECRET_KEY`, `GOOGLE_CLIENT_ID`,
`GOOGLE_CLIENT_SECRET`, `GOOGLE_CREDENTIALS_B64`.

**Do not touch** the Preview variables (staging project `wwtkjipyemlxiiuytglf`, staging OAuth client).
No variable may be shared between Preview and Production.

Optional, normally unset: `BACKEND_URL` (defaults to `FRONTEND_URL`, same origin), `ALLOWED_ORIGINS`, `LOG_LEVEL`.

#### A.4 result (2026-12-16, Vercel CLI 69.2.0, account `parik-2006`)

| Variable | Production | Preview (`security/vercel-migration`) | Action | Verification |
|---|---|---|---|---|
| `SUPABASE_URL` | present, Config | present, Config | kept | read back: production `https://tacsrdvzgcsucparujcr.supabase.co`; preview `https://wwtkjipyemlxiiuytglf.supabase.co` |
| `SUPABASE_SERVICE_ROLE_KEY` | present, Sensitive | present, Sensitive | kept (owner decision) | not readable (Sensitive); `config_ok` after deployment rejects anon/publishable keys |
| `GOOGLE_CREDENTIALS_JSON` | present, Sensitive | present, Sensitive | kept (original production client) | not readable (Sensitive); confirmed by the first production sign-in (§D) |
| `FRONTEND_URL` | present | present | kept | read back: production `https://shamirsecurity.vercel.app`; preview = stable branch preview URL |
| `JWT_SECRET` | **added**, Sensitive | present, Sensitive | generated (64 chars, `secrets.token_urlsafe(48)`) | recovery copy verified; stored value proven byte-exact by the probe method |
| `DATA_ENCRYPTION_KEY` | **added**, Sensitive | present, Sensitive | generated (`Fernet.generate_key()`) | valid Fernet key; recovery copy verified; byte-exact as above |
| `FLASK_SECRET_KEY`, `SUPABASE_KEY`, `GOOGLE_CREDENTIALS_B64`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_CLIENT_ID`, `GOOGLE_REDIRECT_URI`, `GOOGLE_RECOVERY_REDIRECT_URI`, `VITE_API_URL`, `BACKEND_URL` | **removed** | never present | removed from Production only | absent from the listing; `BACKEND_URL` equalled the same-origin default (`backend/app.py`) |

- No variable is shared between environments; Development is empty.
- Values were sent through stdin, never in command arguments, files or output. A first attempt stored a
  leading U+FEFF (Windows PowerShell wrote UTF-8 with BOM to the CLI's stdin); both secrets were
  re-written with `--force` from the recovery copy using UTF-8 without BOM, after a probe variable
  confirmed byte-exact storage. Probe variables were deleted.
- Recovery copy (private, outside the repository): `P:\SHAMIRSECURITY\shamirsecurity-private\production-secrets.dpapi.json`
  (Windows DPAPI, readable only by the owner's Windows account on this machine). Move both values
  into the password manager with `copy-production-secret.ps1` in the same folder; the DPAPI file alone
  is not a durable backup.
- **Preview keys:** Preview `JWT_SECRET` and `DATA_ENCRYPTION_KEY` were replaced on 2026-12-15
  19:54–19:55 UTC (the other four Preview variables date from 2026-12-10). They are independent of
  the new production values. The existing preview build (`f184a2a`) still uses the previous staging
  keys; a future preview build would use the new ones, and staging rows encrypted with the old staging
  key (e.g. enrolled test authenticators) would then need re-enrolment.
- Deferred, not resolved: rotation of the existing production Supabase server key and the legacy JWT
  keys (CONTAINMENT Step 4).

### A.5 Google OAuth (project `shamirproject-485013`, original production client)

- [ ] *APIs & Services → Library*: **Google Drive API** enabled.
- [ ] *Credentials* → the original client, type **Web application**. **Authorized redirect URIs** add:
      `https://shamirsecurity.vercel.app/api/google/callback` and
      `https://shamirsecurity.vercel.app/api/recovery/callback`. Keep the Render URIs until §G.
- [ ] *Google Auth Platform → Branding*: app name **ShamirSecurity**; homepage
      `https://shamirsecurity.vercel.app/`; privacy `https://shamirsecurity.vercel.app/privacy`;
      terms `https://shamirsecurity.vercel.app/terms`; authorized domain `shamirsecurity.vercel.app`;
      support and developer email. **No logo** (it contains the Google Drive mark; no logo = no logo review).
- [ ] *Audience*: **External**. *Publish app → In production* (in Testing only listed users can sign in and refresh tokens expire after 7 days).
- [ ] *Data access* scopes exactly: `openid`, `.../auth/userinfo.email`, `.../auth/userinfo.profile`,
      `.../auth/drive.file`. All non-sensitive, so no security assessment.
- [ ] Brand verification (Google showing the app name) needs domain ownership: Google Search
      Console → *URL-prefix* property `https://shamirsecurity.vercel.app/` → **HTML file**. Send the
      file name and its one-line content (not secret); it is added to `frontend/public/`, ships with the
      release, and you click *Verify* once production is live. Limitation: on a free `vercel.app`
      subdomain this is the only available method (no DNS access); no domain is bought.
      **Integrated 2026-12-16:** `frontend/public/google05f0b85c667049b9.html` (53 bytes, exact content,
      no trailing newline), copied unchanged into `frontend/dist/` by the build. Vercel serves real
      `public/` files before the SPA rewrite (checked on preview `f184a2a` with other root files; a
      missing file falls back to `index.html`). Pending: production deployment, then *Verify* in Search Console.
- Do not modify the staging Google Cloud project or any NexusFlow credentials.

### A.6 Vercel *Settings → Git → Ignored Build Step*

```
if [ "$VERCEL_GIT_COMMIT_REF" = "main" ] || [ "$VERCEL_GIT_COMMIT_REF" = "security/vercel-migration" ]; then [ -f api/index.py ] && exit 1 || exit 0; else exit 0; fi
```

`exit 1` = build. Only the two release branches build, and only commits that contain the patched
backend (`api/index.py`), so the old vulnerable code cannot be rebuilt from Git. Never use
*Redeploy* on a deployment older than this release.

### A.7 Deployment Protection

Stays *Standard Protection*: previews need a Vercel login, the production domain is public.

## B. Release gate (GO / NO-GO)

Every row must be PASS, with evidence, before the owner's explicit approval.

| Gate | Evidence |
|---|---|
| Backup + isolated restore PASS | `manifest.json` `result: PASS` |
| Migration 001 + RLS/permission checks PASS; counts match | same manifest |
| A.0 answered; no production deployment built with old variables will be promoted | dashboard |
| Production variables set exactly as A.4; legacy ones deleted; Preview untouched | **PASS** 2026-12-16, §A.4 result |
| Production `SUPABASE_SERVICE_ROLE_KEY` is an `sb_secret_…` key, or the owner accepts in writing that a legacy key stops working at the end of 2026 | owner (key type only, never the value) |
| Every Render service suspended, auto-deploy off | HTTP 503 `suspend-by-user` on all four |
| OAuth A.5 done (redirect URIs, branding, published) | console |
| Ignored Build Step: currently `exit 0` (all Git builds skipped); production is staged with the CLI (§C), so A.6 can stay as is | `vercel api` |
| **Legacy-vault protection (found 2026-12-17): OPEN, blocks the release.** Vaults that existed before the containment need stronger protection than the app gives them today. Details are in the owner's private checklist | owner decision, then re-test |
| Staging browser tests §E done | owner confirmation |
| Backend + frontend regression green on the exact commit; GitHub CI green | TESTING.md, Actions |
| `main` and `security/vercel-migration` point to the same approved commit | `git rev-parse` |

Branch policy until the gate passes: documentation-only commits go to `security/vercel-migration`
only. At the gate, `main` is fast-forwarded to the approved commit (no merge commit, no force push).

## C. Production deployment (after approval)

1. Fast-forward `main` to the approved commit: `git push origin security/vercel-migration:main`.
   With the current Ignored Build Step (`exit 0`) this push builds nothing, so the production build
   is staged with the CLI (step 2). Do not switch to the A.6 command before the release is promoted:
   it would let the next `main` push build straight onto the public domain.
2. Staged production build (Vercel's documented method, free; the CLI is run with `npx`, nothing installed globally):
   ```
   git clone https://github.com/Parik-2006/shamirsecurity.git "%TEMP%\ss-release" && cd /d "%TEMP%\ss-release"
   git checkout <approved full sha>
   npx vercel@latest login
   npx vercel@latest link --scope parikshith-b-bilchodes-projects --project shamirsecurity
   npx vercel@latest deploy --prod --skip-domain
   ```
   A fresh clone, so no `.env`, `.venv` or backups are uploaded. The command prints a deployment URL
   that is built with the **Production** variables but not assigned to `shamirsecurity.vercel.app`.
   Never promote a deployment that was built before A.4.
3. Verify the staged deployment: `npx vercel@latest curl /api/health --deployment <url>` →
   `config_ok: true`; `/healthz` → `OK`; the deployment's `regions` is `["bom1"]`; the Google sign-in
   redirect uses the production client (project number `860023536683`) and
   `https://shamirsecurity.vercel.app/api/google/callback`. Reading the redirect needs one
   `/api/register/init` call with a throwaway username: it writes one `pending_registrations` row in
   production (no account, no Drive file; scrubbed after an hour) and is part of the deployment approval.
   A database error here (e.g. `RATE_LIMITER_UNAVAILABLE`) stops the release.
4. `npx vercel@latest promote <url>`; then set A.6 to the release command if it was held.
5. Run §D, then protect `main` on GitHub (free for public repositories): require the status checks
   `backend` and `frontend`, include administrators, block force pushes and deletion. Do **not** require
   a pull request: `main` moves by fast-forward to a commit whose checks already passed on
   `security/vercel-migration`, and GitHub accepts that push. Try one fast-forward to confirm.

## D. Production smoke test

Automated (Claude, public, read-only):
- [ ] `/`, `/privacy`, `/terms`, `/brand/logo-480.webp`, JS/CSS assets → 200 without login
- [ ] `/google05f0b85c667049b9.html` → 200, body exactly `google-site-verification: google05f0b85c667049b9.html` (not the SPA); then click *Verify* in Search Console
- [ ] `/healthz` → `OK`; `/api/health` → `{"status":"ok","config_ok":true}` (no other data)
- [ ] Security headers: `X-Content-Type-Options`, `Referrer-Policy`, `X-Frame-Options`,
      `Permissions-Policy`, `Strict-Transport-Security`; `/api/*` `Cache-Control: no-store`
- [ ] CORS: a foreign `Origin` gets no `Access-Control-Allow-Origin`
- [ ] Vault APIs without a token → 401; retired routes (`/api/login`, …) → 410
- [ ] Google redirect: production `client_id`, production callback
- [ ] A preview URL still redirects to the Vercel login

Owner (browser, one throwaway account `svtest-YYYYMMDD-1`, created only with approval):
- [ ] Register → Google → Drive `<username>_share1.txt` created → `local_share.enc` downloaded
- [ ] Unlock + TOTP enrolment (Google step-up) → add, view, copy, edit, delete an entry
- [ ] Same TOTP code twice → refused
- [ ] Recovery → new file works; *Sign out everywhere* ends a second tab's session
- [ ] **After the production repair (§F.1):** one existing (legacy) vault: unlock with its old `local_share.enc` (read-only check). Before the repair this fails with `KEY_MISMATCH`, which is expected
- [ ] Existing data intact: counts from §A.1 unchanged except the throwaway account

Then watch runtime logs for 48 h: 5xx, `redirect_uri_mismatch`, 429/503 spikes.

## E. Remaining browser acceptance tests on staging

Stable preview URL (Vercel login), test account only, staging data only. Automated equivalents
pass (TESTING.md); these confirm the real Google/Drive/authenticator path.

1. Vault: add 2 entries, edit one (service, username, password), delete the other, reload.
2. Sign out; unlock with password + `local_share.enc` + TOTP; reuse the same code within 30 s → refused; an expired code → refused.
3. Recovery (*Lost your local share?*) → same Google account → TOTP → new password → new file → unlock. Repeat once.
4. Recovery with a **different** Google account → refused, nothing changes.
5. Two tabs → *Sign out everywhere* in one → the other must unlock again.
6. *Rotate vault key* → TOTP + Google → new file. The old file fails (`KEY_MISMATCH`), the new one works, entries intact.
7. During a rotation, edit an entry in a second tab → rotation refused (`SV_ENTRIES_CHANGED`), edit preserved, retry succeeds.
8. Google Drive: one new `<username>_share1.txt` per rotation; the app sees no other files.
9. Tutorials: first visit shows the guide; next/back/arrow keys; Escape skips; *Help* replays.
10. Phone or narrow window, and one non-Chrome browser: homepage, unlock, MFA pages (incl. the Help button position), vault table, edit dialog usable.

## F. Fix-forward and maintenance (never Render, never the old deployment)

| Situation | Action |
|---|---|
| Release build fails | Nothing changes on the domain. Fix on the branch, re-verify on the preview, push again. |
| First release live but broken | No earlier patched production deployment exists. **Settings → Pause project** (fails closed; data safe). Fix forward on the branch, verify on the preview, redeploy, unpause. |
| A later release breaks | *Instant Rollback* to the previous **patched** production deployment. |
| Migration-001 problem | `001_additive_rollback.sql` only while no patched backend serves traffic. |
| Suspected key leak | Rotate that one secret in Supabase/Google, update the Production variable, redeploy. `DATA_ENCRYPTION_KEY` needs a re-encryption plan first. |

After a few stable days, delete production deployments older than the release (incl. `i5fe9jwf1`)
so they can never be promoted. *(approval)*

### F.1 Legacy audit, repair and the rehearsal of 003 (local tools, Git-ignored, in `backups\tools\`)

1. `rehearse.py` restores a verified encrypted backup into an isolated local PostgreSQL (data in RAM, no
   outside network), then runs the audit, the share2 repair, the `key_check` backfill and 003 there, and
   checks that kept data is unchanged and every proven vault still opens. It needs only the backup
   passphrase, never production access. `--self-test` uses synthetic data.
2. `legacy-audit-production.ps1` runs the same audit against production: read-only, or with `-Apply`
   (separate approval) the repair and backfill.
3. `backup-post-001.ps1 -Stage pre-migration-003` takes the fresh backup once the release has changed the
   counts; the full restore comparison stays mandatory.

The audit acts on a stored legacy key only if it decrypts every entry and no verifier contradicts it.
Before 2026-12-17 it did not check this: run after an owner had rotated their key, `--repair-rotated`
would have put share2 back on the old key and locked them out. There is no record of a write-mode run;
`vault_accounts` was still empty in the 2026-12-15 backup.

### F.2 Audit and rehearsal result (2026-12-17)

Tools (local, Git-ignored): `audit-and-rehearse.ps1` runs `production_audit.py` (one `READ ONLY` transaction that
ends in `ROLLBACK`, HTTP limited to GET) and then `rehearse.py`; `repair_diagnosis.py` reads only the backup.

| Step, on the isolated restore of `20261215-193909Z` | Result |
|---|---|
| Checksum, decryption, dump hash, restore | all match the manifest; the run stops if they do not |
| 003 without the approval date / before the backfill | refused, nothing changed |
| share2 repair + `key_check` backfill | 4 `shares.share_data` values changed, 4 `vault_accounts` rows added, nothing else; a second run repairs nothing |
| Vaults that open with the original file and with the Drive share | 0 of 4 before, 4 of 4 after; all 9 entries decrypt |
| 003 with a forced error before `COMMIT` | rolled back completely |
| 003 | 13 `pending_registrations` and 5 `recovery_sessions` rows deleted; shares, entries, TOTP, `vault_accounts`, schema and grants unchanged; a second run changes nothing |
| `anon` / `authenticated` over HTTP (28 calls), before and after | all refused, `42501` |
| Restore of the backup after 003 | identical to the manifest |
| Vaults whose owner rotated the key (simulated, 4) | `KEY_ROTATED`; repair and backfill write nothing |

**Cause of the mismatches:** each was made by a completed recovery in the old app, which replaced share2 but
not the Drive share. The share read from Drive during those recoveries equals the original, so after the
repair both the original file and Drive recovery work (computed from the stored shares; no real Drive was contacted). **Limit of the repair:** it retires the newer file the
old recovery handed out. From `003188a` on, that file had a hidden random password and was already unusable.
Before it, the user chose the password, so one such file may work today; that owner is told to use the
original file or Drive recovery.

**Order:** release, then repair and backfill (approval), then the legacy-vault check in §D, then user
notification, fresh backup, 003. After 003 the repair is only possible from the backup. Run `rehearse.py` again on
that fresh backup first: it will also hold rows written by the new app, which this rehearsal did not cover.

**What "identical to the backup" proves:** nothing changed since 2026-12-15. Integrity before the containment
(2026-12-10) cannot be proven, because the anon key could write then.

`003_legacy_secret_cleanup.sql` runs only after: the release is live, the affected-user
remediation (CONTAINMENT Step 3) is under way, a fresh verified backup exists, and a separate approval.

## G. Render retirement (after 7 stable days; each step a separate approval)

1. Remove the Render redirect URIs from the production OAuth client.
2. Delete the suspended Render services (they only ever held the anon key; nothing to migrate).
3. Update the GitHub *Website* field and shared links to `https://shamirsecurity.vercel.app`.
4. Separate decisions: legacy Supabase JWT key rotation (CONTAINMENT Step 4), old branch previews,
   the unused `parikshith18/shamirsecurity` Vercel project (verify it first).
