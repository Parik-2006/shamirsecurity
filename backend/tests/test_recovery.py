"""Recovery: compatibility with existing vaults/local shares, repeatability, empty vaults,
user-chosen passwords, and reconstruction vs. revocation."""
import urllib.parse

from conftest import NONCE, current_code, seed_legacy_user, start_recovery, unlock
import app as svapp

TOTP = "JBSWY3DPEHPK3PXP"


def complete(client, rid, pw="my-new-password", offset=0, nonce=NONCE):
    return client.post("/api/recovery/complete", json={"recovery_id": rid, "nonce": nonce,
                                                       "totp_code": current_code(TOTP, offset),
                                                       "new_password": pw})


def legacy_user(fake_db, google, v, name, sub="g-owner", entries=True):
    seed_legacy_user(fake_db, v, name, totp_secret=TOTP, with_entries=entries)
    google.put_file(sub, name, v["share1"])


def test_recovery_of_existing_legacy_vault(client, google, fake_db, legacy, clock):
    v = legacy["vaults"][2]
    legacy_user(fake_db, google, v, "leg2")
    share2_before = fake_db.rows("shares", username="leg2")[0]["share_data"]
    rid, cb = start_recovery(client, google, "leg2", "g-owner")
    assert cb.headers["Location"] == f"https://sv-test.example.com/?recovery_totp=1&recovery_id={urllib.parse.quote(rid)}"
    r = complete(client, rid)
    body = r.get_json()
    assert r.status_code == 200, body
    assert body["key_status"] == "verified" and "golden_key" not in body
    # New file uses the password the USER chose and holds the ORIGINAL share3
    assert svapp.decrypt_local_share(body["new_local_share"], "my-new-password") == v["share3"]
    # Reconstruction, not rotation: nothing server-side changed
    assert fake_db.rows("shares", username="leg2")[0]["share_data"] == share2_before
    # The vault opens with the token, and the OLD local file + old password still unlocks
    got = client.post("/api/get_passwords", json={}, headers={"Authorization": f"Bearer {body['vault_token']}"})
    assert len(got.get_json()["passwords"]) == len(v["entries"])
    clock.advance(30)
    assert unlock(client, "leg2", v["password"], v["local_share"], TOTP).status_code == 200
    # Google binding recorded once the key was verified
    assert fake_db.rows("vault_accounts", username="leg2")[0]["google_sub"] == "g-owner"


def test_recovery_is_repeatable(client, google, fake_db, legacy, clock):
    v = legacy["vaults"][1]
    legacy_user(fake_db, google, v, "rep")
    files = []
    for i in range(3):
        rid, _ = start_recovery(client, google, "rep", "g-owner")
        r = complete(client, rid, pw=f"password-{i}")
        assert r.status_code == 200, r.get_json()
        files.append((r.get_json()["new_local_share"], f"password-{i}"))
        clock.advance(30)
    for pkg, pw in files:                              # every issued file is valid
        assert svapp.decrypt_local_share(pkg, pw) == v["share3"]
    clock.advance(30)
    assert unlock(client, "rep", "password-0", files[0][0], TOTP).status_code == 200


def test_recovery_of_empty_vault(client, google, fake_db, legacy):
    v = legacy["vaults"][0]
    legacy_user(fake_db, google, v, "empty1", entries=False)
    rid, _ = start_recovery(client, google, "empty1", "g-owner")
    r = complete(client, rid)
    assert r.status_code == 200 and r.get_json()["key_status"] == "empty"
    tok = r.get_json()["vault_token"]
    g = client.post("/api/get_passwords", json={}, headers={"Authorization": f"Bearer {tok}"})
    assert g.get_json()["empty"] is True
    # first write defines the verifier
    client.post("/api/add_password", json={"service_name": "s", "password_to_save": "p"},
                headers={"Authorization": f"Bearer {tok}"})
    assert fake_db.rows("vault_accounts", username="empty1")[0]["key_check"] == svapp.key_check_value(int(v["golden_key"]))


def test_recovery_password_is_user_chosen_and_validated(client, google, fake_db, legacy):
    v = legacy["vaults"][1]
    legacy_user(fake_db, google, v, "pwchk")
    rid, _ = start_recovery(client, google, "pwchk", "g-owner")
    assert complete(client, rid, pw="short").status_code == 400
    assert client.post("/api/recovery/complete", json={"recovery_id": rid, "nonce": NONCE,
                                                       "totp_code": current_code(TOTP)}).status_code == 400


def test_recovery_picks_the_verified_share1_among_duplicates(client, google, fake_db, legacy):
    v, other = legacy["vaults"][2], legacy["vaults"][1]
    legacy_user(fake_db, google, v, "dups")
    google.put_file("g-owner", "dups", other["share1"], mtime=9e12)   # newer but wrong file
    rid, _ = start_recovery(client, google, "dups", "g-owner")
    r = complete(client, rid)
    assert r.status_code == 200 and r.get_json()["key_status"] == "verified"
    assert svapp.decrypt_local_share(r.get_json()["new_local_share"], "my-new-password") == v["share3"]


