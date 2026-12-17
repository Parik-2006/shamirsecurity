# Deployment: Vercel (frontend + Python functions), Supabase, Google Drive, ₹0

Target: **one Vercel Hobby project** serving the Vite SPA from the CDN and the Flask
app as a Python Function at `/api/*` (same origin). Existing Supabase project and
existing Google OAuth client. Render gets retired after a verified cutover.

Everything below that changes a live system is an **approval gate**.

**Status (2026-12-15):** staging isolation (§4a) and the protected preview (§4) are in place and
working. In production, containment (`002`/`002b`) and `001` have been applied and the production
environment variables are set. Render is only partly suspended (RELEASE.md §0). The production
deployment is **not done yet**: the public domain still serves the previous application. The current, ordered checklist is
[RELEASE.md](RELEASE.md); §5 below is the summary.

## 0. Free-tier fit

| Service | Plan | Fits because |
|---|---|---|
| Vercel | Hobby (free, non-commercial) | Static SPA + one Python function. `maxDuration` 30 s. Python 3.12 (Vercel default) |
| Supabase | Existing project | No new paid features. RLS, one SQL function and two small tables |
| Google | Existing OAuth client, `drive.file` scope | Unchanged client; only two redirect URIs added |

Hobby is for **non-commercial** use. If the project becomes commercial, Vercel Pro is required.

## 1. Repository layout used by Vercel

```
vercel.json            build: npm ci/build in frontend/, output frontend/dist
                       rewrites: /api/* and /healthz → api/index.py; everything else → index.html
.python-version        3.12
requirements.txt       pinned (identical to backend/requirements.txt)
api/index.py           exports `app` from backend/app.py
backend/app.py         Flask application
frontend/              Vite + React (VITE_API_URL empty → same origin)
```

## 2. Environment variables (Vercel → Project → Settings → Environment Variables)

Set for **Preview** and **Production** separately. All are server-side. None may start
with `VITE_` (that would ship them to the browser). Never put them in `vercel.json`.

| Name | Value | Notes |
|---|---|---|
| `SUPABASE_URL` | Production: `https://<prod-ref>.supabase.co`. Preview: the **staging** project (§4a) | never point Preview at production |
| `SUPABASE_SERVICE_ROLE_KEY` | Supabase **secret** key (`sb_secret_…`) | mark **Sensitive**. The anon key is rejected |
| `JWT_SECRET` | `python -c "import secrets;print(secrets.token_urlsafe(48))"` | **different** per environment |
| `DATA_ENCRYPTION_KEY` | `python -c "from cryptography.fernet import Fernet;print(Fernet.generate_key().decode())"` | **different** per environment (each has its own database). Production's value must never change without a re-encryption plan; keep a copy in your password manager |
| `GOOGLE_CREDENTIALS_JSON` | Production: the **existing** OAuth client JSON (Drive `drive.file` visibility depends on it). Preview: a separate **staging** OAuth client (§4a) | |
| `FRONTEND_URL` | Preview: stable branch URL (below). Production: `https://<project>.vercel.app` | origin only, no path |
| `ALLOWED_ORIGINS` | optional, comma-separated | not needed for same-origin |
| `VITE_API_URL` | leave **unset** | same origin |

## 3. Google OAuth (existing client for production; separate staging client)

