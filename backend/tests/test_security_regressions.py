"""One regression test (or more) per audited finding S1-S17."""
import base64
import json
import os
import re
import urllib.parse

import pytest

from conftest import (ANON_KEY, NONCE, REPO, SERVICE_KEY, current_code, enroll_totp, register,
                      seed_legacy_user, unlock)
import app as svapp

TOTP = "JBSWY3DPEHPK3PXP"


def read(rel):
    with open(os.path.join(REPO, rel), encoding="utf-8") as fh:
        return fh.read()


def active_frontend_sources():
    root = os.path.join(REPO, "frontend", "src")
    for dp, _dn, fns in os.walk(root):
        for fn in fns:
            if fn.endswith((".js", ".jsx")):
                p = os.path.join(dp, fn)
                yield os.path.relpath(p, REPO), open(p, encoding="utf-8").read()


# S1 — Supabase reachable with a public key + permissive RLS ------------------------
@pytest.mark.parametrize("key", [ANON_KEY, "sb_publishable_abc123", "", "not-a-key"])
def test_S1_backend_refuses_non_server_supabase_keys(env, key):
    env.setenv("SUPABASE_SERVICE_ROLE_KEY", key)
    svapp.reset_state()
    with pytest.raises(svapp.ConfigError):
        svapp._load_config()


@pytest.mark.parametrize("key", [SERVICE_KEY, "sb_secret_abc123"])
def test_S1_backend_accepts_server_keys(env, key):
    env.setenv("SUPABASE_SERVICE_ROLE_KEY", key)
    svapp.reset_state()
    assert svapp._load_config()["supabase_key"] == key


def test_S1_no_supabase_key_or_project_hardcoded_anywhere_active():
    app_src = read("backend/app.py")
    assert "eyJ" not in app_src and "supabase.co" not in app_src
    for rel, src in active_frontend_sources():
        assert "eyJhbGci" not in src and "@supabase" not in src, rel
        assert not re.search(r"\.supabase\.co", src), rel
        assert "VITE_SUPABASE" not in src and "SERVICE_ROLE" not in src.upper(), rel


def test_S1_anon_key_ignored_even_if_legacy_SUPABASE_KEY_env_is_set(env):
    env.setenv("SUPABASE_KEY", ANON_KEY)
    svapp.reset_state()
    assert svapp._load_config()["supabase_key"] == SERVICE_KEY


def test_S1_rls_migration_denies_public_roles():
    sql = read("db/migrations/002_rls_lockdown.sql").upper()
    for t in ("SHARES", "PENDING_REGISTRATIONS", "TOTP_SECRETS", "RECOVERY_SESSIONS"):
        assert f"ALTER TABLE PUBLIC.{t}" in sql and "ENABLE ROW LEVEL SECURITY" in sql
    assert "DROP POLICY %I" in sql and "REVOKE ALL ON PUBLIC.SHARES" in sql
    assert "CREATE POLICY" not in sql
    add = read("db/migrations/001_additive.sql").upper()
    assert "CREATE POLICY" not in add and "REVOKE ALL ON PUBLIC.VAULT_ACCOUNTS FROM ANON" in add
    assert "SUPERSEDED — DO NOT RUN" in read("supabase_migration.sql")


# S2 — plaintext golden key in pending_registrations --------------------------------
def test_S2_registration_never_stores_plaintext_key_or_shares(client, google, fake_db):
    google.next_sub = "g"
    r = client.post("/api/register/init", json={"username": "carol01", "password": "pw-12345678", "nonce": NONCE})
    row = fake_db.rows("pending_registrations", reg_id=r.get_json()["reg_id"])[0]
    assert row["golden_key"] == "" and row["share1"] == ""
    secret = svapp.decrypt_at_rest(row["secret_enc"])
    for value in (secret["k"], secret["s1"], secret["s2"]):
        assert value not in json.dumps(row)


def test_S2_old_endpoint_that_returned_golden_key_is_gone(client):
    assert client.post("/api/register/complete", json={"reg_id": "x"}).status_code == 410


# S3 — destructive registration ------------------------------------------------------
def test_S3_registering_an_existing_legacy_username_is_refused_and_nothing_deleted(client, fake_db, legacy):
    v = legacy["vaults"][2]
    seed_legacy_user(fake_db, v, "victim01", totp_secret=TOTP)
    before = json.dumps(fake_db.tables["shares"], sort_keys=True)
    r = client.post("/api/register/init", json={"username": "victim01", "password": "attacker-pw", "nonce": NONCE})
    assert r.status_code == 409 and r.get_json()["code"] == "USERNAME_TAKEN"
    assert json.dumps(fake_db.tables["shares"], sort_keys=True) == before
    assert not any(op == "delete" and t == "shares" for t, op in fake_db.calls)


