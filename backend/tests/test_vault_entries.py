"""Vault entry update / delete: authorization scope, share2 safety, rotation races."""
import app as svapp
from conftest import NONCE, register, seed_vault, unlock
from test_phase3_controls import PW, bearer, qs, registered_with_totp, rotate


def entries(client, tok):
    r = client.post("/api/get_passwords", json={}, headers=bearer(tok))
    assert r.status_code == 200, r.get_json()
    return r.get_json()["passwords"]


def add(client, tok, name, pw, user="u"):
    r = client.post("/api/add_password", json={"service_name": name, "service_username": user,
                                               "password_to_save": pw}, headers=bearer(tok))
    assert r.status_code == 200, r.get_json()


def share2_row(fake_db, username):
    return [r for r in fake_db.rows("shares", username=username) if r.get("share_data")][0]


def test_add_view_update_delete_roundtrip(client, google, fake_db):
    _r, _cb, res = register(client, google)
    tok = res.get_json()["vault_token"]
    add(client, tok, "mail", "pw-1"); add(client, tok, "bank", "pw-2")
    got = entries(client, tok)
    assert [(e["service"], e["password"]) for e in got] == [("mail", "pw-1"), ("bank", "pw-2")]
    mail = got[0]["id"]

    u = client.post("/api/update_password", json={"id": mail, "service_name": "mail2", "service_username": "me",
                                                  "password_to_save": "pw-NEW"}, headers=bearer(tok))
    assert u.status_code == 200, u.get_json()
    d = client.post("/api/delete_password", json={"id": got[1]["id"]}, headers=bearer(tok))
    assert d.status_code == 200
    assert [(e["service"], e["username"], e["password"]) for e in entries(client, tok)] == [("mail2", "me", "pw-NEW")]
    row = [r for r in fake_db.rows("shares", username="alice01") if r.get("id") == mail][0]
    assert "pw-NEW" not in row["encrypted_password"]                     # stored encrypted
    assert share2_row(fake_db, "alice01")["share_data"]                  # share2 untouched


def test_cannot_touch_another_users_entry_or_any_share2_row(client, google, fake_db):
    _r, _cb, a = register(client, google, "alice01", sub="g-alice")
    _r, _cb, b = register(client, google, "bobby01", sub="g-bob")
    ta, tb = a.get_json()["vault_token"], b.get_json()["vault_token"]
    add(client, ta, "alice-mail", "secret-a")
    victim = entries(client, ta)[0]["id"]
    s2_alice, s2_bob = share2_row(fake_db, "alice01"), share2_row(fake_db, "bobby01")
    before = [dict(r) for r in fake_db.tables["shares"]]

    for eid in (victim, s2_alice["id"], s2_bob["id"]):                   # Bob attacks Alice / any share2
        assert client.post("/api/delete_password", json={"id": eid}, headers=bearer(tb)).status_code == 404
        assert client.post("/api/update_password", json={"id": eid, "service_name": "x", "password_to_save": "y"},
                           headers=bearer(tb)).status_code == 404
    for eid in (s2_alice["id"],):                                        # even the owner cannot hit share2
        assert client.post("/api/delete_password", json={"id": eid}, headers=bearer(ta)).status_code == 404
    assert fake_db.tables["shares"] == before
    assert [e["password"] for e in entries(client, ta)] == ["secret-a"]


def test_input_validation_and_no_auth(client, google):
    _r, _cb, res = register(client, google)
    tok = res.get_json()["vault_token"]
    for bad in ("1", 1.5, True, -3, 0, None, 2**63):
        assert client.post("/api/delete_password", json={"id": bad}, headers=bearer(tok)).status_code == 400
    assert client.post("/api/update_password", json={"id": 1, "service_name": "", "password_to_save": "p"},
                       headers=bearer(tok)).status_code == 400
    assert client.post("/api/delete_password", json={"id": 1}).status_code == 401
    assert client.post("/api/delete_password", json={"id": 1},
                       headers=bearer("forged.token")).status_code == 401


def test_revoked_session_cannot_update_or_delete(client, google):
    _r, _cb, res = register(client, google)
    tok = res.get_json()["vault_token"]
    add(client, tok, "mail", "pw-1")
    eid = entries(client, tok)[0]["id"]
    assert client.post("/api/session/revoke-all", json={}, headers=bearer(tok)).status_code == 200
    assert client.post("/api/delete_password", json={"id": eid}, headers=bearer(tok)).status_code == 401
    assert client.post("/api/update_password", json={"id": eid, "service_name": "m", "password_to_save": "x"},
                       headers=bearer(tok)).status_code == 401


