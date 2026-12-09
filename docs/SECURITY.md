# ShamirSecurity: security model and remediation record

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
| share-verified | username, share3 | 5 min | `/api/unlock/complete`, `/api/totp/setup` |
| vault | username, golden key | 30 min | `Authorization: Bearer` on vault APIs |

The browser can't read either token. The golden key never appears in a response, a URL,
localStorage or the console. The vault token is kept in `sessionStorage` (one tab) and
dropped on logout or expiry. It can't be revoked server-side before it expires (stateless).

## Findings S1–S17: what changed

| # | Finding | Fix | Regression test |
|---|---|---|---|
| S1 | Anon key + `USING (true)` RLS: database world-readable | Backend accepts **only** a server key (anon/publishable rejected at startup). No hardcoded URL/key. `002_rls_lockdown.sql` removes all public access | `test_S1_*` |
| S2 | Plaintext golden key stored in `pending_registrations`, returned by `/api/register/complete` | Golden key and shares are never stored in plaintext. Server-side material is Fernet-encrypted with `DATA_ENCRYPTION_KEY` and wiped after the one-time hand-off. Endpoint removed. Legacy rows: audit + `003` | `test_S2_*` |
| S3 | Registering an existing username deleted that user's vault | No delete path at all. Existing names → 409. `vault_accounts` primary key is the uniqueness lock. Share2 is written only after OAuth succeeds | `test_S3_*`, `test_concurrent_registration…` |
| S4 | Recovery rotated only share2, used a hidden random password, broke later unlocks | Recovery **re-derives the original share3** from share1+share2 and encrypts it with a **user-chosen** password. Nothing server-side is rotated, so it's repeatable and the old file keeps working. Wrong keys are reported (`KEY_MISMATCH`), not shown as an empty vault | `test_recovery.py` |
| S5 | `/api/totp/setup` returned/created any user's TOTP secret | Requires the share-verified token (password + file). A confirmed secret is never returned or replaced. Secrets are encrypted at rest. Legacy (possibly exposed) secrets can be re-enrolled by the owner | `test_S5_*` |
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
| `POST /api/totp/setup` | share-verified token |
| `POST /api/unlock/complete` | share-verified token + single-use TOTP |
| `POST /api/recovery/init` | public, rate-limited; reveals nothing |
| `GET /api/recovery/callback` | OAuth `state` + Google code + verified `id_token` + Google binding |
| `POST /api/recovery/complete` | recovery_id + browser nonce + single-use TOTP, max 5 attempts |
| `POST /api/add_password`, `POST /api/get_passwords` | vault token (username comes from the token, never the body) |
| retired routes (`/api/login`, …) | none: always 410 |

## Recovery vs revocation

There are three different operations. Only the first is implemented.

1. **Share re-issue (implemented).** Google sign-in + TOTP prove ownership. The server
   rebuilds the line through share1 (Drive) and share2 (DB) and returns share3 encrypted
   under a new password. **Nothing is revoked.** Anyone holding an old copy of
   `local_share.enc` and its old password can still use it, and so can anyone holding any
   two shares.
2. **Share rotation (not implemented, planned).** New random polynomial through the same
   `K`. It invalidates old share files, but **does not protect `K`** if it was already
   exposed. It needs the new share1 written to Drive *before* share2 changes, or the
   account breaks (this was bug S4).
3. **Key revocation (not implemented, planned).** New golden key `K'`, re-encrypt every
   vault entry, new shares everywhere. This is the only remedy if `K` was read from the
   database (see CONTAINMENT.md). It needs the user present (OAuth + TOTP + password), an
   atomic re-encryption, and the Drive write ordered before the DB commit.

## Key verification

`vault_accounts.key_check = HMAC(Fernet key derived from K, const)`. It's a verifier, not the key.
- New vaults get it at registration.
- Legacy vaults get it only after a reconstructed key **decrypts a stored entry**, or when
  the first entry is written. An unverified key is never pinned.
- On every unlock/recovery a key is `verified`, `empty` (no entries, no verifier) or
  `mismatch`. A mismatch is refused with `KEY_MISMATCH`, and no token or file is issued.

## Residual risks (accepted or pending)

- Existing users' secrets must be presumed exposed until the containment and
  revocation plan is carried out.
- Vault tokens are bearer tokens for 30 minutes (XSS in the SPA could use one). There's
  no server-side revocation list.
- A legacy user with an **empty** vault and no Google binding can be "recovered" by anyone
  who controls the Google account holding their share1 file **and** their TOTP. That's the
  same as before, but it's no longer escalatable through S3/S5.
- The rate limiter keys on the client IP header Vercel provides, so behind other proxies
  it would trust a spoofable header.
- TOTP can't be reset by the user once confirmed (lost phone means manual support).
  That's intended, but it's an operations task.
- Google `id_token` verification fetches Google certs at runtime (network dependency).
- **Until a legacy user re-enrols TOTP**, anyone holding that user's password and
  local share file can replace the legacy (presumed-exposed) authenticator. The UI
  prompts legacy users to re-enrol. Operators can see who hasn't:
  `select username from totp_secrets where confirmed is null`.
- Per-user rate limits let an attacker who knows a username temporarily lock that user
  out of unlock/recovery (15-minute windows).
