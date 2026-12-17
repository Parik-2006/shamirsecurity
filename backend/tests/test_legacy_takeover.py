"""Legacy-vault takeover: everything readable before containment proves nothing.

The attacker in this file holds the WHOLE exposed row set of a vault created by the old
code: golden key, share1, share2 and the plaintext authenticator secret. From those they
can compute share3 and wrap it in a share file with a password of their own.

First half: the legacy rows are still in the database, so the refusals come from the code
and not from missing data. Second half: the rows are gone (the owner-approved cleanup) and
the name is free again.
"""
import json
import urllib.parse

import pytest

import app as svapp
from conftest import (NONCE, current_code, enroll_totp, register, seed_legacy_user, seed_vault,
                      start_recovery, stepup, unlock)

LEAKED_TOTP = "JBSWY3DPEHPK3PXP"  # pragma: allowlist secret
ATTACKER_PW = "attacker password"
NAME = "oldname1"
TABLES = ("shares", "pending_registrations", "recovery_sessions", "totp_secrets", "vault_accounts")


def bearer(tok):
    return {"Authorization": f"Bearer {tok}"}


def state(db, *tables):
    return json.dumps({t: db.tables.get(t, []) for t in tables or TABLES}, sort_keys=True, default=str)


def forged_file(v):
    """share3 computed from the leaked key and share2, in a current-format file."""
    x, y = svapp.share_at([(0, int(v["golden_key"])), svapp.parse_share(v["share2"])], 3)
    assert f"{x}-{y}" == v["share3"]
    return svapp.encrypt_share(f"{x}-{y}", ATTACKER_PW)


def leaked_rows(db, v, name=NAME):
    """Exactly what the old backend stored."""
    seed_legacy_user(db, v, name, totp_secret=LEAKED_TOTP)
    db.table("pending_registrations").insert({
        "reg_id": "old-reg", "username": name, "share1": v["share1"], "golden_key": v["golden_key"],
        "local_share": v["local_share"], "created_at": svapp.time.time(), "completed": True}).execute()
    db.table("recovery_sessions").insert({
        "recovery_id": "old-rec", "username": name, "created_at": svapp.time.time(), "oauth_done": True,
        "totp_done": False, "completed": False, "share1_temp": v["share1"]}).execute()


def delete_vault(db, name=NAME):
    """The effect of the owner-approved cleanup on one vault."""
    for t in TABLES:
        db.tables[t] = [r for r in db.tables.get(t, []) if r.get("username") != name]


@pytest.fixture
def v(legacy):
    return legacy["vaults"][2]


# How far an account row can have been filled in without a registration by this code.
UNBOUND = {
    "no account row": None,
    "empty row": {},
    "verifier only (audit backfill)": {"key_check": True},
    "Google binding only": {"google_sub": "g-attacker"},
}


@pytest.fixture(params=list(UNBOUND), ids=lambda k: k.replace(" ", "-"))
def exposed(request, fake_db, v, clock):
    leaked_rows(fake_db, v)
    row = UNBOUND[request.param]
    if row is not None:
        row = {**row, **({"key_check": svapp.key_check_value(int(v["golden_key"]))} if "key_check" in row else {})}
        fake_db.table("vault_accounts").insert({"username": NAME, "session_epoch": 0, **row}).execute()
    return v


# ===================================================== the legacy rows are still there
def test_leaked_data_cannot_unlock(client, fake_db, exposed):
    before = state(fake_db)
    for password, file in ((ATTACKER_PW, forged_file(exposed)), (exposed["password"], exposed["local_share"])):
        r = client.post("/api/unlock/verify-share", json={"username": NAME, "password": password, "local_share": file})
        unknown = client.post("/api/unlock/verify-share", json={"username": "nobody99", "password": password,
                                                                "local_share": file})
        assert r.status_code == unknown.status_code == 401
        assert r.get_json() == unknown.get_json()                    # says nothing about the vault
    assert state(fake_db) == before


