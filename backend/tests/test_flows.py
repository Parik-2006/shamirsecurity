"""Integration tests: registration, unlock, TOTP enrolment, vault authorization."""
import urllib.parse

from conftest import (NONCE, current_code, enroll_totp, register, seed_legacy_user, unlock)
import app as svapp


# ----------------------------------------------------------------------------- registration
def test_registration_end_to_end(client, google, fake_db):
    reg_id, cb, res = register(client, google)
    loc = cb.headers["Location"]
    assert loc == "https://sv-test.example.com/download-share?reg_status=ok"
    body = res.get_json()
    assert res.status_code == 200 and body["username"] == "alice01"
    assert "golden_key" not in body and body["vault_token"]
    # share1 went to the user's own Drive, share2 to the DB, share3 to the browser (encrypted)
    s1 = google.drives["google-sub-alice"][0][1]
    s2 = fake_db.rows("shares", username="alice01")[0]["share_data"]
    s3 = svapp.decrypt_local_share(body["local_share"], "correct horse 1")
    k = svapp.recover_secret([svapp.parse_share(s1), svapp.parse_share(s2)])
    assert svapp.recover_secret([svapp.parse_share(s2), svapp.parse_share(s3)]) == k
    acct = fake_db.rows("vault_accounts", username="alice01")[0]
    assert acct["google_sub"] == "google-sub-alice" and acct["key_check"] == svapp.key_check_value(k)


def test_registration_result_is_one_time_and_nonce_bound(client, google, fake_db):
    google.next_sub = "g1"
    r = client.post("/api/register/init", json={"username": "bob_01", "password": "pw-12345678", "nonce": NONCE})
    reg_id = r.get_json()["reg_id"]
    early = client.post("/api/register/result", json={"reg_id": reg_id, "nonce": NONCE})
    assert early.status_code == 409
    client.get(f"/api/google/callback?state={urllib.parse.quote(reg_id)}&code=ok")
    wrong = client.post("/api/register/result", json={"reg_id": reg_id, "nonce": "x" * 43})
    assert wrong.status_code == 404
    ok = client.post("/api/register/result", json={"reg_id": reg_id, "nonce": NONCE})
    assert ok.status_code == 200
    again = client.post("/api/register/result", json={"reg_id": reg_id, "nonce": NONCE})
    assert again.status_code == 410
    row = fake_db.rows("pending_registrations", reg_id=reg_id)[0]
    assert row["secret_enc"] is None and row["local_share"] == ""


def test_registration_callback_cannot_be_replayed(client, google):
    reg_id, _cb, _res = register(client, google)
    again = client.get(f"/api/google/callback?state={urllib.parse.quote(reg_id)}&code=ok")
    assert "error=REGISTRATION_ALREADY_USED" in again.headers["Location"]


def test_registration_expires(client, google, clock):
    r = client.post("/api/register/init", json={"username": "late_user", "password": "pw-12345678", "nonce": NONCE})
    clock.advance(svapp.REGISTRATION_TTL + 1)
    cb = client.get(f"/api/google/callback?state={r.get_json()['reg_id']}&code=ok")
    assert "error=REGISTRATION_EXPIRED" in cb.headers["Location"]


def test_registration_validation(client):
    bad = [
        {"username": "a", "password": "pw-12345678", "nonce": NONCE},
        {"username": "bad name", "password": "pw-12345678", "nonce": NONCE},
        {"username": "x' or 1=1", "password": "pw-12345678", "nonce": NONCE},
        {"username": "goodname", "password": "short", "nonce": NONCE},
        {"username": "goodname", "password": "pw-12345678", "nonce": "short"},
        {"username": "goodname", "password": "pw-12345678"},
    ]
    for b in bad:
        assert client.post("/api/register/init", json=b).status_code == 400, b
    assert client.post("/api/register/init", data="nope").status_code == 400


def test_concurrent_registration_of_same_name_cannot_create_two_vaults(client, google, fake_db):
    google.next_sub = "g-a"
    r1 = client.post("/api/register/init", json={"username": "race_user", "password": "pw-12345678", "nonce": NONCE})
    r2 = client.post("/api/register/init", json={"username": "race_user", "password": "pw-87654321", "nonce": NONCE})
    c1 = client.get(f"/api/google/callback?state={r1.get_json()['reg_id']}&code=ok")
    c2 = client.get(f"/api/google/callback?state={r2.get_json()['reg_id']}&code=ok")
    assert c1.headers["Location"].endswith("reg_status=ok")
    assert "error=USERNAME_TAKEN" in c2.headers["Location"]
    assert len(fake_db.rows("shares", username="race_user")) == 1


