# Production release runbook: `security/vercel-migration` → `main`

Status: **prepared, waiting for approval.** Nothing below has been run against production.
Background and reasons are in [DEPLOYMENT.md](DEPLOYMENT.md) §5–§7 and [SECURITY.md](SECURITY.md).

- Project: the original Vercel project `shamirsecurity` (Hobby, ₹0). Domain: `shamirsecurity.vercel.app`, which stays.
- Live today: the old vulnerable `main` (deployment `i5fe9jwf1`, commit `003188a`). **It is never a rollback target.**
- `main` fast-forwards to the branch (no merge commit, no conflicts).

## A. Before the merge (owner actions, in this order)

0. **Precondition: containment is already in place** (DEPLOYMENT §5, CONTAINMENT.md): `002_rls_lockdown.sql`
   and `002b_storage_lockdown.sql` applied to production, and Render suspended with auto-deploy off.
   If any of these is not done, stop here: it comes first.
1. **Supabase (production): run `db/migrations/001_additive.sql`** in the SQL editor. It only adds
   tables, columns and functions; no data is changed or deleted. Then re-run
   `000_readonly_exposure_check.sql` (Query A) and check that `vault_accounts`, `sv_rate_limits`
   and the new columns exist, that `anon_executable_functions` lists no `sv_` function, **and**
   that the RLS lockdown still holds (RLS enabled, no anon/authenticated grants on the app tables).
   Do **not** run `003_legacy_secret_cleanup.sql`: that needs its own approval later.
2. **Generate production secrets in your own terminal** and save copies in your password manager:
   ```
   python -c "import secrets;print(secrets.token_urlsafe(48))"                                   # JWT_SECRET
   python -c "from cryptography.fernet import Fernet;print(Fernet.generate_key().decode())"      # DATA_ENCRYPTION_KEY
   ```
   `DATA_ENCRYPTION_KEY` must never change afterwards without a re-encryption plan.
3. **Recommended:** create a new Supabase **secret** key (`sb_secret_…`) for production
   (Settings → API keys) instead of the legacy `service_role` JWT.
4. **Vercel → Settings → Environment Variables, Production only** (each marked Sensitive):

   | Set | Value |
   |---|---|
   | `SUPABASE_URL` | `https://<prod-ref>.supabase.co` (no `/rest/v1/`) |
   | `SUPABASE_SERVICE_ROLE_KEY` | the new `sb_secret_…` key (or the existing service-role key) |
   | `JWT_SECRET`, `DATA_ENCRYPTION_KEY` | from step 2 |
   | `GOOGLE_CREDENTIALS_JSON` | the **existing production** OAuth client JSON (already set) |
   | `FRONTEND_URL` | `https://shamirsecurity.vercel.app` |

   **Delete** these Production vars: `GOOGLE_REDIRECT_URI`, `VITE_API_URL`, `SUPABASE_KEY`,
   `FLASK_SECRET_KEY`, `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_CREDENTIALS_B64`.
   (A stale `GOOGLE_REDIRECT_URI` or `VITE_API_URL` would send sign-in or the browser to Render.)
   Leave the 6 Preview vars as they are.
5. **Google Cloud project `shamirproject-485013` → the existing production OAuth client →
   Authorized redirect URIs**: add
   `https://shamirsecurity.vercel.app/api/google/callback` and
   `https://shamirsecurity.vercel.app/api/recovery/callback`. Keep the Render URIs until §D.