def test_victim_of_old_rotation_bug_gets_explicit_mismatch_and_no_change(client, google, fake_db, legacy):
    v = legacy["vaults"][2]
    legacy_user(fake_db, google, v, "victim")
    # Simulate the OLD recovery: share2 rotated onto a new polynomial, Drive share1 untouched.
    rotated = svapp.make_random_shares(int(v["golden_key"]), 2, 3)[1]
    row = fake_db.rows("shares", username="victim")[0]
    row["share_data"] = f"{rotated[0]}-{rotated[1]}"
    rid, _ = start_recovery(client, google, "victim", "g-owner")
    r = complete(client, rid)
    assert r.status_code == 409 and r.get_json()["code"] == "KEY_MISMATCH"
    assert fake_db.rows("shares", username="victim")[0]["share_data"] == f"{rotated[0]}-{rotated[1]}"
    assert fake_db.rows("vault_accounts", username="victim") == []


def test_S8_recovery_with_a_different_google_account_is_refused(client, google, fake_db, legacy):
    v = legacy["vaults"][1]
    seed_legacy_user(fake_db, v, "bound", totp_secret=TOTP, google_sub="g-owner")
    google.put_file("g-attacker", "bound", v["share1"])
    _rid, cb = start_recovery(client, google, "bound", "g-attacker")
    assert "recovery_error=GOOGLE_ACCOUNT_MISMATCH" in cb.headers["Location"]


def test_recovery_requires_nonce_totp_and_is_single_use(client, google, fake_db, legacy, clock):
    v = legacy["vaults"][1]
    legacy_user(fake_db, google, v, "single")
    rid, _ = start_recovery(client, google, "single", "g-owner")
    assert complete(client, rid, nonce="z" * 43).status_code == 404
    bad = client.post("/api/recovery/complete", json={"recovery_id": rid, "nonce": NONCE,
                                                      "totp_code": "000000", "new_password": "my-new-password"})
    assert bad.status_code == 401
    assert complete(client, rid).status_code == 200
    clock.advance(30)
    assert complete(client, rid, offset=0).status_code == 410


def test_recovery_attempt_limit(client, google, fake_db, legacy):
    v = legacy["vaults"][1]
    legacy_user(fake_db, google, v, "brute")
    rid, _ = start_recovery(client, google, "brute", "g-owner")
    for _ in range(svapp.RECOVERY_MAX_ATTEMPTS):
        client.post("/api/recovery/complete", json={"recovery_id": rid, "nonce": NONCE,
                                                    "totp_code": "123456", "new_password": "my-new-password"})
    r = complete(client, rid)
    assert r.status_code == 429


def test_recovery_session_expires(client, google, fake_db, legacy, clock):
    v = legacy["vaults"][1]
    legacy_user(fake_db, google, v, "slow")
    rid, _ = start_recovery(client, google, "slow", "g-owner")
    clock.advance(svapp.RECOVERY_TTL + 1)
    assert complete(client, rid).status_code == 410


def test_recovery_without_share1_in_drive(client, google, fake_db, legacy):
    v = legacy["vaults"][1]
    seed_legacy_user(fake_db, v, "nofile", totp_secret=TOTP)
    _rid, cb = start_recovery(client, google, "nofile", "g-owner")
    assert "recovery_error=SHARE1_NOT_FOUND" in cb.headers["Location"]


def test_recovery_init_does_not_reveal_whether_user_exists(client, google, fake_db, legacy):
    seed_legacy_user(fake_db, legacy["vaults"][1], "exists", totp_secret=TOTP)
    a = client.post("/api/recovery/init", json={"username": "exists", "nonce": NONCE})
    b = client.post("/api/recovery/init", json={"username": "doesnotexist", "nonce": NONCE})
    assert a.status_code == b.status_code == 200
    assert set(a.get_json()) == set(b.get_json())


def test_recovery_callback_replay_refused(client, google, fake_db, legacy):
    v = legacy["vaults"][1]
    legacy_user(fake_db, google, v, "replay")
    rid, _ = start_recovery(client, google, "replay", "g-owner")
    again = client.get(f"/api/recovery/callback?state={urllib.parse.quote(rid)}&code=ok")
    assert "recovery_error=SESSION_ALREADY_USED" in again.headers["Location"]


def test_recovery_stores_share1_only_encrypted_and_wipes_it(client, google, fake_db, legacy):
    v = legacy["vaults"][1]
    legacy_user(fake_db, google, v, "wipe")
    rid, _ = start_recovery(client, google, "wipe", "g-owner")
    row = fake_db.rows("recovery_sessions", recovery_id=rid)[0]
    assert v["share1"] not in str(row) and row.get("share1_temp") is None
    complete(client, rid)
    assert fake_db.rows("recovery_sessions", recovery_id=rid)[0]["share1_enc"] is None
