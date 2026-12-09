# Deployment: Vercel (frontend + Python functions), Supabase, Google Drive, ₹0

Target: **one Vercel Hobby project** serving the Vite SPA from the CDN and the Flask
app as a Python Function at `/api/*` (same origin). Existing Supabase project and
existing Google OAuth client. Render gets retired after a verified cutover.

Everything below that changes a live system is an **approval gate**. Nothing here has
been executed.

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
| `SUPABASE_URL` | `https://<ref>.supabase.co` | existing project |
| `SUPABASE_SERVICE_ROLE_KEY` | Supabase **secret** key (`sb_secret_…`) | mark **Sensitive**. The anon key is rejected |
| `JWT_SECRET` | `python -c "import secrets;print(secrets.token_urlsafe(48))"` | different per environment |
| `DATA_ENCRYPTION_KEY` | `python -c "from cryptography.fernet import Fernet;print(Fernet.generate_key().decode())"` | **same value in Preview and Production** (shared DB). Never rotate without a re-encryption plan. Store a copy in your password manager |
| `GOOGLE_CREDENTIALS_JSON` | the existing OAuth client JSON | **same client** as Render (Drive `drive.file` visibility depends on it) |
| `FRONTEND_URL` | Preview: stable branch URL (below). Production: `https://<project>.vercel.app` | origin only, no path |
| `ALLOWED_ORIGINS` | optional, comma-separated | not needed for same-origin |
| `VITE_API_URL` | leave **unset** | same origin |

## 3. Google OAuth (existing client, no new client)

Google Cloud Console → APIs & Services → Credentials → *existing* OAuth 2.0 Client →
**Authorized redirect URIs**: **add** (don't remove the Render ones yet):

```
https://<project>-git-security-vercel-migration-<team-slug>.vercel.app/api/google/callback
https://<project>-git-security-vercel-migration-<team-slug>.vercel.app/api/recovery/callback
https://<project>.vercel.app/api/google/callback
https://<project>.vercel.app/api/recovery/callback
```

Google doesn't accept wildcards, so previews must use the **stable branch URL**, not
per-deployment URLs. **Test only on the stable branch URL.** The registration/recovery
nonce lives in that origin's sessionStorage, and callbacks return to `FRONTEND_URL`.
Don't copy `GOOGLE_REDIRECT_URI` / `GOOGLE_RECOVERY_REDIRECT_URI` from Render: leave them
unset so they derive from `BACKEND_URL`/`FRONTEND_URL`. If the consent screen is in *Testing*, add the test Google
accounts as test users.

## 4. Private preview plan

Precondition: **the containment in CONTAINMENT.md is done** (server key on Render, RLS
locked). The preview talks to the production database.

1. *(approval)* Apply `db/migrations/001_additive.sql` (additive only; Render keeps working).
   Then re-run section 5 of `000` and confirm the new columns exist.
2. *(approval)* Push branch `security/vercel-migration` to GitHub (not `main`).
3. *(approval)* Import the repo in Vercel (Hobby). Framework preset: **Other** (vercel.json
   decides). Root directory: repo root. Keep **Deployment Protection → Vercel
   Authentication ON** for previews, which makes the preview private. Google redirects
   are ordinary browser navigations, so signed-in team members pass through.
4. Set the Preview env vars (§2) with `FRONTEND_URL` = the stable branch URL. Redeploy.
5. Checks on the preview:
   - `GET /healthz` → `OK`. `GET /api/health` → `{"config_ok": true}`.
   - **Confirm Flask sees the original path**: `POST /api/unlock/verify-share` with `{}`
     must return a JSON 400 from Flask, not a 404.
   - Deep link `/download-share` serves the SPA.
6. Functional tests with **new throwaway usernames** (`svtest-YYYYMMDD-n`) and a dedicated
   Google test account. Never reuse a real username:
   1. Register → Google → Drive file created → download share → add 2 entries.
   2. Log out → unlock → enrol authenticator → vault shows the entries.
   3. Unlock again (the same code twice must fail).
   4. Recovery with a new password → download → unlock with the new file. Unlock with
      the **original** file must still work. Recover a second time.
   5. Recovery from a *different* Google account must fail with "not the linked account".
   6. Re-register the same username must return "not available".
   7. A legacy test account created earlier on Render: unlock on the preview, re-enrol TOTP.
7. Clean up test users afterwards *(approval: DB delete limited to `svtest-%` usernames,
   plus their Drive files in the test Google account)*.

## 5. Production cutover checklist

- [ ] Containment done and verified (000 check clean).
- [ ] `001` applied. Preview tests §4.6 all pass on the exact commit being promoted.
- [ ] `python -m pytest` green (108 tests) and `npm run build` green on that commit.
- [ ] Production env vars set (§2). `DATA_ENCRYPTION_KEY` identical to Preview.
- [ ] Production redirect URIs added to the OAuth client.
- [ ] Render auto-deploy is **off** (CONTAINMENT step 1). Otherwise merging to `main`
      redeploys Render with new code it has no env vars for.
- [ ] Merge `security/vercel-migration` → `main` *(approval)*, then **promote** the tested
      deployment *(approval)*. Smoke test: `/api/health`, then a throwaway register + unlock.
- [ ] Update every public link (README, GitHub "website", anything shared) to the Vercel URL.
- [ ] Put the old Render frontend in maintenance: its old code is vulnerable at the app layer
      (S3–S9), so don't leave it reachable for longer than needed.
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
| RLS lockdown breaks a backend | Fix that backend's key. `002_rls_lockdown_rollback.sql` re-opens the vulnerability and is emergency-only |

Verify the rollback path once on the preview before cutover: deploy a second preview,
then use Vercel's "Promote/Redeploy" on the first one and confirm `/api/health`.

## 7. Render retirement (after 7 stable days, with approval)

1. Remove the Render redirect URIs from the OAuth client.
2. Rotate/disable the legacy Supabase JWT keys (anon + service_role). Only now: Render used them.
3. Delete the Render web services (`-098`, `-709`, `-710`, `-1-aclh` if present) and
   their env vars (they hold the server key after containment).
4. `backend/Procfile` was already removed on this branch (Vercel doesn't use it). Render
   keeps running its last deployed build until it's deleted, because auto-deploy is off.

## 8. Local development

```
py -3.12 -m venv backend/.venv
backend/.venv/Scripts/pip install -r backend/requirements.txt -r backend/requirements-dev.txt
backend/.venv/Scripts/python -m pytest            # from backend/
# run against a NON-production Supabase project only:
set env vars (backend/.env.example) and: backend/.venv/Scripts/python backend/app.py   # :8080
cd frontend && npm ci && npm run dev               # :3000, proxies /api → :8080
```