6. **OAuth consent screen (same project)**: App name *ShamirSecurity*, homepage
   `https://shamirsecurity.vercel.app/`, privacy `…/privacy`, terms `…/terms`, authorized
   domain `shamirsecurity.vercel.app`, support and developer email. **Do not upload the logo**:
   it shows the Google Drive mark, which Google's branding rules do not allow, and with no logo
   no logo review is needed. Scopes (`openid`, `userinfo.email`, `userinfo.profile`, `drive.file`) are
   all non-sensitive, so *Publish app → In production* needs no security assessment. Without
   publishing, only listed test users can sign in and refresh tokens expire after 7 days.
   Brand verification (Google showing the app name) also requires proving you own the
   homepage domain: in [Google Search Console](https://search.google.com/search-console) add a
   *URL-prefix* property `https://shamirsecurity.vercel.app/` and choose **HTML file**. Send me
   the file (its name and one-line content are not secret). I add it to `frontend/public/`
   so it ships with the release, and you click *Verify* once production is live.
7. **Vercel → Settings → Git → Ignored Build Step**: replace the command with
   ```
   if [ "$VERCEL_GIT_COMMIT_REF" = "main" ] || [ "$VERCEL_GIT_COMMIT_REF" = "security/vercel-migration" ]; then [ -f api/index.py ] && exit 1 || exit 0; else exit 0; fi
   ```
   (`exit 1` = build). Only `main` and the migration branch build, and only commits that contain
   the patched backend (`api/index.py`), so the old vulnerable code can never be rebuilt from Git.
   `parik`, `uiux`, `parik3` and every other branch stay blocked. Do not use *Redeploy* on any
   deployment older than this release.
8. Confirm **Deployment Protection** stays *Standard Protection* (previews need Vercel login;
   the production domain is public). Nothing to change.

## B. The merge (Claude, after your explicit approval)

1. Final check on the exact commit: backend `pytest`, frontend `npm test`, `npm run lint`,
   `npm run build`, dependency and secret scans, the eight requested responsive viewports,
   a fresh-clone run, GitHub CI green, and a healthy protected Vercel preview.
2. `git push origin security/vercel-migration:main` (fast-forward only). Vercel builds `main`
   as Production and assigns `shamirsecurity.vercel.app` when the build is ready.
3. Verify live:
   - `GET /api/health` → `{"status":"ok","config_ok":true}`;
   - `/`, `/privacy`, `/terms` load **without** a Vercel login;
   - security headers present; retired routes → 410; anonymous vault calls → 401;
   - a preview URL still asks for a Vercel login;
   - the Google sign-in URL uses the production client ID and `https://shamirsecurity.vercel.app/api/google/callback`.
4. Owner smoke test with **one throwaway account** (Claude needs your OK to create it in
   production): register → download share → unlock + TOTP → add/edit/delete an entry → sign out.
   Then one existing (legacy) account: unlock with its old `local_share.enc`, then enrol TOTP.
5. Watch Vercel runtime logs for 48 h: 5xx, `redirect_uri_mismatch`, 429/503 spikes.
6. **After the release is live** (owner, free): GitHub → Settings → Branches → protect `main`:
   require a pull request and the status checks `backend` and `frontend` (workflow `ci`).
   From then on an untested commit cannot reach `main`, and so cannot reach production.
   (Do this *after* step 2: protection would refuse the direct fast-forward push.)

## C. Rollback (never to Render, never to `i5fe9jwf1`)

| Situation | What to do |
|---|---|
| Release build fails | Nothing changes: the domain keeps serving the current deployment. Fix on the branch and push again. |
| Release is live but broken (first release) | No earlier *patched* production deployment exists. **Vercel → Settings → Pause project** (fails closed: the site shows an error, data is safe). Fix forward on the branch, check on the preview, then push to `main` again. |
| A later release breaks | Vercel → Deployments → the previous **patched** production deployment → *Instant Rollback*. |
| 001 migration problem | `001_additive_rollback.sql`, only while no patched backend is serving. |

After the release has been stable for a few days, delete the pre-release production
deployments (`i5fe9jwf1` and older) so nobody can promote or redeploy them by mistake. *(Approval.)*

## D. Render removal (after 7 stable days, separate approval)

1. Remove the Render redirect URIs from the production OAuth client.
2. Delete the suspended Render services. They hold only the anon key; nothing to migrate.
3. Update the GitHub repository *Website* field and any shared links to `https://shamirsecurity.vercel.app`.
4. Separate decisions, not part of this release: legacy Supabase JWT key rotation (CONTAINMENT
   step 4), `003_legacy_secret_cleanup.sql` (after the affected-user recovery plan),
   deleting the old branch previews and the unused `parikshith18/shamirsecurity` project.

## E. Test matrix (staging preview, commit `cf5f594` and later)

✅ A = verified by Claude (automated or API) · ✅ U = verified by you in the browser · ⏳ = still to do in the browser

| Area | Status | Evidence |
|---|---|---|
| Backend health, config, Supabase connectivity | ✅ A | `/api/health` ok, `config_ok: true` |
| Registration + Google OAuth + Drive share1 + local share download | ✅ U | your test after enabling the Drive API |
| Registration failure paths (Drive disabled, quota, scope missing, DB failure) | ✅ A | `test_registration_failures.py` (17) |
| Password add / view / **update / delete** | ✅ A ⏳ U | `test_vault_entries.py` (8) + mocked-UI check; browser check below |
| Normal unlock + TOTP enrolment + TOTP unlock, replay refused | ✅ A ⏳ U | `test_flows.py`, `test_phase3_controls.py` |
| Recovery and repeated recovery; wrong Google account refused | ✅ A ⏳ U | `test_recovery.py` |
| Session revocation (sign out everywhere, after recovery/rotation) | ✅ A ⏳ U | `test_phase3_controls.py`, `test_vault_entries.py` |
| Key rotation; old local share and old Drive share revoked; races | ✅ A ⏳ U | rotation tests, pg migration tests |
| Legacy vaults and v1 `local_share.enc` files | ✅ A | real legacy fixtures (`tests/fixtures`), unlock/update/delete on them |
| Route authorization (every route reviewed), IDOR, share2 never deletable | ✅ A | `test_security_regressions.py` |
| Rate limiting incl. spoofed `X-Forwarded-For` | ✅ A | 11th attempt → 429 on the preview |
| CORS, security headers, retired routes 410, forged token 401 | ✅ A | preview checks |
| Frontend lint 0 problems, build, responsive 320–1280 px | ✅ A | eslint, headless Chrome screenshots |
| Secrets: none in Git history or bundles; `staging-oauth.json` never committed | ✅ A | detect-secrets, history scan |
| Real browsers other than Chrome (Firefox / Safari / a phone) | ⏳ U | |

### Remaining browser checks (preview, ~20 min)

Open the stable preview URL (Vercel login), use a **test** account.

1. Vault: add 2 entries, edit one (service, username and password), delete the other, reload: the changes stay.
2. Sign out; unlock with password + `local_share.enc` + TOTP. Reuse the same TOTP code within 30 s → refused.
3. Recovery: *Lost your local share?* → Google (same account) → TOTP → new password → new file. Unlock with the new file. Repeat once.
4. Recovery with a **different** Google account → refused, nothing changes.
5. Open the vault in two tabs → *Sign out everywhere* in one → the other tab's next action asks you to unlock again.
6. Security → *Rotate vault key* → TOTP + Google → new file downloads. The **old** file now fails (`KEY_MISMATCH`), the new one works, entries are intact.
7. Google Drive: one `<username>_share1.txt` per rotation; the app sees no other files.
8. Phone (or narrow window): homepage, unlock, vault table and edit dialog are usable.