def test_registration_rolls_back_account_lock_if_share2_write_fails(client, google, fake_db):
    google.next_sub = "g-a"
    r = client.post("/api/register/init", json={"username": "flaky_user", "password": "pw-12345678", "nonce": NONCE})
    fake_db.fail_tables.add("shares")
    cb = client.get(f"/api/google/callback?state={r.get_json()['reg_id']}&code=ok")
    assert "error=REGISTRATION_FAILED" in cb.headers["Location"]
    assert fake_db.rows("vault_accounts", username="flaky_user") == []


# ----------------------------------------------------------------------------- unlock + TOTP
def test_new_user_unlock_with_totp_enrolment_then_vault_roundtrip(client, google, fake_db, clock):
    _reg, _cb, res = register(client, google)
    local = res.get_json()["local_share"]
    token = res.get_json()["vault_token"]
    h = {"Authorization": f"Bearer {token}"}
    assert client.post("/api/add_password", json={"service_name": "mail", "service_username": "a",
                                                  "password_to_save": "s3cret"}, headers=h).status_code == 200

    secret, done = enroll_totp(client, google, "alice01", "correct horse 1", local)
    assert done["key_status"] == "verified"
    clock.advance(30)
    r = unlock(client, "alice01", "correct horse 1", local, secret)
    assert r.status_code == 200, r.get_json()
    v = client.post("/api/get_passwords", json={}, headers={"Authorization": f"Bearer {r.get_json()['vault_token']}"})
    assert [{k: p[k] for k in ("service", "username", "password")} for p in v.get_json()["passwords"]] == \
        [{"service": "mail", "username": "a", "password": "s3cret"}]


def test_existing_legacy_user_unlocks_with_existing_file_and_totp(client, fake_db, legacy, clock):
    v = legacy["vaults"][2]
    seed_legacy_user(fake_db, v, "legacy2", totp_secret="JBSWY3DPEHPK3PXP")
    r = unlock(client, "legacy2", v["password"], v["local_share"], "JBSWY3DPEHPK3PXP")
    assert r.status_code == 200, r.get_json()
    assert r.get_json()["key_status"] == "verified"
    got = client.post("/api/get_passwords", json={},
                      headers={"Authorization": f"Bearer {r.get_json()['vault_token']}"}).get_json()
    assert sorted(p["password"] for p in got["passwords"]) == sorted(e["plain"] for e in v["entries"])
    # verifier pinned only after real decryption succeeded
    assert fake_db.rows("vault_accounts", username="legacy2")[0]["key_check"] == svapp.key_check_value(int(v["golden_key"]))


def test_legacy_empty_vault_unlock_reports_empty_and_does_not_pin(client, fake_db, legacy):
    v = legacy["vaults"][0]
    assert v["entries"] == []
    seed_legacy_user(fake_db, v, "legacy_empty", totp_secret="JBSWY3DPEHPK3PXP")
    r = unlock(client, "legacy_empty", v["password"], v["local_share"], "JBSWY3DPEHPK3PXP")
    assert r.status_code == 200 and r.get_json()["key_status"] == "empty"
    # A session-state row is created, but the key verifier is NOT pinned for an empty vault.
    assert [a.get("key_check") for a in fake_db.rows("vault_accounts", username="legacy_empty")] == [None]
    g = client.post("/api/get_passwords", json={}, headers={"Authorization": f"Bearer {r.get_json()['vault_token']}"})
    assert g.get_json() == {"status": "success", "passwords": [], "undecryptable": 0, "empty": True}


def test_wrong_key_is_reported_not_shown_as_empty_vault(client, fake_db, legacy):
    a, b = legacy["vaults"][1], legacy["vaults"][2]
    # share2 of one vault + entries of another = shares that reconstruct the wrong key
    fake_db.table("shares").insert({"username": "mixed", "share_data": a["share2"]}).execute()
    for e in b["entries"]:
        fake_db.table("shares").insert({"username": "mixed", "encrypted_password": e["encrypted_password"],
                                        "service_name": "x"}).execute()
    fake_db.table("totp_secrets").insert({"username": "mixed", "secret": "JBSWY3DPEHPK3PXP"}).execute()
    r = unlock(client, "mixed", a["password"], a["local_share"], "JBSWY3DPEHPK3PXP")
    assert r.status_code == 409 and r.get_json()["code"] == "KEY_MISMATCH"
    tok = svapp.issue_vault_token("mixed", int(a["golden_key"]))
    g = client.post("/api/get_passwords", json={}, headers={"Authorization": f"Bearer {tok}"})
    assert g.status_code == 409 and g.get_json()["code"] == "KEY_MISMATCH"
    w = client.post("/api/add_password", json={"service_name": "s", "password_to_save": "p"},
                    headers={"Authorization": f"Bearer {tok}"})
    assert w.status_code == 409


