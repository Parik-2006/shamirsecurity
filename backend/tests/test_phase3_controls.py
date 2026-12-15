"""Phase 3 controls: session revocation, lockout-resistant rate limits, Google step-up
for TOTP enrolment, and master-key rotation (= revocation of compromised shares)."""
import urllib.parse

import app as svapp
from conftest import NONCE, current_code, enroll_totp, register, seed_legacy_user, start_recovery, stepup, unlock

TOTP = "JBSWY3DPEHPK3PXP"
PW = "correct horse 1"


def bearer(tok):
    return {"Authorization": f"Bearer {tok}"}


def qs(resp):
    return dict(urllib.parse.parse_qsl(urllib.parse.urlparse(resp.headers["Location"]).query))


def registered_with_totp(client, google, clock, username="alice01", sub="google-sub-alice", entries=()):
    _r, _cb, res = register(client, google, username=username, sub=sub)
    local, tok = res.get_json()["local_share"], res.get_json()["vault_token"]
    for name, pw in entries:
        assert client.post("/api/add_password", json={"service_name": name, "service_username": "u",
                                                      "password_to_save": pw}, headers=bearer(tok)).status_code == 200
    clock.advance(30)
    secret, done = enroll_totp(client, google, username, PW, local, sub=sub)
    return local, secret, done["vault_token"]


def plaintexts(client, tok):
    r = client.post("/api/get_passwords", json={}, headers=bearer(tok))
    assert r.status_code == 200, r.get_json()
    return sorted(p["password"] for p in r.get_json()["passwords"])


# ============================================================================ session revocation
def test_revoke_all_invalidates_every_existing_vault_token(client, google, clock):
    local, secret, tok = registered_with_totp(client, google, clock)
    clock.advance(30)
    tok2 = unlock(client, "alice01", PW, local, secret).get_json()["vault_token"]
    assert client.post("/api/session/revoke-all", json={}, headers=bearer(tok)).status_code == 200
    for t in (tok, tok2):
        r = client.post("/api/get_passwords", json={}, headers=bearer(t))
        assert r.status_code == 401 and r.get_json()["code"] == "SESSION_REVOKED"
    clock.advance(30)
    fresh = unlock(client, "alice01", PW, local, secret).get_json()["vault_token"]
    assert client.post("/api/get_passwords", json={}, headers=bearer(fresh)).status_code == 200


def test_recovery_and_totp_enrolment_sign_out_other_sessions(client, google, fake_db, clock, legacy):
    local, secret, tok = registered_with_totp(client, google, clock)
    rid, _cb = start_recovery(client, google, "alice01", "google-sub-alice")
    clock.advance(30)
    r = client.post("/api/recovery/complete", json={"recovery_id": rid, "nonce": NONCE, "totp_code": current_code(secret),
                                                    "new_password": "brand new pw"})
    assert r.status_code == 200
    assert client.post("/api/get_passwords", json={}, headers=bearer(tok)).status_code == 401
    assert client.post("/api/get_passwords", json={}, headers=bearer(r.get_json()["vault_token"])).status_code == 200

    v = legacy["vaults"][1]
    seed_legacy_user(fake_db, v, "lena01", totp_secret=TOTP)
    old = unlock(client, "lena01", v["password"], v["local_share"], TOTP).get_json()["vault_token"]
    clock.advance(30)
    enroll_totp(client, google, "lena01", v["password"], v["local_share"], sub="g-lena", share1=v["share1"])
    assert client.post("/api/get_passwords", json={}, headers=bearer(old)).status_code == 401


def test_session_check_fails_closed_when_database_is_unreachable(client, google, fake_db, clock):
    _l, _s, tok = registered_with_totp(client, google, clock)
    fake_db.fail_tables.add("vault_accounts")
    r = client.post("/api/get_passwords", json={}, headers=bearer(tok))
    assert r.status_code == 503 and r.get_json()["code"] == "SESSION_CHECK_UNAVAILABLE"


def test_vault_token_without_epoch_is_rejected(client, google, clock):
    registered_with_totp(client, google, clock)
    forged_old_format = svapp.seal_token("vault", 600, u="alice01", k="12345")   # no epoch claim
    assert client.post("/api/get_passwords", json={}, headers=bearer(forged_old_format)).status_code == 401