def test_update_never_writes_old_key_ciphertext_after_rotation(client, google, fake_db, clock, monkeypatch):
    """Stale read (pre-rotation) + write after rotation -> compare-and-swap refuses; entry stays readable."""
    _local, secret, tok = registered_with_totp(client, google, clock, entries=[("mail", "pw-1")])
    eid = entries(client, tok)[0]["id"]
    real_own_entry = svapp.own_entry
    state = {"n": 0}

    def own_entry_then_rotate(query, username, e):
        state["n"] += 1
        if state["n"] == 2:   # between the read and the write: someone rotates the key
            for r in fake_db.tables["shares"]:
                if r.get("id") == e:
                    r["encrypted_password"] = "gAAAA-reencrypted-under-new-key"  # pragma: allowlist secret
        return real_own_entry(query, username, e)
    monkeypatch.setattr(svapp, "own_entry", own_entry_then_rotate)
    r = client.post("/api/update_password", json={"id": eid, "service_name": "mail", "password_to_save": "pw-X"},  # pragma: allowlist secret
                    headers=bearer(tok))
    assert r.status_code == 409 and r.get_json()["code"] == "ENTRY_CHANGED"
    assert [x for x in fake_db.tables["shares"] if x.get("id") == eid][0]["encrypted_password"] \
        == "gAAAA-reencrypted-under-new-key"


def test_rotation_then_old_token_cannot_edit_and_new_token_can(client, google, fake_db, clock):
    _local, secret, tok = registered_with_totp(client, google, clock, entries=[("mail", "pw-1"), ("bank", "pw-2")])
    ids = [e["id"] for e in entries(client, tok)]
    clock.advance(30)
    sid, _cb = rotate(client, google, tok, secret)
    new_tok = client.post("/api/rotate/result", json={"stepup_id": sid, "nonce": NONCE}).get_json()["vault_token"]
    assert client.post("/api/update_password", json={"id": ids[0], "service_name": "m", "password_to_save": "x"},
                       headers=bearer(tok)).status_code == 401
    assert client.post("/api/update_password", json={"id": ids[0], "service_name": "mail", "password_to_save": "pw-9"},
                       headers=bearer(new_tok)).status_code == 200
    assert client.post("/api/delete_password", json={"id": ids[1]}, headers=bearer(new_tok)).status_code == 200
    assert [e["password"] for e in entries(client, new_tok)] == ["pw-9"]


def test_delete_during_rotation_makes_rotation_refuse(client, google, fake_db, clock, monkeypatch):
    local, secret, tok = registered_with_totp(client, google, clock, entries=[("mail", "pw-1"), ("bank", "pw-2")])
    eid = entries(client, tok)[0]["id"]
    real_upload = google.upload

    def upload_and_delete(service, username, share1):
        real_upload(service, username, share1)
        assert client.post("/api/delete_password", json={"id": eid}, headers=bearer(tok)).status_code == 200
    monkeypatch.setattr(svapp, "drive_upload_share1", upload_and_delete)
    clock.advance(30)
    _sid, cb = rotate(client, google, tok, secret)
    assert qs(cb) == {"stepup_error": "ROTATION_CONFLICT"}
    clock.advance(30)
    r = unlock(client, "alice01", PW, local, secret)                     # old key still fully works
    assert r.status_code == 200
    assert [e["password"] for e in entries(client, r.get_json()["vault_token"])] == ["pw-2"]


def test_entries_of_a_vault_opened_with_a_v1_file_can_be_updated_and_deleted(client, fake_db, legacy, clock):
    v = legacy["vaults"][2]
    seed_vault(fake_db, v, "legacy2", totp_secret="JBSWY3DPEHPK3PXP")  # pragma: allowlist secret
    r = unlock(client, "legacy2", v["password"], v["local_share"], "JBSWY3DPEHPK3PXP")
    tok = r.get_json()["vault_token"]
    got = entries(client, tok)
    assert len(got) == len(v["entries"]) >= 2
    assert client.post("/api/update_password", json={"id": got[0]["id"], "service_name": got[0]["service"],
                                                     "password_to_save": "fresh"}, headers=bearer(tok)).status_code == 200
    assert client.post("/api/delete_password", json={"id": got[1]["id"]}, headers=bearer(tok)).status_code == 200
    after = entries(client, tok)
    assert len(after) == len(got) - 1 and "fresh" in [e["password"] for e in after]
    assert share2_row(fake_db, "legacy2")["share_data"] == v["share2"]