def test_a_share_session_does_not_help_either(client, fake_db, exposed):
    """A session issued before the hardening was deployed (tokens live for minutes)."""
    tok = svapp.seal_token("share_verified", 600, u=NAME, s3=exposed["share3"])
    r = client.post("/api/unlock/complete", json={"session_token": tok, "totp_code": current_code(LEAKED_TOTP)})
    assert r.status_code == 401 and "vault_token" not in r.get_json()


def test_vault_tokens_are_neither_issued_nor_accepted(client, fake_db, exposed):
    k = exposed["golden_key"]
    with pytest.raises(svapp.ApiError):
        svapp.issue_vault_token(NAME, int(k))
    tok = svapp.seal_token("vault", 600, u=NAME, k=k, e=0)
    before = state(fake_db)
    for path, body in (("/api/get_passwords", {}), ("/api/delete_password", {"id": 2}),
                       ("/api/add_password", {"service_name": "s", "password_to_save": "p"}),
                       ("/api/session/revoke-all", {}),
                       ("/api/rotate/init", {"totp_code": current_code(LEAKED_TOTP), "new_password": ATTACKER_PW,
                                             "nonce": NONCE})):
        assert client.post(path, json=body, headers=bearer(tok)).status_code == 401, path
    assert state(fake_db) == before


def test_a_leaked_share1_in_drive_is_not_proof_of_ownership(client, google, fake_db, exposed):
    """The old takeover: put the leaked share1 in your own Drive, then bind, re-enrol or rotate."""
    google.put_file("g-attacker", NAME, exposed["share1"])
    before = state(fake_db, "shares", "totp_secrets", "vault_accounts")
    tok = svapp.seal_token("share_verified", 600, u=NAME, s3=exposed["share3"])
    sid, cb = stepup(client, google, "/api/totp/setup", {"session_token": tok}, "g-attacker")
    assert "stepup_error=GOOGLE_ACCOUNT_MISMATCH" in cb.headers["Location"]
    assert client.post("/api/totp/setup/complete", json={"stepup_id": sid, "nonce": NONCE}).status_code == 410

    s1, s2, s3 = ("%d-%d" % s for s in svapp.make_random_shares(4242, 2, 3))
    _url, sid = svapp_start_rotation(exposed, s1, s2, s3)
    google.next_sub = "g-attacker"
    cb = client.get(f"/api/recovery/callback?state={urllib.parse.quote(sid)}&code=ok")
    assert "stepup_error=GOOGLE_ACCOUNT_MISMATCH" in cb.headers["Location"]
    assert state(fake_db, "shares", "totp_secrets", "vault_accounts") == before
    assert len(google.drives["g-attacker"]) == 1                     # no new share was written


def svapp_start_rotation(v, s1, s2, s3):
    with svapp.app.test_request_context():
        return svapp.start_stepup(NAME, "rotate", NONCE, {
            "k_old": v["golden_key"], "k_new": "4242", "s1": s1, "s2": s2,
            "ls": svapp.encrypt_share(s3, ATTACKER_PW)})


def test_recovery_is_refused_like_an_unknown_user(client, google, fake_db, exposed):
    google.put_file("g-attacker", NAME, exposed["share1"])
    before = state(fake_db, "shares", "totp_secrets", "vault_accounts")
    rid, cb = start_recovery(client, google, NAME, "g-attacker")
    _rid, unknown = start_recovery(client, google, "nobody99", "g-attacker")
    assert cb.headers["Location"] == unknown.headers["Location"]
    assert "recovery_error=SHARE1_NOT_FOUND" in cb.headers["Location"]
    r = client.post("/api/recovery/complete", json={"recovery_id": rid, "nonce": NONCE, "new_password": ATTACKER_PW,
                                                    "totp_code": current_code(LEAKED_TOTP)})
    assert r.status_code == 410
    assert state(fake_db, "shares", "totp_secrets", "vault_accounts") == before


