# Test evidence

Last full run: 2026-12-18 (208 backend, 11 frontend), on the code that refuses pre-containment vaults. CI runs the same backend and frontend suites on every push to
`main` and `security/vercel-migration` (`.github/workflows/ci.yml`).

## How each kind of test reaches the system

| Kind | What is real | What is replaced |
|---|---|---|
| **Real PostgreSQL** (`test_migrations_pg.py`) | A local PostgreSQL server (`pgserver`), the actual migration files, `sv_rotate_vault`, `sv_rate_limit_hit`, RLS and grants | Supabase's hosted services (a small role/schema stub stands in for them) |
| **Application flows** (all other backend tests) | The real Flask app, cryptography, Shamir math, token handling, authorization and rate-limit logic | Supabase (`FakeSupabase`, in memory) and Google OAuth/Drive (`FakeGoogle`) |
| **Legacy data** | Fixtures produced by the unmodified old code (commit `003188a`): v1 `local_share.enc` still parses; legacy rows are refused | — |
| **Frontend unit** (Vitest + Testing Library) | React components in jsdom | Browser layout, network |
| **Responsive / layout** (headless Chrome, local scripts) | Real Chrome rendering of the built UI at fixed viewports | Backend (static UI states) |
| **Staging preview** (protected Vercel deployment) | Vercel, the Flask function, the staging Supabase project, the staging Google OAuth client | Production data (never used) |

## Results