# ============================================================================ lockout prevention
def test_stranger_cannot_lock_the_owner_out_of_unlock(client, fake_db, legacy):
    v = legacy["vaults"][1]
    seed_legacy_user(fake_db, v, "owner01", totp_secret=TOTP)
    attacker = {"X-Real-IP": "203.0.113.66"}
    codes = [client.post("/api/unlock/verify-share", headers=attacker,
                         json={"username": "owner01", "password": "wrong", "local_share": "x"}).status_code
             for _ in range(12)]
    assert codes[-1] == 429                                       # attacker is throttled …
    ok = client.post("/api/unlock/verify-share", headers={"X-Real-IP": "198.51.100.7"},
                     json={"username": "owner01", "password": v["password"], "local_share": v["local_share"]})
    assert ok.status_code == 200                                  # … the owner is not


def test_distributed_guessing_on_one_account_is_still_bounded(client, fake_db, legacy, monkeypatch):
    v = legacy["vaults"][1]
    seed_legacy_user(fake_db, v, "target01", totp_secret=TOTP)
    statuses = [client.post("/api/unlock/verify-share", headers={"X-Real-IP": f"10.0.{i // 250}.{i % 250}"},
                            json={"username": "target01", "password": "wrong", "local_share": "x"}).status_code
                for i in range(305)]
    assert statuses.count(429) >= 5 and statuses[-1] == 429


def test_totp_attempts_are_capped_per_share_session_and_per_user(client, fake_db, legacy):
    v = legacy["vaults"][1]
    seed_legacy_user(fake_db, v, "pia01", totp_secret=TOTP)

    def new_token():
        return client.post("/api/unlock/verify-share", json={"username": "pia01", "password": v["password"],
                                                             "local_share": v["local_share"]}).get_json()["session_token"]
    tok = new_token()
    codes = [client.post("/api/unlock/complete", json={"session_token": tok, "totp_code": "000000"}).status_code
             for _ in range(6)]
    assert codes == [401] * 5 + [429]                             # per share-session cap
    seen = []
    for _ in range(6):                                            # fresh sessions keep going until the user ceiling
        t = new_token()
        seen += [client.post("/api/unlock/complete", json={"session_token": t, "totp_code": "000000"}).status_code
                 for _ in range(5)]
    assert 429 in seen and seen.count(401) <= 30 - 5


# ============================================================================ TOTP enrolment step-up
def test_password_and_file_alone_cannot_enrol_an_authenticator(client, google, fake_db, legacy):
    """Thief with password + local file but not the owner's Google account."""
    v = legacy["vaults"][1]
    seed_legacy_user(fake_db, v, "quinn01", totp_secret=TOTP, google_sub="g-quinn-owner")
    tok = client.post("/api/unlock/verify-share", json={"username": "quinn01", "password": v["password"],
                                                       "local_share": v["local_share"]}).get_json()["session_token"]
    r = client.post("/api/totp/setup", json={"session_token": tok, "nonce": NONCE})
    assert r.status_code == 200 and r.get_json()["status"] == "redirect" and "secret" not in r.get_json()
    sid, cb = stepup(client, google, "/api/totp/setup", {"session_token": tok}, "g-thief")
    assert qs(cb) == {"stepup_error": "GOOGLE_ACCOUNT_MISMATCH"}
    assert client.post("/api/totp/setup/complete", json={"stepup_id": sid, "nonce": NONCE}).status_code in (401, 410)
    assert fake_db.rows("totp_secrets", username="quinn01")[0]["secret"] == TOTP   # untouched


def test_unbound_legacy_vault_requires_the_drive_share_that_matches(client, google, fake_db, legacy):
    v, other = legacy["vaults"][1], legacy["vaults"][2]
    seed_legacy_user(fake_db, v, "rosa01")
    tok = client.post("/api/unlock/verify-share", json={"username": "rosa01", "password": v["password"],
                                                       "local_share": v["local_share"]}).get_json()["session_token"]
    google.put_file("g-thief", "rosa01", other["share1"])             # a share1 from a different vault
    _sid, cb = stepup(client, google, "/api/totp/setup", {"session_token": tok}, "g-thief")
    assert qs(cb) == {"stepup_error": "GOOGLE_ACCOUNT_MISMATCH"}
    assert not fake_db.rows("totp_secrets", username="rosa01")
    assert not (fake_db.rows("vault_accounts", username="rosa01")[0].get("google_sub"))

    google.put_file("g-rosa", "rosa01", v["share1"])
    sid, cb = stepup(client, google, "/api/totp/setup", {"session_token": tok}, "g-rosa")
    assert qs(cb)["stepup"] == "totp"
    assert fake_db.rows("vault_accounts", username="rosa01")[0]["google_sub"] == "g-rosa"   # now bound