def test_S3_registering_a_new_vault_username_twice_is_refused(client, google, fake_db):
    register(client, google, "dave0001")
    r = client.post("/api/register/init", json={"username": "dave0001", "password": "pw-12345678", "nonce": NONCE})
    assert r.status_code == 409


def test_S3_only_the_scoped_entry_delete_touches_vault_rows():
    """No share2 row and no other user's row can ever be deleted: the single delete on
    `shares` is delete_password, scoped by own_entry (id + token user + entry rows only)."""
    src = read("backend/app.py")
    deletes = [m.start() for m in re.finditer(r'table\("shares"\)\s*\.delete', src)]
    assert len(deletes) == 1
    fn = src[src.index("def delete_password"):src.index("@app.route", src.index("def delete_password"))]
    assert src.index("def delete_password") < deletes[0] < src.index("def delete_password") + len(fn)
    assert 'own_entry(db().table("shares").delete(), username, eid)' in fn
    scope = src[src.index("def own_entry"):src.index("@app.route", src.index("def own_entry"))]
    for clause in ('.eq("id", eid)', '.eq("username", username)', '.not_.is_("encrypted_password", "null")',
                   '.is_("share_data", "null")'):
        assert clause in scope


# S4 — broken recovery: covered in depth by test_recovery.py; key invariant here ------
def test_S4_recovery_never_rotates_or_writes_shares():
    src = read("backend/app.py")
    rc = src[src.index("def recovery_complete"):src.index("# VAULT OPERATIONS")]
    assert 'table("shares").update' not in rc and 'table("shares").insert' not in rc
    assert "recovery_internal_pw" not in read("frontend/src/flows/RecoveryUnlockFlow.jsx")


# S5 — /api/totp/setup returned secrets without auth ------------------------------
def test_S5_totp_setup_requires_share_verified_session(client, fake_db, legacy):
    seed_legacy_user(fake_db, legacy["vaults"][1], "erin01", totp_secret=TOTP)
    r = client.post("/api/totp/setup", json={"username": "erin01"})
    assert r.status_code == 400
    r = client.post("/api/totp/setup", json={"session_token": "forged"})
    assert r.status_code == 401
    assert TOTP not in (r.get_data(as_text=True))


def test_S5_confirmed_secret_is_never_returned_or_replaced(client, google, fake_db, legacy, clock):
    v = legacy["vaults"][1]
    seed_legacy_user(fake_db, v, "frank01")
    secret, _ = enroll_totp(client, google, "frank01", v["password"], v["local_share"], sub="g-frank01", share1=v["share1"])
    tok = client.post("/api/unlock/verify-share", json={"username": "frank01", "password": v["password"],
                                                       "local_share": v["local_share"]}).get_json()["session_token"]
    r = client.post("/api/totp/setup", json={"session_token": tok, "nonce": NONCE})
    assert r.status_code == 409 and secret not in r.get_data(as_text=True)


def test_S5_legacy_possibly_exposed_secret_can_be_reenrolled_by_owner(client, google, fake_db, legacy, clock):
    v = legacy["vaults"][1]
    seed_legacy_user(fake_db, v, "gina01", totp_secret=TOTP)       # confirmed IS NULL (legacy)
    secret, _ = enroll_totp(client, google, "gina01", v["password"], v["local_share"], sub="g-gina01", share1=v["share1"])
    assert secret != TOTP
    clock.advance(30)
    assert unlock(client, "gina01", v["password"], v["local_share"], TOTP).status_code == 401


# S6 — golden key in URLs / localStorage / console --------------------------------
def test_S6_no_secret_in_any_redirect(client, google, fake_db):
    _reg, cb, res = register(client, google)
    loc = urllib.parse.unquote(cb.headers["Location"])
    body = res.get_json()
    assert "golden" not in loc and "local_share" not in loc and body["local_share"] not in loc
    assert set(urllib.parse.parse_qs(urllib.parse.urlparse(loc).query)) == {"reg_status"}


def test_S6_frontend_never_persists_or_logs_the_key():
    for rel, src in active_frontend_sources():
        if rel.endswith("UnlockWithShare.jsx"):
            continue                       # dead component, not imported
        assert "setItem('goldenKey'" not in src and 'setItem("goldenKey"' not in src, rel
        assert "golden_key" not in src, rel
        assert not re.search(r"console\.log\([^)]*(goldenKey|golden|local_share|token)", src, re.I), rel
        assert "localStorage.setItem('recovery_internal_pw'" not in src, rel