| Suite | Result |
|---|---|
| Backend `pytest` on `5f1ade0` | **211 passed**. New: Google refuses the client secret (registration and recovery, through the real OAuth library), and OAuth codes stay out of Vercel's access log. The three tests fail on the previous code |
| Live site on `5f1ade0` | `release_check.py` **38/38**; status card centered in Chrome, Firefox and WebKit at 5 sizes (30/30) |
| Backend `pytest`, 2026-12-18, hardened application | **208 passed**, 0 failed, 0 skipped |
| — `test_legacy_takeover` (new, 34 cases) | an attacker with the complete exposed rows: unlock, authenticator setup, recovery, rotation, forged tokens, old pending and recovery rows; before and after removal; reused usernames. Run against the previous `app.py`, 26 of the 34 fail, so they do detect the weakness |
| Frontend, ESLint, build, `npm audit`, `pip-audit`, secret scan, 2026-12-18 | 11 passed; 0 problems; OK; 0 vulnerabilities; none; no secrets (one false positive outside the baseline: the character set of an animation in `DownloadShare.jsx`) |
| **Fresh production backup**, 2026-12-17 19:08 UTC (`pre-legacy-cleanup/20261217-190808Z`) | **PASS**: 11/11 permission checks, 6 vaults / 9 entries / 13 / 5 / 4, Storage included, isolated restore identical; every table identical to the backup of 2026-12-15 |
| **Cleanup rehearsal on that backup**, 2026-12-17 19:13 UTC (isolated PostgreSQL 17 + PostgREST, the real application, simulated Google) | **PASS, 28/28**: RELEASE.md §F |
| **Release code on the hosted production database**, 2026-12-18 (only Google simulated; one disposable account, removed) | **17/17**, incl. the fixed single-use code check, recovery, key rotation and refusal of an old-format vault |
| **Staged production build** `dpl_78jCb8t7…`, 2026-12-17 20:08 UTC | **36/36**. The first run failed on one item: the recovery callback was not registered in the Google console |
| **Live site** after promotion | `release_check.py` **36/36**. The first run had one failure, while Google's servers were still updating (RELEASE.md §0) |
| **Live site, browser audit** (Chrome, Firefox, WebKit; 1440, 768, 390, 320 px; API stubbed) | 132/132 screens: no overflow, no page error, Help button and tutorial work |
| **Real Google sign-in, Drive and authenticator on the live site** | **Not done**: owner, RELEASE.md §D |
| Defect found by the rehearsal | `verify_totp` used an `or=` filter on its update. PostgREST 12.2.3 returns no row for that although it stores the change, so every correct code was answered "already used". Fixed with a compare-and-set. Whether the hosted version is affected is unknown; the in-memory fake hid it |
| Backend `pytest`, 2026-12-17, after the audit-script fix | **176 passed**, 0 failed, 0 skipped (172 before the 4 new audit tests) |
| Frontend, ESLint, build, `npm audit`, `pip-audit`, secret scan, 2026-12-17 | 11 passed; 0 problems; OK; 0 vulnerabilities; none; no new findings |
| Rehearsal tool self-test, 2026-12-17 (real PostgreSQL 17 + PostgREST, synthetic legacy vaults) | restore fingerprints match; 1 vault repaired, an owner-rotated vault left alone, 003 applied, kept data unchanged, repaired vaults still open. Extended the same day: stops on a bad restore, blocks any non-local HTTP, and adds refusal, forced-failure, restore-after-003 and owner-rotated-vault checks: PASS |
| **Rehearsal on the real production backup**, 2026-12-17 (`20261215-193909Z`, isolated PostgreSQL 17) | **PASS**: 4 vaults repaired, 9/9 entries decrypt, 003 applied, data to keep unchanged, rollback identical (RELEASE.md §F.2) |
| **Read-only production audit**, 2026-12-17 | 11/11 permission checks; tables and schema identical to the backup; no anomalies; `sb_secret_` key works for REST and Storage **reads** (writes are first exercised by the §C step 3 probe) |
| Backend, frontend, ESLint, build, `npm audit` again, 2026-12-17, after the rehearsal tool changes | 176 passed, 0 skipped; 11 passed; 0 problems; OK; 0 vulnerabilities |
| Staging health, 2026-12-17 (`dpl_BoBiBDCU…`) | READY, `bom1`; `/healthz` OK; `/api/health` `config_ok: true`; anonymous access redirected to the Vercel login |
| Backend `pytest` (release candidate `15aa4da`, 2026-12-16, user-level Render-era variables removed from the environment) | **172 passed**, 0 failed, 0 skipped |
| — `test_security_regressions` (S1–S17 incl. TOTP replay/oracle (S10) and Google-account binding (S8), every route's authorization, IDOR, share2 never deletable) | 57 |
| — `test_flows` (registration incl. concurrent same name, unlock with TOTP enrolment, v1 share file, wrong key, token binding/expiry) | 17 |
| — `test_registration_failures` (Drive disabled, quota, scope, DB failure) | 17 |
| — `test_phase3_controls` (sign-out-everywhere, fail-closed sessions, lockout resistance, step-up, rotation incl. concurrent add/edit and the owner's Google account) | 15 |
| — `test_recovery` (legacy and empty vaults, repeated recovery, duplicate Drive files, attempt limit, callback replay) | 14 |
| — `test_migrations_pg` (**real Postgres**: 000/001/002/002b/003, rollbacks, idempotency, atomic rotation refusing concurrent edits) | 13 |
| — `test_crypto` (Shamir, v1/v2 share files, `::` salt parser) | 13 |
| — `test_vault_entries` (add, view, update, delete, compare-and-swap) | 8 |
| — `test_config` (incl. functions pinned to `bom1`), `test_google_offline`, `test_audit_script` (now 8, incl. never repairing a vault whose owner rotated the key) | 8, 6, 4 |
| Frontend Vitest (tutorial behaviour, accessibility, privacy of field values, target coverage) | **11 passed** |
| ESLint | 0 problems |
| `npm run build` | OK |
| `npm audit` | 0 vulnerabilities (after `semver` 6.3.1 → 6.3.2, GHSA-rfgr-cjwv-66j6, build-time only; production dependencies were already clean) |
| `pip-audit -r backend/requirements.txt` | No known vulnerabilities |
| Secret scan (`detect-secrets` against `.secrets.baseline`, tracked files) | no new findings |
| Git history scan for Supabase keys | only the legacy **anon** key of production (known; CONTAINMENT Step 4) |
| Responsive, 2026-12-11 (before `928464c`) | 40 checks (5 scenarios × 8 viewports, 320–1920 px), 0 failures |
| Responsive, 2026-12-15 on `928464c` | homepage + tutorial 8/8 viewports, Help navigation 3/3: 0 failures. `928464c` changed only the Help button CSS; the Help button's placement on the MFA pages was not re-rendered (the MFA harness page no longer exists) and is part of §E step 10 |
| Clean clone of `928464c` from GitHub, fresh venv + `npm ci` | runtime lock files identical; backend 171 passed / 0 skipped; frontend 11 passed; ESLint OK; build OK; `npm audit` 0; `pip-audit` none |

| Clean clone of `8cdff89` from GitHub, 2026-12-16 | backend 171 / 0 skipped; frontend 11; ESLint OK; build OK, verification file copied byte-exact; `pip-audit` none; `npm audit` found the `semver` advisory above (fixed in `375b76d`) |
| Secret scan, 2026-12-16 (`detect-secrets scan` of all tracked files vs. `.secrets.baseline`) | no findings outside the baseline (the baseline file's own hashes excluded) |
| UI audit, 2026-12-16 on the release build (`vite preview`, headless Chrome; API stubbed only to reach MFA states) | **72/72**: 6 pages + 6 MFA states (unlock share step, unlock TOTP step, setup QR, setup verify, recovery start, recovery return) × 6 viewports (1440×900, 1366×657, 1024×768, 768×1024, 390×844, 320×568). Per check: no horizontal overflow; Help button visible, ≥24 px, overlapping no other control; reachable by Tab; Enter replays the tour with focus inside and the card on screen; Escape closes it and returns focus; named buttons/links, image alt text, labelled inputs, logos load, no console errors. Verification file served exact |
| Non-Chrome engines, 2026-12-16 (Playwright Firefox 1572 and WebKit 2388, same screens and checks, 1440/768/390/320 px) | 6 pages + 5 MFA states: no overflow, Help visible/≥24 px/no overlap, tour opens on Enter, fits the screen, takes focus, closes on Escape, logos load, no console errors. The unlock TOTP step was reached in Firefox (3 of 4 sizes) and WebKit (desktop); the other attempts were blocked by the test script's own click timing. WebKit needs ~1.5 s for the tour card's animation before it is fully on screen (at 0.6 s it was still moving). Real Safari on an iPhone/Mac is not tested: §E |
| Staging deployment, 2026-12-16 (`dpl_BoBiBDCU…`, `15aa4da`, region `bom1`, branch alias of `security/vercel-migration`) | `/healthz` 200, `/api/health` `config_ok: true`; registration init returns the **staging** OAuth client (project `374349281273`, not production `860023536683`) and the staging callback, with PKCE; the probe row appeared in the **staging** database with only the encrypted payload; 12 pages/files 200; 4 vault APIs 401 without or with a forged token; 8 retired/debug routes 410; security headers present; `/api` grants no CORS to a foreign origin |
| Region finding, 2026-12-16 | From Vercel's default `iad1` every Supabase call returned Cloudflare **526** (Supabase edge logs, colo IAD) and the backend failed closed (`RATE_LIMITER_UNAVAILABLE`); the identical build in `bom1` works. Staging is in ap-south-1 (dashboard); production's database address is in the same AWS block (`2406:da1a:109c::/48`, used by ap-south-1 and ap-southeast-1), so production is inferred to be there too: confirm under *Project Settings → General*. Fixed in `15aa4da` (`regions: ["bom1"]`) |

## Still needs a person in a browser

These have automated equivalents above, but the real Google sign-in, Drive and authenticator
path can only be confirmed by the owner on the staging preview: [RELEASE.md](RELEASE.md) §E.
Production smoke tests after release: §D.