def test_stepup_result_is_one_time_and_bound_to_the_browser(client, google, fake_db, legacy):
    v = legacy["vaults"][1]
    seed_legacy_user(fake_db, v, "sam01", google_sub="g-sam")
    tok = client.post("/api/unlock/verify-share", json={"username": "sam01", "password": v["password"],
                                                       "local_share": v["local_share"]}).get_json()["session_token"]
    sid, _cb = stepup(client, google, "/api/totp/setup", {"session_token": tok}, "g-sam")
    assert client.post("/api/totp/setup/complete", json={"stepup_id": sid, "nonce": "z" * 43}).status_code == 404
    assert client.post("/api/rotate/result", json={"stepup_id": sid, "nonce": NONCE}).status_code == 404   # wrong purpose
    assert client.post("/api/recovery/complete", json={"recovery_id": sid, "nonce": NONCE, "totp_code": "123456",
                                                       "new_password": "longenough"}).status_code == 404
    assert client.post("/api/totp/setup/complete", json={"stepup_id": sid, "nonce": NONCE}).status_code == 200
    assert client.post("/api/totp/setup/complete", json={"stepup_id": sid, "nonce": NONCE}).status_code == 410
    row = [r for r in fake_db.tables["recovery_sessions"] if r["recovery_id"] == sid][0]
    assert row["payload_enc"] is None and row["result_enc"] is None


# ============================================================================ key rotation
def rotate(client, google, tok, secret, new_pw="rotated pw 1", sub="google-sub-alice"):
    sid, cb = stepup(client, google, "/api/rotate/init", {"totp_code": current_code(secret), "new_password": new_pw},
                     sub, headers=bearer(tok))
    return sid, cb


def test_rotation_reencrypts_entries_and_revokes_all_old_shares(client, google, fake_db, clock):
    local, secret, tok = registered_with_totp(client, google, clock, entries=[("mail", "pw-1"), ("bank", "pw-2")])
    old_share2 = fake_db.rows("shares", username="alice01")[0]["share_data"]
    old_cipher = sorted(r["encrypted_password"] for r in fake_db.rows("shares", username="alice01")
                        if r.get("encrypted_password"))
    clock.advance(30)
    sid, cb = rotate(client, google, tok, secret)
    assert qs(cb)["stepup"] == "rotate"
    res = client.post("/api/rotate/result", json={"stepup_id": sid, "nonce": NONCE})
    assert res.status_code == 200
    new_local, new_tok = res.get_json()["new_local_share"], res.get_json()["vault_token"]

    assert plaintexts(client, new_tok) == ["pw-1", "pw-2"]                      # same data, new key
    assert fake_db.rows("shares", username="alice01")[0]["share_data"] != old_share2
    assert sorted(r["encrypted_password"] for r in fake_db.rows("shares", username="alice01")
                  if r.get("encrypted_password")) != old_cipher
    assert client.post("/api/get_passwords", json={}, headers=bearer(tok)).status_code == 401   # old session dead

    clock.advance(30)
    old_file = unlock(client, "alice01", PW, local, secret)                     # old local share is revoked
    assert old_file.status_code == 409 and old_file.get_json()["code"] == "KEY_MISMATCH"
    clock.advance(30)
    assert unlock(client, "alice01", "rotated pw 1", new_local, secret).status_code == 200

    rid, _ = start_recovery(client, google, "alice01", "google-sub-alice")      # Drive holds old + new share1
    clock.advance(30)
    rec = client.post("/api/recovery/complete", json={"recovery_id": rid, "nonce": NONCE,
                                                      "totp_code": current_code(secret), "new_password": "after rot"})
    assert rec.status_code == 200 and rec.get_json()["key_status"] == "verified"
    assert plaintexts(client, rec.get_json()["vault_token"]) == ["pw-1", "pw-2"]
    assert client.post("/api/rotate/result", json={"stepup_id": sid, "nonce": NONCE}).status_code == 410