def test_S6_frontend_purges_legacy_storage_on_load():
    assert "purgeLegacyStorage();" in read("frontend/src/main.jsx")
    assert "'goldenKey'" in read("frontend/src/session.js")


# S7 — share3 readable inside the session JWT -------------------------------------
def test_S7_session_token_is_opaque_and_tamper_proof(client, fake_db, legacy):
    v = legacy["vaults"][1]
    seed_legacy_user(fake_db, v, "hank01", totp_secret=TOTP)
    tok = client.post("/api/unlock/verify-share", json={"username": "hank01", "password": v["password"],
                                                       "local_share": v["local_share"]}).get_json()["session_token"]
    y = v["share3"].split("-")[1]
    padded = tok + "=" * (-len(tok) % 4)
    assert y not in tok and y.encode() not in base64.urlsafe_b64decode(padded)
    assert b"hank01" not in base64.urlsafe_b64decode(padded)
    tampered = tok[:-6] + ("A" if tok[-6] != "A" else "B") + tok[-5:]
    r = client.post("/api/unlock/complete", json={"session_token": tampered, "totp_code": current_code(TOTP)})
    assert r.status_code == 401


def test_S7_session_token_expires(client, fake_db, legacy, clock):
    v = legacy["vaults"][1]
    seed_legacy_user(fake_db, v, "ivan01", totp_secret=TOTP)
    tok = client.post("/api/unlock/verify-share", json={"username": "ivan01", "password": v["password"],
                                                       "local_share": v["local_share"]}).get_json()["session_token"]
    clock.advance(svapp.SHARE_SESSION_TTL + 1)
    r = client.post("/api/unlock/complete", json={"session_token": tok, "totp_code": current_code(TOTP)})
    assert r.status_code == 401 and r.get_json()["code"] == "SESSION_EXPIRED"


# S8 — no Google-account binding; unescaped Drive query ----------------------------
def test_S8_drive_query_escaping():
    assert svapp.drive_escape("o'brien\\x") == "o\\'brien\\\\x"


def test_S8_registration_binds_google_account(client, google, fake_db):
    register(client, google, "jack0001", sub="g-jack")
    assert fake_db.rows("vault_accounts", username="jack0001")[0]["google_sub"] == "g-jack"


def test_S8_id_token_is_verified_not_just_decoded():
    src = read("backend/app.py")
    assert "verify_oauth2_token" in src and "verify_signature" not in src


# S9 — legacy /api/login bypassed TOTP ----------------------------------------------
def test_S9_legacy_login_without_totp_removed(client, fake_db, legacy):
    v = legacy["vaults"][1]
    seed_legacy_user(fake_db, v, "kate01", totp_secret=TOTP)
    r = client.post("/api/login", json={"username": "kate01", "password": v["password"],
                                        "local_share": v["local_share"]})
    assert r.status_code == 410 and "golden_key" not in r.get_data(as_text=True)


def test_S9_unlock_cannot_skip_totp(client, fake_db, legacy):
    v = legacy["vaults"][1]
    seed_legacy_user(fake_db, v, "liam01", totp_secret=TOTP)
    tok = client.post("/api/unlock/verify-share", json={"username": "liam01", "password": v["password"],
                                                       "local_share": v["local_share"]}).get_json()["session_token"]
    for code in ("", "000000", "abcdef", "1234567"):
        assert client.post("/api/unlock/complete", json={"session_token": tok, "totp_code": code}).status_code in (400, 401)


# S10 — brute force / replay -------------------------------------------------------
def test_S10_totp_code_cannot_be_replayed(client, fake_db, legacy):
    v = legacy["vaults"][1]
    seed_legacy_user(fake_db, v, "mia01", totp_secret=TOTP)
    assert unlock(client, "mia01", v["password"], v["local_share"], TOTP).status_code == 200
    r = unlock(client, "mia01", v["password"], v["local_share"], TOTP)
    assert r.status_code == 401 and "already used" in r.get_json()["message"]
    assert unlock(client, "mia01", v["password"], v["local_share"], TOTP, offset=-1).status_code == 401


def test_S10_unlock_attempts_are_rate_limited(client, fake_db, legacy):
    v = legacy["vaults"][1]
    seed_legacy_user(fake_db, v, "noah01", totp_secret=TOTP)
    codes = [client.post("/api/unlock/verify-share", json={"username": "noah01", "password": "wrong",
                                                          "local_share": v["local_share"]}).status_code
             for _ in range(12)]
    assert codes[:10] == [401] * 10 and codes[10:] == [429, 429]


