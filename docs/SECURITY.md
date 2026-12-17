# ShamirSecurity: security model and remediation record

Status (2026-12-18): every finding below is fixed on the release branch and covered by the
automated suite ([TESTING.md](TESTING.md)). The fixes protect users only once the release is
live in production ([RELEASE.md](RELEASE.md)). Open, separately approved items: removal of the
pre-containment vaults ([RELEASE.md](RELEASE.md) §F) and rotation of the Supabase server and
legacy JWT keys ([CONTAINMENT.md](CONTAINMENT.md) Step 4), which is **unresolved**.

## Architecture (after remediation)

```
Browser (React SPA, Vercel CDN)
   │  same origin: /api/*  (VITE_API_URL empty)
   ▼
Vercel Python Function  api/index.py → backend/app.py (Flask)
   │  server-only secret key (SUPABASE_SERVICE_ROLE_KEY)
   ├──► Supabase Postgres   share2, encrypted vault entries, TOTP (encrypted),
   │                        vault_accounts, rate limits — RLS on, no public policies
   └──► Google OAuth + Drive  share1 in the user's own Drive (drive.file scope)
Local file  local_share.enc   share3 encrypted with the user's password
```

Secret: a random 127-bit golden key `K`, split 2-of-3 (Shamir over GF(2¹²⁷−1)).
Any two shares give `K`. Vault entries are `Fernet(sha256(str(K)))` tokens.

### Session model

| Token | Contents (encrypted + authenticated, Fernet/HKDF(JWT_SECRET)) | TTL | Use |
|---|---|---|---|
| share-verified | username, share3, jti | 5 min | `/api/unlock/complete`, `/api/totp/setup` |
| vault | username, golden key, **session epoch** | 30 min | `Authorization: Bearer` on vault APIs |

The browser can't read either token. The golden key never appears in a response, a URL,
localStorage or the console. The vault token is kept in `sessionStorage` (one tab) and
dropped on logout or expiry.

**Server-side revocation:** each vault has `vault_accounts.session_epoch`. A vault token
is accepted only while its epoch equals the stored one, and the check fails closed (503)
if the database is unreachable. The epoch is bumped, which invalidates every earlier token, by:
- **Sign out everywhere** (`/api/session/revoke-all`)
- recovery
- issuing a new authenticator secret
- key rotation

A vault token also carries the vault's key, which must match the stored verifier on every request:
a token of a removed vault is useless against a new vault registered under the same name.

## Legacy vaults: one rule

Keys, shares and authenticator secrets of every vault created before the containment
(2026-12-10) were publicly readable, so **knowing them proves nothing**. The application works only
with an *active account* (`get_active_account`): a `vault_accounts` row with a key verifier **and**
a Google binding. Only registration writes that row, after a verified Google sign-in.

- A vault without it is refused by unlock, authenticator setup, recovery, rotation and every vault
  API, with the same answer an unknown username gets. Nothing a request can do binds, verifies or
  upgrades it; a share1 in somebody's Drive is not proof of ownership.
- An authenticator row without the `confirmed` flag, or a plaintext secret, never counts.
- Recovery and authenticator setup check the account again when they finish, so a flow started
  before a vault was removed cannot complete against nothing, or against a new namesake.
- `test_legacy_takeover.py` plays an attacker who holds the complete exposed rows: first with those
  rows still in the database, then after their removal, then against a new vault with the same name.

There is no migration path for a legacy vault: it is removed, and its owner registers again.

## Findings S1–S17: what changed