def test_unlock_rejects_wrong_password_and_unknown_user_identically(client, fake_db, legacy):
    v = legacy["vaults"][1]
    seed_legacy_user(fake_db, v, "known", totp_secret="JBSWY3DPEHPK3PXP")
    a = client.post("/api/unlock/verify-share", json={"username": "known", "password": "wrong-pw",
                                                     "local_share": v["local_share"]})
    b = client.post("/api/unlock/verify-share", json={"username": "nobody", "password": v["password"],
                                                     "local_share": v["local_share"]})
    assert a.status_code == b.status_code == 401
    assert a.get_json() == b.get_json()


def test_totp_setup_flow_for_user_without_authenticator(client, google, fake_db, legacy, clock):
    v = legacy["vaults"][1]
    seed_legacy_user(fake_db, v, "nototp")
    r = client.post("/api/unlock/verify-share", json={"username": "nototp", "password": v["password"],
                                                     "local_share": v["local_share"]})
    assert r.get_json()["totp_enrolled"] is False
    secret, _ = enroll_totp(client, google, "nototp", v["password"], v["local_share"], sub="g-nototp", share1=v["share1"])
    row = fake_db.rows("totp_secrets", username="nototp")[0]
    assert row["confirmed"] is True
    assert row["secret"].startswith(svapp.TOTP_ENC_PREFIX) and secret not in row["secret"]


# ----------------------------------------------------------------------------- vault authorization
def test_vault_ops_require_a_valid_vault_token(client, fake_db):
    for path in ("/api/get_passwords", "/api/add_password"):
        assert client.post(path, json={"username": "alice01", "golden_key": "1"}).status_code == 401
        assert client.post(path, json={}, headers={"Authorization": "Bearer garbage"}).status_code == 401


def test_vault_token_is_bound_to_its_user(client, google, fake_db):
    _r, _c, res_a = register(client, google, "alice01", sub="ga")
    _r, _c, res_b = register(client, google, "bobby01", "pw-bob-12345", sub="gb")
    ta, tb = res_a.get_json()["vault_token"], res_b.get_json()["vault_token"]
    client.post("/api/add_password", json={"service_name": "a-only", "password_to_save": "A"},
                headers={"Authorization": f"Bearer {ta}"})
    # body username is ignored; the token decides
    got = client.post("/api/get_passwords", json={"username": "alice01"},
                      headers={"Authorization": f"Bearer {tb}"}).get_json()
    assert got["passwords"] == [] and got["empty"] is True
    assert fake_db.rows("shares", username="bobby01", service_name="a-only") == []


def test_vault_token_expires(client, google, clock):
    _r, _c, res = register(client, google)
    tok = res.get_json()["vault_token"]
    clock.advance(svapp.VAULT_SESSION_TTL + 1)
    r = client.post("/api/get_passwords", json={}, headers={"Authorization": f"Bearer {tok}"})
    assert r.status_code == 401 and r.get_json()["code"] == "SESSION_EXPIRED"


def test_share_token_cannot_be_used_as_vault_token_and_vice_versa(client, google, fake_db, legacy):
    v = legacy["vaults"][1]
    seed_legacy_user(fake_db, v, "legacy1", totp_secret="JBSWY3DPEHPK3PXP")
    st = client.post("/api/unlock/verify-share", json={"username": "legacy1", "password": v["password"],
                                                      "local_share": v["local_share"]}).get_json()["session_token"]
    assert client.post("/api/get_passwords", json={}, headers={"Authorization": f"Bearer {st}"}).status_code == 401
    vt = svapp.issue_vault_token("legacy1", int(v["golden_key"]))
    r = client.post("/api/unlock/complete", json={"session_token": vt, "totp_code": current_code("JBSWY3DPEHPK3PXP")})
    assert r.status_code == 401