Google Cloud Console → APIs & Services → Credentials → OAuth 2.0 Client →
**Authorized redirect URIs**: **add** (don't remove the Render ones yet):

```
https://shamirsecurity-git-secur-27df4b-parikshith-b-bilchodes-projects.vercel.app/api/google/callback
https://shamirsecurity-git-secur-27df4b-parikshith-b-bilchodes-projects.vercel.app/api/recovery/callback
https://shamirsecurity.vercel.app/api/google/callback
https://shamirsecurity.vercel.app/api/recovery/callback
```

(The branch alias is shortened by Vercel because the full name exceeds 63 characters; read
it from the latest branch deployment's aliases if the project or branch changes.)

The two preview URIs go on the **staging OAuth client**, which lives in a **separate Google
Cloud project** (§4a), never on the production client. The production client gets only the two production URIs. TOTP
enrolment and key rotation reuse `/api/recovery/callback`, so no other URI is needed.

Google doesn't accept wildcards, so previews must use the **stable branch URL**, not
per-deployment URLs. **Test only on the stable branch URL.** The registration/recovery
nonce lives in that origin's sessionStorage, and callbacks return to `FRONTEND_URL`.
Don't copy `GOOGLE_REDIRECT_URI` / `GOOGLE_RECOVERY_REDIRECT_URI` from Render: leave them
unset so they derive from `BACKEND_URL`/`FRONTEND_URL`. If the consent screen is in *Testing*, add the test Google
accounts as test users.

## 4a. Staging isolation (free)

Preview deployments must never touch production data or credentials.

| | Production | Staging (Preview) |
|---|---|---|
| Supabase | existing project | a **second free project** (check the free active-project limit of the owning account; pause it when idle). Bootstrap: run `db/staging/staging_bootstrap.sql`, then `001`, `002`, `002b` (the `db/test` stub is for local Postgres only) |
| Supabase key | `sb_secret_…` of production | `sb_secret_…` of staging |
| `JWT_SECRET` / `DATA_ENCRYPTION_KEY` | production values | separate values |
| Google OAuth | existing client, existing Google Cloud project | a **separate Google Cloud project** (free) with the Google Drive API enabled, its own consent screen in **Testing** mode (test account added as a test user) and a staging OAuth client holding only the preview redirect URIs |
| Google account | real users | one dedicated **test Google account** |

Consequence: the preview proves the code against the same schema, but **not** against
real legacy rows. Production compatibility relies on the fixture tests (generated from the
unmodified `main` code) plus one throwaway account right after cutover.

## 4. Private preview plan

Precondition: CONTAINMENT.md Step 1 has run, and Path A or B was chosen. The preview
uses the **staging** project (§4a), never production.

1. *(approval)* Create the staging Supabase project, run the bootstrap (§4a), and create
   the staging OAuth client.
2. *(approval)* Push branch `security/vercel-migration` to GitHub (not `main`).
3. *(approval)* Import the repo in Vercel (Hobby). Framework preset: **Other** (vercel.json
   decides). Root directory: repo root. Keep **Deployment Protection → Vercel
   Authentication ON** for previews, which makes the preview private. Google redirects
   are ordinary browser navigations, so signed-in team members pass through.
4. Set the Preview env vars (§2, staging values) with `FRONTEND_URL` = the stable branch URL. Redeploy.
5. Checks on the preview:
   - `GET /healthz` → `OK`. `GET /api/health` → `{"config_ok": true}`.
   - **Confirm Flask sees the original path**: `POST /api/unlock/verify-share` with `{}`
     must return a JSON 400 from Flask, not a 404.
   - Deep link `/download-share` serves the SPA.
   - **Client IP header:** send `X-Forwarded-For: 1.2.3.4` and `X-Real-IP: 1.2.3.4`
     from your machine to a rate-limited endpoint 11 times with a wrong password. If it
     is still throttled after you change the spoofed value, Vercel overwrites these
     headers (expected). Rate limiting depends on this.
6. Functional tests with **throwaway usernames** (`svtest-YYYYMMDD-n`) and the test Google account:
   1. Register → Google → Drive file created → download share → add 2 entries.
   2. Sign out → unlock → "Need to setup QR code?" → **Google confirmation** → scan →
      code → vault shows the entries.
   3. Unlock again (the same code twice must fail).
   4. Recovery with a new password → download → unlock with the new file. Unlock with
      the **original** file must still work. Recover a second time.
   5. Recovery or authenticator setup from a *different* Google account must fail.
   6. Re-register the same username must return "not available".
   7. Vault → Security → **Sign out everywhere**: another open tab's vault must ask to unlock again.
   8. Vault → Security → **Rotate vault key**: entries still readable; the old
      `local_share.enc` now fails with KEY_MISMATCH; the new file works; recovery still works.
7. Clean up test users when done. This is staging, so the staging project can simply be paused or reset.

## 5. Production cutover checklist

The ordered, step-by-step version for this release is [RELEASE.md](RELEASE.md).

- [x] Containment done and verified (000 Query A clean).
- [ ] All Render services **suspended**, auto-deploy off (2026-12-17: only `-098` is).
- [x] `001` applied to production *(executed manually; verified PASS with an encrypted, restore-tested backup on 2026-12-15: RELEASE.md §A.1)*. Re-run Query A: `vault_accounts`, `sv_rate_limits`,
      new columns present; `anon_executable_functions` lists no `sv_` function. (Supabase's own
      `rls_auto_enable` may appear: it `RETURNS event_trigger`, so Postgres refuses to call it directly
      and it can't be invoked through the API. It's harmless.)
- [ ] Preview tests §4.6 all pass on the commit being promoted, or on one whose deployed files are identical:
      `git diff --stat <tested> <release> -- . ":!docs" ":!README.md" ":!backend/tests" ":!backend/scripts"` prints nothing
      (those paths are not part of the running app).
- [ ] `python -m pytest` green (including the Postgres migration tests) and `npm run build` green on that commit.
- [x] Production env vars set (§2, production values; never the staging ones). Done 2026-12-16, RELEASE.md §A.4.
- [x] Remove the legacy Production vars from the original project **before** promoting:
      `GOOGLE_REDIRECT_URI` (if set, the app uses it instead of `<FRONTEND_URL>/api/google/callback`,
      so a stale Render value would break sign-in), `GOOGLE_RECOVERY_REDIRECT_URI` (same, for recovery),
      `VITE_API_URL` (would point the browser at Render),
      and the unused `SUPABASE_KEY`, `FLASK_SECRET_KEY`, `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`,
      `GOOGLE_CREDENTIALS_B64`. Every var must target one environment only (no shared Preview/Production).
- [ ] Production redirect URIs added to the **existing** OAuth client.
- [ ] Production consent screen (existing project, *approval*): App name matches the homepage,
      homepage `https://shamirsecurity.vercel.app/`, privacy `…/privacy`, terms `…/terms`,
      authorized domain `shamirsecurity.vercel.app`, support/developer email set. All requested scopes
      (`openid`, `userinfo.email`, `userinfo.profile`, `drive.file`) are non-sensitive, so only brand
      verification applies. Consider dropping the unused `userinfo.email`/`userinfo.profile` first.
- [x] `main` fast-forwarded to the release commit `928464c` (2026-12-11). The public domain did
      **not** change; find out why before any further push to `main` (RELEASE.md §A.0).
- [ ] A **new** production build made after the production variables are set, verified, then
      **promoted** *(approval)*. Never promote a build made with the old variables. Smoke test: RELEASE.md §D.
- [ ] Update every public link (README, GitHub "website", anything shared) to the Vercel URL.
- [ ] Monitor Vercel runtime logs for 48 h (5xx, `redirect_uri_mismatch`, 429/503 spikes).

## 6. Rollback strategy (never to Render)

The pre-fix Render deployment is **not** a rollback target. It's vulnerable, and it
can't read data written by the new code: v2 `local_share.enc` files and encrypted TOTP
secrets for newly enrolled users.

| Situation | Rollback |
|---|---|
| A later production deploy misbehaves | Vercel → Deployments → previous **patched** production deployment → *Instant Rollback* |
| The very first promotion misbehaves | No earlier patched production deploy exists. **Pause the Vercel project** (fails closed: users see an error, data is safe), fix forward on the branch, redeploy the preview, re-run §4.6, promote again |
| Additive migration problem | `001_additive_rollback.sql`, only while no patched backend serves traffic |
| RLS lockdown "breaks" Render | Expected: Render stays suspended. Never give it the service key. `002_rls_lockdown_rollback.sql` re-opens the vulnerability; it is not a rollback for anything |

Verify the rollback path once on the preview before cutover: deploy a second preview,
then use Vercel's "Promote/Redeploy" on the first one and confirm `/api/health`.

## 7. Render retirement (after 7 stable days, with approval)

1. Remove the Render redirect URIs from the OAuth client.
2. Legacy Supabase JWT key rotation is its own approval (CONTAINMENT Step 4); it does not wait for this.
3. Delete the suspended Render services (`-098`, `-709`, `-710`, `-1-aclh` if present).
   They only ever held the anon key.
4. `backend/Procfile` was already removed on this branch (Vercel doesn't use it). Render
   keeps running its last deployed build until it's deleted, because auto-deploy is off.

## 8. Local development

```
py -3.12 -m venv backend/.venv
backend/.venv/Scripts/pip install -r backend/requirements.txt -r backend/requirements-dev.txt
backend/.venv/Scripts/python -m pytest            # from backend/
# run against a NON-production Supabase project only:
set env vars (backend/.env.example) and: backend/.venv/Scripts/python backend/app.py   # :8080
cd frontend && npm ci && npm test && npm run lint && npm run build
cd frontend && npm run dev                        # :3000, proxies /api → :8080
```