def test_rotation_crash_after_drive_write_leaves_old_key_working(client, google, fake_db, clock):
    local, secret, tok = registered_with_totp(client, google, clock, entries=[("mail", "pw-1")])
    fake_db.rotate_fail = True
    clock.advance(30)
    _sid, cb = rotate(client, google, tok, secret)
    assert qs(cb) == {"stepup_error": "ROTATION_CONFLICT"}
    assert len(google.drives["google-sub-alice"]) == 2                          # new share1 was written first
    clock.advance(30)
    assert unlock(client, "alice01", PW, local, secret).status_code == 200       # nothing in the DB changed
    fake_db.rotate_fail = False
    rid, _ = start_recovery(client, google, "alice01", "google-sub-alice")
    clock.advance(30)
    rec = client.post("/api/recovery/complete", json={"recovery_id": rid, "nonce": NONCE,
                                                      "totp_code": current_code(secret), "new_password": "still ok"})
    assert rec.status_code == 200 and plaintexts(client, rec.get_json()["vault_token"]) == ["pw-1"]


def test_rotation_aborts_if_an_entry_is_added_concurrently(client, google, fake_db, clock, monkeypatch):
    local, secret, tok = registered_with_totp(client, google, clock, entries=[("mail", "pw-1")])
    real_upload = google.upload

    def upload_and_race(service, username, share1):
        real_upload(service, username, share1)
        fake_db.table("shares").insert({"username": username, "service_name": "late",
                                        "encrypted_password": "gAAAA-concurrent"}).execute()
    monkeypatch.setattr(svapp, "drive_upload_share1", upload_and_race)
    clock.advance(30)
    _sid, cb = rotate(client, google, tok, secret)
    assert qs(cb) == {"stepup_error": "ROTATION_CONFLICT"}
    clock.advance(30)
    assert unlock(client, "alice01", PW, local, secret).status_code == 200


def test_rotation_aborts_if_an_entry_is_edited_concurrently(client, google, fake_db, clock, monkeypatch):
    local, secret, tok = registered_with_totp(client, google, clock, entries=[("mail", "pw-1")])
    real_upload = google.upload
    edit_responses = []

    def upload_and_edit(service, username, share1):
        real_upload(service, username, share1)
        edit_responses.append(client.post("/api/update_password", headers=bearer(tok), json={
            "id": fake_db.rows("shares", username=username)[1]["id"],
            "service_name": "mail-updated",
            "service_username": "owner",
            "password_to_save": "pw-updated",  # pragma: allowlist secret
        }))

    monkeypatch.setattr(svapp, "drive_upload_share1", upload_and_edit)
    clock.advance(30)
    _sid, cb = rotate(client, google, tok, secret)
    assert edit_responses[0].status_code == 200
    assert qs(cb) == {"stepup_error": "ROTATION_CONFLICT"}
    clock.advance(30)
    assert unlock(client, "alice01", PW, local, secret).status_code == 200
    assert plaintexts(client, tok) == ["pw-updated"]


def test_rotation_requires_totp_and_the_owners_google_account(client, google, fake_db, clock):
    local, secret, tok = registered_with_totp(client, google, clock, entries=[("mail", "pw-1")])
    share2 = fake_db.rows("shares", username="alice01")[0]["share_data"]
    r = client.post("/api/rotate/init", headers=bearer(tok),
                    json={"totp_code": "000000", "new_password": "rotated pw 1", "nonce": NONCE})
    assert r.status_code == 401 and r.get_json()["code"] == "TOTP_INVALID"
    assert client.post("/api/rotate/init", json={"totp_code": "000000", "new_password": "x" * 10,
                                                 "nonce": NONCE}).status_code == 401           # no vault token
    clock.advance(30)
    _sid, cb = rotate(client, google, tok, secret, sub="g-someone-else")
    assert qs(cb) == {"stepup_error": "GOOGLE_ACCOUNT_MISMATCH"}
    assert fake_db.rows("shares", username="alice01")[0]["share_data"] == share2
    assert len(google.drives.get("g-someone-else", [])) == 0