def test_S10_totp_guessing_is_rate_limited(client, fake_db, legacy):
    v = legacy["vaults"][1]
    seed_legacy_user(fake_db, v, "olga01", totp_secret=TOTP)
    tok = client.post("/api/unlock/verify-share", json={"username": "olga01", "password": v["password"],
                                                       "local_share": v["local_share"]}).get_json()["session_token"]
    codes = [client.post("/api/unlock/complete", json={"session_token": tok, "totp_code": "000000"}).status_code
             for _ in range(7)]
    assert codes[-1] == 429


def test_S10_rate_limiter_outage_fails_closed(client, fake_db):
    fake_db.rate_limit_down = True
    r = client.post("/api/unlock/verify-share", json={"username": "x", "password": "y", "local_share": "z"})
    assert r.status_code == 503


def test_S10_totp_verify_oracle_removed(client):
    assert client.post("/api/totp/verify", json={"username": "a", "code": "123456"}).status_code == 410


# S11 — '::' in salt: test_crypto.py::test_S11_legacy_file_with_colon_in_salt_now_opens

# S12 — duplicates / enumeration ----------------------------------------------------
def test_S12_enumeration_endpoints_removed(client):
    assert client.post("/api/check_credentials", json={"username": "a"}).status_code == 410


# S13 — CORS wildcard -----------------------------------------------------------------
def test_S13_cors_allows_only_configured_origins(client):
    ok = client.get("/api/health", headers={"Origin": "https://sv-test.example.com"})
    assert ok.headers.get("Access-Control-Allow-Origin") == "https://sv-test.example.com"
    assert "Access-Control-Allow-Credentials" not in ok.headers
    bad = client.get("/api/health", headers={"Origin": "https://evil.example"})
    assert "Access-Control-Allow-Origin" not in bad.headers
    pre = client.open("/api/unlock/verify-share", method="OPTIONS",
                      headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"})
    assert "Access-Control-Allow-Origin" not in pre.headers


def test_S13_wildcard_origin_config_rejected(env):
    env.setenv("ALLOWED_ORIGINS", "*")
    svapp.reset_state()
    with pytest.raises(svapp.ConfigError):
        svapp._load_config()


# S14 — information leaks -------------------------------------------------------------
def test_S14_internal_errors_are_generic(client, fake_db, legacy):
    fake_db.fail_tables.add("shares")
    v = legacy["vaults"][1]
    r = client.post("/api/unlock/verify-share", json={"username": "p", "password": v["password"],
                                                     "local_share": v["local_share"]})
    assert r.status_code == 500
    assert "simulated" not in r.get_data(as_text=True) and "ref" in r.get_json()["message"]


def test_S14_oauth_errors_do_not_reflect_exception_text(client, google):
    r = client.post("/api/register/init", json={"username": "quinn01", "password": "pw-12345678", "nonce": NONCE})
    cb = client.get(f"/api/google/callback?state={r.get_json()['reg_id']}&code=bad-code")
    assert cb.headers["Location"].endswith("error=REGISTRATION_FAILED")


@pytest.mark.parametrize("path", ["/api/debug_google_creds", "/api/test-callback", "/api/login/google",
                                  "/api/login/google/callback", "/api/recovery/upload-new-share1"])
def test_S14_debug_and_dead_routes_removed(client, path):
    assert client.get(path).status_code == 410


def test_S14_health_reveals_no_configuration(client):
    r = client.get("/api/health")
    assert r.status_code == 200 and set(r.get_json()) == {"status", "config_ok", "version"}
    assert "https://" not in r.get_data(as_text=True)


def test_security_headers_present(client):
    r = client.get("/api/health")
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert r.headers["Cache-Control"] == "no-store"
    assert r.headers["Referrer-Policy"] == "no-referrer"


# S15 — weak PBKDF2: test_crypto.py::test_S15_new_files_use_v2_format_with_stronger_kdf

# S16 — env examples contain no real values; production env is not tracked ------------
def test_S16_env_examples_contain_no_real_values():
    for rel in ("backend/.env.example", "frontend/.env.example"):
        txt = read(rel)
        assert "eyJ" not in txt and "onrender" not in txt, rel
        assert not re.search(r"=[A-Za-z0-9+/_-]{40,}={0,2}\s*$", txt, re.M), rel
    assert not os.path.exists(os.path.join(REPO, "frontend/.env.production"))


# S17 — random fallback secrets --------------------------------------------------------
@pytest.mark.parametrize("missing", ["JWT_SECRET", "DATA_ENCRYPTION_KEY", "SUPABASE_URL",
                                     "SUPABASE_SERVICE_ROLE_KEY", "FRONTEND_URL", "GOOGLE_CREDENTIALS_JSON"])
def test_S17_missing_secret_fails_closed(env, missing):
    env.delenv(missing)
    from conftest import FakeSupabase
    svapp.reset_state(FakeSupabase())
    c = svapp.app.test_client()
    r = c.post("/api/unlock/verify-share", json={"username": "a", "password": "b", "local_share": "c"})
    assert r.status_code == 503 and r.get_json()["code"] == "SERVER_MISCONFIGURED"
    assert c.get("/healthz").status_code == 200
    assert c.get("/api/health").get_json()["config_ok"] is False


def test_S17_short_jwt_secret_rejected(env):
    env.setenv("JWT_SECRET", "short")
    svapp.reset_state()
    with pytest.raises(svapp.ConfigError):
        svapp._load_config()


def test_S17_no_random_or_hardcoded_fallbacks_in_source():
    src = read("backend/app.py")
    assert "token_hex(32))" not in src
    assert "os.environ.get('FLASK_SECRET_KEY'" not in src and "onrender" not in src


def test_S5_legacy_secret_stays_replaceable_after_legacy_unlock(client, google, fake_db, legacy, clock):
    v = legacy["vaults"][1]
    seed_legacy_user(fake_db, v, "hugo01", totp_secret=TOTP)        # confirmed IS NULL
    r = client.post("/api/unlock/verify-share", json={"username": "hugo01", "password": v["password"],
                                                     "local_share": v["local_share"]})
    assert r.get_json()["totp_legacy"] is True
    assert unlock(client, "hugo01", v["password"], v["local_share"], TOTP).status_code == 200
    assert fake_db.rows("totp_secrets", username="hugo01")[0].get("confirmed") is None
    clock.advance(30)
    secret, _ = enroll_totp(client, google, "hugo01", v["password"], v["local_share"], sub="g-hugo01", share1=v["share1"])
    assert secret != TOTP and fake_db.rows("totp_secrets", username="hugo01")[0]["confirmed"] is True


# Requirement: backend authorization verified for EVERY route ------------------------
ROUTE_PROOF = {
    # endpoint                  -> what authorizes it
    "healthz": "public (liveness)",
    "health": "public (no data)",
    "register_init": "public, rate-limited; refuses existing usernames",
    "google_callback": "OAuth state (random reg_id) + Google code + verified id_token",
    "register_result": "reg_id + browser nonce, one-time",
    "totp_setup": "share-verified token (password + local share) -> starts Google step-up",
    "totp_setup_complete": "step-up id + browser nonce, one-time, after Google binding check",
    "rotate_init": "vault token + fresh single-use TOTP + new password -> starts Google step-up",
    "rotate_result": "step-up id + browser nonce, one-time",
    "session_revoke_all": "vault token",
    "unlock_verify_share": "password + local share, rate-limited",
    "unlock_complete": "share-verified token + single-use TOTP",
    "recovery_init": "public, rate-limited; reveals nothing",
    "recovery_callback": "OAuth state + Google code + verified id_token + Google binding (also step-ups)",
    "recovery_complete": "recovery_id + browser nonce + single-use TOTP, attempt-capped",
    "add_password": "vault token",
    "get_passwords": "vault token",
    "update_password": "vault token; own entry only; compare-and-swap on the old ciphertext",  # pragma: allowlist secret
    "delete_password": "vault token; own entry only (never share2 rows)",  # pragma: allowlist secret
    "static": "flask static (no folder configured)",
}


def test_every_route_has_an_explicit_authorization_story():
    endpoints = {r.endpoint for r in svapp.app.url_map.iter_rules()}
    unknown = {e for e in endpoints if e not in ROUTE_PROOF and not e.startswith("retired")}
    assert unknown == set(), f"new route(s) without an authorization review: {unknown}"


def test_protected_routes_reject_anonymous_calls(client):
    for path in ("/api/totp/setup", "/api/unlock/complete"):
        assert client.post(path, json={}).status_code in (400, 401)
    for path in ("/api/add_password", "/api/get_passwords", "/api/update_password", "/api/delete_password"):
        assert client.post(path, json={}).status_code == 401
    assert client.post("/api/register/result", json={"reg_id": "x", "nonce": NONCE}).status_code == 404
    assert client.post("/api/recovery/complete", json={"recovery_id": "x", "nonce": NONCE, "totp_code": "123456",
                                                       "new_password": "longenough"}).status_code == 404