| # | Finding | Fix | Regression test |
|---|---|---|---|
| S1 | Anon key + `USING (true)` RLS: database world-readable | Backend accepts **only** a server key (anon/publishable rejected at startup). No hardcoded URL/key. `002_rls_lockdown.sql` removes all public access | `test_S1_*` |
| S2 | Plaintext golden key stored in `pending_registrations`, returned by `/api/register/complete` | Golden key and shares are never stored in plaintext. Server-side material is Fernet-encrypted with `DATA_ENCRYPTION_KEY` and wiped after the one-time hand-off. Endpoint removed. Legacy rows: audit + `003` | `test_S2_*` |
| S3 | Registering an existing username deleted that user's vault | No delete path at all. Existing names → 409. `vault_accounts` primary key is the uniqueness lock. Share2 is written only after OAuth succeeds | `test_S3_*`, `test_concurrent_registration…` |
| S4 | Recovery rotated only share2, used a hidden random password, broke later unlocks | Recovery **re-derives the original share3** from share1+share2 and encrypts it with a **user-chosen** password. Nothing server-side is rotated, so it's repeatable and the old file keeps working. Wrong keys are reported (`KEY_MISMATCH`), not shown as an empty vault | `test_recovery.py` |
| S5 | `/api/totp/setup` returned/created any user's TOTP secret | Requires the share-verified token (password + file) **and** a Google step-up with the vault's bound account. A confirmed secret is never returned or replaced. Secrets are encrypted at rest. Legacy (exposed) secrets are never accepted | `test_S5_*`, `test_phase3_controls.py`, `test_legacy_takeover.py` |
| S6 | Golden key in redirect URLs, localStorage, console | Redirects carry only a status code. Result collected by `POST /api/register/result` with a tab-held nonce. Legacy storage keys are purged on load | `test_S6_*` |
| S7 | share3 readable in the JWT | Tokens are encrypted (Fernet), purpose-bound and time-limited | `test_S7_*` |
| S8 | No binding between Google account and vault. Unescaped Drive query | Google `sub` stored at registration and required on recovery. `id_token` signature/audience verified. Query escaped | `test_S8_*` |
| S9 | `/api/login` unlocked without TOTP | Removed (410). Recovery no longer needs it | `test_S9_*` |
| S10 | No rate limits, TOTP replay, TOTP oracle | Supabase-backed limiter (works across stateless instances, fails closed). Single-use TOTP steps (`last_used_step`). Recovery attempt cap. `/api/totp/verify` removed | `test_S10_*` |
| S11 | `split(b"::")` failed when the salt contained `::` | Fixed-offset parser. Fixture produced by the old code proves the fix | `test_S11_*` |
| S12 | Duplicate Drive files, username enumeration | Recovery tries every Drive candidate, newest first, and keeps the one that verifies. Unlock errors are identical for unknown user and wrong password. Recovery init doesn't reveal existence. `/api/check_credentials` removed | `test_S12_*`, `test_unlock_rejects…identically` |
| S13 | CORS `*` with credentials | Explicit allow-list (`FRONTEND_URL` + `ALLOWED_ORIGINS`), no credentials, `*` rejected. Production is same-origin | `test_S13_*` |
| S14 | Exception text in responses/redirects, debug routes, config in `/api/health` | Generic errors with a reference ID. Redirects use fixed error codes. Debug/dead routes → 410. Health reveals nothing. Security headers | `test_S14_*` |
| S15 | PBKDF2 100k | New files use format v2 (`SV2` prefix, 600k). v1 files still read | `test_S15_*` |
| S16 | Real `FLASK_SECRET_KEY` and anon key in `.env.example` | Placeholders only. Rotate the leaked values (see CONTAINMENT.md) | `test_S16_*` |
| S17 | Random fallback secrets | All secrets required and validated. Any `/api/*` route returns 503 when misconfigured | `test_S17_*` |

## Authorization per route

Enforced by `test_every_route_has_an_explicit_authorization_story`: any new route fails
the suite until it's added to the table.

| Route | Authorized by |
|---|---|
| `GET /healthz`, `GET /api/health` | public (no data) |
| `POST /api/register/init` | public, rate-limited; existing usernames refused |
| `GET /api/google/callback` | OAuth `state` (random reg_id) + Google code + verified `id_token` |
| `POST /api/register/result` | reg_id + browser nonce, one-time, 1 h |
| `POST /api/unlock/verify-share` | password + local share, rate-limited |
| `POST /api/totp/setup` | share-verified token + browser nonce → starts the Google step-up |
| `POST /api/totp/setup/complete` | step-up id + browser nonce, one-time, after the Google binding check |
| `POST /api/rotate/init` | vault token + fresh single-use TOTP + new password → starts the Google step-up |
| `POST /api/rotate/result` | step-up id + browser nonce, one-time |
| `POST /api/session/revoke-all` | vault token |
| `POST /api/unlock/complete` | share-verified token + single-use TOTP |
| `POST /api/recovery/init` | public, rate-limited; reveals nothing |
| `GET /api/recovery/callback` | OAuth `state` + Google code + verified `id_token` + Google binding (also serves the step-ups) |
| `POST /api/recovery/complete` | recovery_id + browser nonce + single-use TOTP, max 5 attempts |
| `POST /api/add_password`, `POST /api/get_passwords` | vault token (username comes from the token, never the body) |
| `POST /api/update_password` | vault token; only an entry row (`id` + token user, `encrypted_password` set, `share_data` null); compare-and-swap on the old ciphertext |
| `POST /api/delete_password` | vault token; same scope, so a share2 row or another user's row can never be deleted |
| retired routes (`/api/login`, …) | none: always 410 |

## Editing and deleting entries

- The only `delete` on `shares` in the code is `delete_password`, scoped by `own_entry`
  (a test enforces both: exactly one delete, and its scope).
- An update re-encrypts with the session's key only if the stored ciphertext still equals
  what was read. After a key rotation (or an edit in another tab) it writes nothing and
  returns `ENTRY_CHANGED`, so old-key ciphertext can never be stored.
- An add, edit or delete during a rotation makes `sv_rotate_vault` refuse
  (`SV_ENTRIES_CHANGED`); it compares each stored ciphertext with the snapshot used to
  prepare the new ciphertexts. The old key keeps working, the edit is preserved, and the
  user can retry rotation after the vault reloads.

## Recovery vs revocation