def test_old_pending_and_recovery_rows_cannot_be_finished(client, google, fake_db, exposed):
    google.next_sub = "g-attacker"
    before = state(fake_db, "shares", "totp_secrets", "vault_accounts")
    for completed in (True, False):
        fake_db.rows("pending_registrations", reg_id="old-reg")[0]["completed"] = completed
        cb = client.get("/api/google/callback?state=old-reg&code=ok")
        assert "error=REGISTRATION_ALREADY_USED" in cb.headers["Location"]
        assert client.post("/api/register/result", json={"reg_id": "old-reg", "nonce": NONCE}).status_code == 404
    for oauth_done in (True, False):
        fake_db.rows("recovery_sessions", recovery_id="old-rec")[0]["oauth_done"] = oauth_done
        cb = client.get("/api/recovery/callback?state=old-rec&code=ok")
        assert "recovery_error=" in cb.headers["Location"]
        r = client.post("/api/recovery/complete", json={
            "recovery_id": "old-rec", "nonce": NONCE, "new_password": ATTACKER_PW,
            "totp_code": current_code(LEAKED_TOTP)})
        assert r.status_code == 404
    assert state(fake_db, "shares", "totp_secrets", "vault_accounts") == before


def test_a_legacy_name_cannot_be_registered_over(client, fake_db, exposed):
    r = client.post("/api/register/init", json={"username": NAME, "password": ATTACKER_PW, "nonce": NONCE})
    assert r.status_code == 409


def test_a_leaked_authenticator_secret_never_counts(client, fake_db, v, clock):
    """Even on a vault that is otherwise current: a row without `confirmed` is a legacy secret."""
    seed_vault(fake_db, v, NAME)
    fake_db.table("totp_secrets").insert({"username": NAME, "secret": LEAKED_TOTP}).execute()
    assert unlock(client, NAME, v["password"], v["local_share"], LEAKED_TOTP).status_code == 401
    r = client.post("/api/unlock/verify-share", json={"username": NAME, "password": v["password"],
                                                     "local_share": v["local_share"]})
    assert r.get_json()["totp_enrolled"] is False


# ============================================================ the legacy rows are deleted
def test_deleted_vault_cannot_be_opened_or_recovered(client, google, fake_db, v, clock):
    leaked_rows(fake_db, v)
    delete_vault(fake_db)
    google.put_file("g-old-owner", NAME, v["share1"])
    assert unlock(client, NAME, ATTACKER_PW, forged_file(v), LEAKED_TOTP).status_code == 401
    _rid, cb = start_recovery(client, google, NAME, "g-old-owner")
    assert "recovery_error=SHARE1_NOT_FOUND" in cb.headers["Location"]
    for url in ("/api/google/callback?state=old-reg&code=ok", "/api/recovery/callback?state=old-rec&code=ok"):
        assert "NOT_FOUND" in client.get(url).headers["Location"]
    assert client.post("/api/register/result", json={"reg_id": "old-reg", "nonce": NONCE}).status_code == 404
    assert not any(r.get("username") == NAME for t in ("shares", "totp_secrets", "vault_accounts")
                   for r in fake_db.tables.get(t, []))


