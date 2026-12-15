# Production release runbook

The single ordered runbook for taking the patched application live on
`https://shamirsecurity.vercel.app`. Background: [DEPLOYMENT.md](DEPLOYMENT.md),
[SECURITY.md](SECURITY.md), [CONTAINMENT.md](CONTAINMENT.md), test evidence: [TESTING.md](TESTING.md).

## 0. Current status (2026-12-15)

**The new application is NOT live in production.** Everything that can be done without the
owner's credentials is done; the remaining steps are owner actions behind approval gates.

| Item | Status | Evidence |
|---|---|---|
| Containment: `002_rls_lockdown.sql`, `002b_storage_lockdown.sql` on production | Done (2026-12-10) | CONTAINMENT.md |
| Render services | Suspended, auto-deploy off | CONTAINMENT.md |
| `001_additive.sql` on production | **Executed manually; post-migration verification pending** | Verified by the backup tool (§A.1) |
| Production backup + restore test | **Pending.** Attempt 1 (2026-12-15): all production checks and counts PASS; restore comparison FAIL on the three `DOUBLE PRECISION` tables. Cause: a defect in the tool's fingerprint (float output depended on the session's `extra_float_digits`), reproduced locally and fixed; that backup is kept, unverified. Re-run pending | §A.1 |
| `003_legacy_secret_cleanup.sql` | **Not run.** Needs affected-user remediation, a verified backup and separate approval | §F |
| `main` / `security/vercel-migration` | `main` was fast-forwarded to the release (`928464c`) on 2026-12-11; later documentation-only commits are on `security/vercel-migration` only (§B) | `git log` |
| GitHub CI on the release commit | Green (runs #9 and #10 on `928464c`) | GitHub Actions |
| Public domain | Still serves the **previous** application (`/api/health` → 404). The push of `main` did **not** change it: Vercel reported it *"Canceled by Ignored Build Step"* | HTTP check and GitHub commit status, 2026-12-15 |
| Previews (incl. `git-main` alias) | Protected (redirect to Vercel login) | HTTP check 2026-12-15 |
| Production env vars, OAuth consent screen, Ignored Build Step | **Pending** owner dashboard work (§A.2–A.7) | |
| Browser acceptance tests on staging | Partly done; remaining list in §E | TESTING.md |

**Why `main` is held back:** the 2026-12-11 `main` build was skipped by the project's current
*Ignored Build Step*, whose exact command is not yet confirmed (§A.0). Until it is, nothing more is
pushed to `main`: if that command lets a later commit through, production would be built with the old
Production variables. After §A.0/A.6, `main` is fast-forwarded with
`git push origin security/vercel-migration:main` (no merge, no force).

## A. Before deployment (owner, in this order)

### A.0 Read the Vercel project state (dashboard, read-only)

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
powershell -ExecutionPolicy Bypass -File "P:\New folder\shamirsecurity\backups\tools\backup-post-001.ps1"
```

It prompts (hidden) for the production Session-pooler connection string, the production
service-role / `sb_secret_` key and a new backup passphrase (16+ characters, saved in your password
manager first). It refuses the staging project, works read-only against production, and writes to
`P:\New folder\shamirsecurity-backups\post-migration-001\<UTC>\` (outside the repository):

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
| Production variables set exactly as A.4; legacy ones deleted; Preview untouched | dashboard list (names only) |
| OAuth A.5 done (redirect URIs, branding, published) | console |
| Ignored Build Step A.6 set | dashboard |
| Staging browser tests §E done | owner confirmation |
| Backend + frontend regression green on the exact commit; GitHub CI green | TESTING.md, Actions |
| `main` and `security/vercel-migration` point to the same approved commit | `git rev-parse` |

Branch policy until the gate passes: documentation-only commits go to `security/vercel-migration`
only. At the gate, `main` is fast-forwarded to the approved commit (no merge commit, no force push).

## C. Production deployment (after approval)

1. Fast-forward `main` to the approved commit: `git push origin security/vercel-migration:main`.
   With A.6 in place this Git build of `main` would go **straight to the public domain**, so first
   decide: either let it (then skip to step 4, the build is verified live), or, preferred, keep A.6
   blocking `main` for this one push and stage the build with the CLI (step 2).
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
   `config_ok: true`; `/healthz` → `OK`; the Google sign-in redirect uses the production client and
   `https://shamirsecurity.vercel.app/api/google/callback`.
4. `npx vercel@latest promote <url>`; then set A.6 to the release command if it was held.
5. Run §D. Turn on GitHub branch protection for `main` afterwards (requires a PR and the `backend`
   and `frontend` checks; doing it earlier would block the fast-forward).

## D. Production smoke test

Automated (Claude, public, read-only):
- [ ] `/`, `/privacy`, `/terms`, `/brand/logo-480.webp`, JS/CSS assets → 200 without login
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
- [ ] One existing (legacy) vault: unlock with its old `local_share.enc` (read-only check)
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

`003_legacy_secret_cleanup.sql` runs only after: the release is live, the affected-user
remediation (CONTAINMENT Step 3) is under way, a fresh verified backup exists, and a separate approval.

## G. Render retirement (after 7 stable days; each step a separate approval)

1. Remove the Render redirect URIs from the production OAuth client.
2. Delete the suspended Render services (they only ever held the anon key; nothing to migrate).
3. Update the GitHub *Website* field and shared links to `https://shamirsecurity.vercel.app`.
4. Separate decisions: legacy Supabase JWT key rotation (CONTAINMENT Step 4), old branch previews,
   the unused `parikshith18/shamirsecurity` Vercel project (verify it first).
