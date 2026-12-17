"""The affected-user audit is read-only by default and its gated repair is correct."""
import datetime
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import audit_legacy_keys as audit  # noqa: E402

from conftest import seed_legacy_user  # noqa: E402
import app as svapp  # noqa: E402


def seed_pending(db, v, user, t=1.0):
    db.table("pending_registrations").insert({"reg_id": f"r-{user}-{t}", "username": user, "share1": v["share1"],
                                              "golden_key": v["golden_key"], "created_at": t}).execute()


@pytest.fixture
def population(fake_db, legacy):
    ok, rot, nop = legacy["vaults"][2], legacy["vaults"][1], legacy["vaults"][3]
    seed_legacy_user(fake_db, ok, "u_ok")
    seed_pending(fake_db, ok, "u_ok")
    seed_legacy_user(fake_db, rot, "u_rot")
    seed_pending(fake_db, rot, "u_rot")
    rotated = svapp.make_random_shares(int(rot["golden_key"]), 2, 3)[1]
    fake_db.rows("shares", username="u_rot")[0]["share_data"] = f"{rotated[0]}-{rotated[1]}"
    seed_legacy_user(fake_db, nop, "u_nopending")
    return fake_db, legacy


def test_dry_run_is_read_only_and_prints_no_secrets(population, capsys):
    db, legacy = population
    stored = lambda: json.dumps({t: r for t, r in db.tables.items() if r}, sort_keys=True, default=str)  # noqa: E731
    before = stored()
    db.calls.clear()
    assert audit.main(["--json"]) == 0
    out = capsys.readouterr().out
    assert stored() == before
    assert not any(op != "select" for _t, op in db.calls)
    report = json.loads(out)
    assert report["u_ok"]["status"] == "OK"
    assert report["u_rot"]["status"] == "ROTATED_REPAIRABLE"
    assert report["u_nopending"]["status"] == "NO_PENDING"
    for v in legacy["vaults"]:
        for secret in (v["golden_key"], v["share1"], v["share2"].split("-")[1]):
            assert secret not in out


def test_write_modes_refuse_without_dated_approval(population, monkeypatch):
    db, _ = population
    monkeypatch.delenv("SV_AUDIT_APPROVED", raising=False)
    assert audit.main(["--repair-rotated"]) == 2
    assert not any(op == "update" for _t, op in db.calls)


def test_repair_restores_original_polynomial(population, monkeypatch):
    db, legacy = population
    rot = legacy["vaults"][1]
    monkeypatch.setenv("SV_AUDIT_APPROVED", datetime.date.today().isoformat())
    assert audit.main(["--repair-rotated", "--backfill-key-check"]) == 0
    s2 = db.rows("shares", username="u_rot")[0]["share_data"]
    assert s2 == rot["share2"]                    # original share2 restored exactly
    assert db.rows("vault_accounts", username="u_rot")[0]["key_check"] == svapp.key_check_value(int(rot["golden_key"]))


def test_backfill_updates_row_created_by_session_tracking(population, monkeypatch):
    """Legacy users get a vault_accounts row (key_check NULL) on their first unlock;
    the audit backfill must fill it in, not fail on a duplicate insert."""
    db, legacy = population
    db.table("vault_accounts").insert({"username": "u_ok", "session_epoch": 0}).execute()
    assert db.rows("vault_accounts", username="u_ok")[0].get("key_check") is None
    import datetime as _dt
    monkeypatch.setenv("SV_AUDIT_APPROVED", _dt.date.today().isoformat())
    assert audit.main(["--backfill-key-check"]) == 0
    rows = db.rows("vault_accounts", username="u_ok")
    assert len(rows) == 1 and rows[0]["key_check"] == svapp.key_check_value(int(legacy["vaults"][2]["golden_key"]))


def _approve(monkeypatch):
    monkeypatch.setenv("SV_AUDIT_APPROVED", datetime.date.today().isoformat())


def _share2(db, user):
    return [r for r in db.rows("shares", username=user) if r.get("share_data")][0]["share_data"]


def test_repair_never_touches_a_vault_whose_owner_rotated_the_key(fake_db, legacy, monkeypatch):
    """After 'Rotate vault key' the legacy pending row holds the OLD key. Repairing share2 onto
    it would lock the owner out, so such a vault must be reported and left alone."""
    old, new = legacy["vaults"][1], legacy["vaults"][2]
    seed_legacy_user(fake_db, new, "u_new")                       # entries + share2 of the NEW key
    seed_pending(fake_db, old, "u_new")                           # legacy row of the OLD key
    audit.pin_key_check("u_new", int(new["golden_key"]))
    before = json.dumps(fake_db.tables, sort_keys=True, default=str)
    assert audit.audit()["u_new"]["status"] == "KEY_ROTATED"
    _approve(monkeypatch)
    assert audit.main(["--repair-rotated", "--backfill-key-check"]) == 0
    assert json.dumps(fake_db.tables, sort_keys=True, default=str) == before


def test_repair_needs_a_key_that_decrypts_every_entry(fake_db, legacy, monkeypatch):
    """No verifier yet and a stored key that opens nothing (the table was once world-writable)."""
    real, other = legacy["vaults"][2], legacy["vaults"][1]
    seed_legacy_user(fake_db, real, "u_forged")
    seed_pending(fake_db, other, "u_forged")
    assert audit.audit()["u_forged"]["status"] == "KEY_MISMATCH"
    _approve(monkeypatch)
    assert audit.main(["--repair-rotated", "--backfill-key-check"]) == 0
    assert _share2(fake_db, "u_forged") == real["share2"]
    assert not fake_db.rows("vault_accounts", username="u_forged")


def test_an_older_row_that_opens_the_vault_beats_a_newer_one_that_does_not(fake_db, legacy, monkeypatch):
    real, other = legacy["vaults"][2], legacy["vaults"][1]
    seed_legacy_user(fake_db, real, "u_two")
    seed_pending(fake_db, real, "u_two", t=1.0)
    seed_pending(fake_db, other, "u_two", t=2.0)
    assert audit.audit()["u_two"]["status"] == "RE_REGISTERED"
    _approve(monkeypatch)
    assert audit.main(["--repair-rotated", "--backfill-key-check"]) == 0
    assert _share2(fake_db, "u_two") == real["share2"]
    assert fake_db.rows("vault_accounts", username="u_two")[0]["key_check"] == svapp.key_check_value(int(real["golden_key"]))


def test_an_empty_vault_is_never_repaired_or_pinned(fake_db, legacy, monkeypatch):
    """Nothing proves the stored key, and 003 does not need a verifier for a vault without entries."""
    v, other = legacy["vaults"][2], legacy["vaults"][1]
    seed_legacy_user(fake_db, v, "u_empty", with_entries=False)
    seed_pending(fake_db, v, "u_empty")
    seed_legacy_user(fake_db, v, "u_empty_rot", with_entries=False)
    seed_pending(fake_db, other, "u_empty_rot")
    report = audit.audit()
    assert report["u_empty"]["status"] == "OK"
    assert report["u_empty_rot"]["status"] == "EMPTY_MISMATCH"
    _approve(monkeypatch)
    assert audit.main(["--repair-rotated", "--backfill-key-check"]) == 0
    assert _share2(fake_db, "u_empty_rot") == v["share2"]
    assert not fake_db.tables.get("vault_accounts")
