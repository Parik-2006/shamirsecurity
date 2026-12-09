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
    before = json.dumps(db.tables, sort_keys=True, default=str)
    db.calls.clear()
    assert audit.main(["--json"]) == 0
    out = capsys.readouterr().out
    assert json.dumps(db.tables, sort_keys=True, default=str) == before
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
    svapp.ensure_account("u_ok")
    assert db.rows("vault_accounts", username="u_ok")[0].get("key_check") is None
    import datetime as _dt
    monkeypatch.setenv("SV_AUDIT_APPROVED", _dt.date.today().isoformat())
    assert audit.main(["--backfill-key-check"]) == 0
    rows = db.rows("vault_accounts", username="u_ok")
    assert len(rows) == 1 and rows[0]["key_check"] == svapp.key_check_value(int(legacy["vaults"][2]["golden_key"]))