def test_reused_name_gets_independent_keys_and_old_shares_stay_dead(client, google, fake_db, v, clock):
    leaked_rows(fake_db, v)
    delete_vault(fake_db)
    _r, _cb, res = register(client, google, username=NAME, password="new owner pw 1", sub="g-new-owner")
    local, tok = res.get_json()["local_share"], res.get_json()["vault_token"]
    assert client.post("/api/add_password", json={"service_name": "mail", "password_to_save": "fresh"},  # pragma: allowlist secret
                       headers=bearer(tok)).status_code == 200
    share2 = fake_db.rows("shares", username=NAME)[0]["share_data"]
    new_key = svapp.recover_secret([svapp.parse_share(share2),
                                    svapp.parse_share(svapp.decrypt_local_share(local, "new owner pw 1"))])
    acct = fake_db.rows("vault_accounts", username=NAME)[0]
    assert new_key != int(v["golden_key"]) and share2 != v["share2"]
    assert acct["key_check"] == svapp.key_check_value(new_key) != svapp.key_check_value(int(v["golden_key"]))
    assert acct["google_sub"] == "g-new-owner"
    secret, _ = enroll_totp(client, google, NAME, "new owner pw 1", local, sub="g-new-owner")
    assert secret != LEAKED_TOTP
    clock.advance(30)

    # old or forged share files: not with the leaked code, and not even with the owner's real code
    for pw, file in ((v["password"], v["local_share"]), (ATTACKER_PW, forged_file(v))):
        assert unlock(client, NAME, pw, file, LEAKED_TOTP).status_code == 401
        r = unlock(client, NAME, pw, file, secret)
        assert r.status_code == 409 and "vault_token" not in r.get_json()
        clock.advance(30)
    # a token that carries the old key
    old = svapp.seal_token("vault", 600, u=NAME, k=v["golden_key"], e=acct["session_epoch"])
    assert client.post("/api/get_passwords", json={}, headers=bearer(old)).status_code == 401
    # the old share1 in the old Drive: wrong Google account
    google.put_file("g-old-owner", NAME, v["share1"])
    _rid, cb = start_recovery(client, google, NAME, "g-old-owner")
    assert "recovery_error=GOOGLE_ACCOUNT_MISMATCH" in cb.headers["Location"]
    # the old share1 next to the new one in the RIGHT Drive, and newer: skipped, not used
    google.put_file("g-new-owner", NAME, v["share1"], mtime=9e12)
    rid, _cb = start_recovery(client, google, NAME, "g-new-owner")
    clock.advance(30)
    rec = client.post("/api/recovery/complete", json={"recovery_id": rid, "nonce": NONCE, "new_password": "after pw 1",
                                                      "totp_code": current_code(secret)})
    assert rec.status_code == 200
    got = client.post("/api/get_passwords", json={}, headers=bearer(rec.get_json()["vault_token"]))
    assert [p["password"] for p in got.get_json()["passwords"]] == ["fresh"]


def test_two_registrations_of_one_name_share_nothing(client, google, fake_db, clock):
    seen = []
    for i in range(2):
        _r, _cb, res = register(client, google, username=NAME, password="same password", sub="g-owner")
        seen.append((fake_db.rows("shares", username=NAME)[0]["share_data"],
                     fake_db.rows("vault_accounts", username=NAME)[0]["key_check"],
                     svapp.decrypt_local_share(res.get_json()["local_share"], "same password"),
                     res.get_json()["vault_token"]))
        if i == 0:
            delete_vault(fake_db)
    assert all(a != b for a, b in zip(*seen))
    # a still-valid token of the deleted vault does not open its namesake (same epoch: 0)
    assert client.post("/api/get_passwords", json={}, headers=bearer(seen[0][3])).status_code == 401
    assert client.post("/api/get_passwords", json={}, headers=bearer(seen[1][3])).status_code == 200


@pytest.mark.parametrize("recreate", [False, True], ids=["vault-gone", "name-taken-by-someone-else"])
def test_flows_started_before_the_deletion_cannot_finish_after_it(client, google, fake_db, v, clock, recreate):
    seed_vault(fake_db, v, NAME, totp_secret=LEAKED_TOTP)
    google.put_file("g-owner", NAME, v["share1"])
    rid, cb = start_recovery(client, google, NAME, "g-owner")
    assert "recovery_totp=1" in cb.headers["Location"]
    fake_db.tables["totp_secrets"] = []
    tok = client.post("/api/unlock/verify-share", json={"username": NAME, "password": v["password"],
                                                       "local_share": v["local_share"]}).get_json()["session_token"]
    sid, cb = stepup(client, google, "/api/totp/setup", {"session_token": tok}, "g-owner")
    assert "stepup=totp" in cb.headers["Location"]
    for t in ("shares", "totp_secrets", "vault_accounts"):           # sessions deliberately left behind
        fake_db.tables[t] = []
    if recreate:
        register(client, google, username=NAME, password="someone else 1", sub="g-someone-else")  # pragma: allowlist secret
    before = state(fake_db, "shares", "totp_secrets", "vault_accounts")
    r = client.post("/api/totp/setup/complete", json={"stepup_id": sid, "nonce": NONCE})
    assert r.status_code == 404 and "secret" not in r.get_json()
    r = client.post("/api/recovery/complete", json={"recovery_id": rid, "nonce": NONCE, "new_password": ATTACKER_PW,
                                                    "totp_code": current_code(LEAKED_TOTP)})
    assert r.status_code == 404 and "new_local_share" not in r.get_json()
    assert state(fake_db, "shares", "totp_secrets", "vault_accounts") == before