1. **Share re-issue (recovery, implemented).** Google sign-in + TOTP prove ownership. The
   server rebuilds the line through share1 (Drive) and share2 (DB) and returns share3
   encrypted under a new password. **Nothing is revoked**: an old `local_share.enc` with
   its old password still works. Recovery does sign out every open session.
2. **Key rotation = compromised-share revocation (implemented, user-initiated).** Vault →
   Security → *Rotate vault key*. It requires the vault token, a fresh TOTP code, a new
   password **and** a Google step-up with the account that owns the vault. Then:
   - a new golden key `K'` is generated, with new share1/2/3;
   - **new share1 is written to Drive first**;
   - then one database transaction (`sv_rotate_vault`):
     - checks the old key verifier;
     - checks that the set of entries hasn't changed, otherwise it refuses and changes nothing;
     - re-encrypts every entry;
     - replaces share2 and the verifier;
     - bumps the session epoch.

   The user downloads a new `local_share.enc`. After this, every old share (old file,
   old Drive file, any copy of old share2) reconstructs only `K`, which decrypts nothing
   that is stored any more. If the process crashes between the Drive write and the
   commit, the old key keeps working, and recovery skips the newer Drive file because it
   fails the verifier. The old Drive file is left in place; the app never deletes user
   Drive files.
   **Limit:** rotation protects data from now on. Ciphertext or keys read during the
   exposure stay decryptable with `K`, so affected users must also change the stored
   passwords at the services themselves.
3. *Share-only rotation* (a new polynomial through the same `K`) is deliberately not
   offered: it gives no protection if `K` itself was exposed.

## TOTP enrolment (step-up)

Every enrolment needs password + local share **and** a Google step-up:
- the first enrolment;
- replacing an unconfirmed secret.

The Google account must be the vault's bound account (`google_sub`). A thief
with only the password and the file can therefore no longer attach their own
authenticator. A confirmed secret is never replaced through the API.

## Rate limiting without lockout

Unauthenticated endpoints (unlock share check, register, recovery start) are limited
three ways:
- per IP;
- per (IP, username), the strict guessing limit;
- a high per-username ceiling, which bounds distributed attacks.

So a stranger on one network can't lock the owner out. Registration and recovery start
guess no secret, so they have no per-username ceiling at all. TOTP attempts are capped per
share-session (`jti`, 5), per IP and per user (30 / 15 min). Only someone holding the
password and the file can reach these limits.

## Key verification

`vault_accounts.key_check = HMAC(Fernet key derived from K, const)`. It's a verifier, not the key.
- New vaults get it at registration.
- Nothing else writes it, except key rotation (in the same transaction as the new shares).
- A key that does not match is refused with `KEY_MISMATCH`, and no token or file is issued.

Single-use codes: `verify_totp` accepts a code by a compare-and-set on `last_used_step`. It must not
use an `or=` filter on that update: PostgREST 12.2.3 (reproduced locally) re-applies it to the updated row and returns
nothing, so a correct code would be stored as used **and** refused.

## Residual risks (accepted or pending)

- Vercel's Python runtime writes its own access line for every request, outside the app's
  logging, so the OAuth callback URL (single-use `code` and `state`) appears in the
  project's runtime logs. The code is useless by then: Google allows one exchange, it is
  PKCE-bound to a verifier held only in the database, and the app has already redeemed it.
  Logs are visible only to project members and kept ~1 hour on Hobby. The app's own logs
  redact these parameters and no longer print Supabase request lines.
- What was read during the exposure stays readable with the old keys, whatever happens to the rows
  now: passwords stored in a pre-containment vault must be changed at the services themselves.
- The production Supabase server key and the legacy JWT keys have not been rotated (deferred by the
  owner). **Unresolved:** a holder of a privileged key bypasses RLS and every rule in this document.
- Vault tokens are bearer tokens (XSS in the SPA could use one) until they expire, the
  user signs out (Sign out revokes every session of the vault server-side), or they
  recover / rotate. If the sign-out request can't reach the server, the token stays
  valid until it expires (30 min).
- A narrow race: an `add_password` already authorized before a rotation commits could
  write one entry under the old key. The response then reports it as `undecryptable`.
  Rotation itself refuses if entries change while it runs.
- The rate limiter keys on the client IP header Vercel provides (verify on the preview,
  DEPLOYMENT §4.5). Behind other proxies it would trust a spoofable header; the
  per-username ceiling still bounds that case.
- TOTP can't be reset by the user once confirmed (lost phone means manual support).
  That's intended, but it's an operations task.
- Google `id_token` verification fetches Google certs at runtime (network dependency).
- Locking a user out of the unlock share check still takes **30 distinct IPs** (10 tries
  per IP+user, 300 ceiling) for one 15-minute window. That is a deliberate trade-off
  against unbounded distributed guessing.
- Each failed rotation leaves an unused new `…_share1.txt` in the user's Drive. Recovery
  reads the 10 newest files, so very many failures could push the valid file out of that
  window. The user can delete the extra files in Drive.
