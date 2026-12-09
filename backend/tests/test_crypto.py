"""Cryptographic compatibility: the new code must read everything the old code wrote."""
import base64
import random

import pytest
from cryptography.fernet import Fernet, InvalidToken

import app as svapp
from fixtures.make_legacy_fixtures import legacy_namespace


@pytest.fixture(scope="module")
def L():
    return legacy_namespace()


def test_shamir_identical_to_legacy_implementation(L):
    rng = random.Random(7)
    for _ in range(200):
        k = rng.randint(1, svapp.PRIME - 1)
        shares = svapp.make_random_shares(k, 2, 3)
        for pair in ([0, 1], [0, 2], [1, 2]):
            sel = [shares[i] for i in pair]
            assert svapp.recover_secret(sel) == k
            assert L["recover_secret"](sel) == svapp.recover_secret(sel)


def test_legacy_fixture_vaults_reconstruct_from_every_pair(legacy):
    for v in legacy["vaults"]:
        s1, s2, s3 = (svapp.parse_share(v[f"share{i}"]) for i in (1, 2, 3))
        k = int(v["golden_key"])
        assert svapp.recover_secret([s1, s2]) == k
        assert svapp.recover_secret([s2, s3]) == k
        assert svapp.recover_secret([s1, s3]) == k


def test_share3_rederived_from_share1_and_share2_equals_original(legacy):
    for v in legacy["vaults"]:
        s1, s2 = svapp.parse_share(v["share1"]), svapp.parse_share(v["share2"])
        x, y = svapp.share_at([s1, s2], 3)
        assert f"{x}-{y}" == v["share3"]


def test_share_at_random_property():
    rng = random.Random(11)
    for _ in range(200):
        k = rng.randint(1, svapp.PRIME - 1)
        s1, s2, s3 = svapp.make_random_shares(k, 2, 3)
        assert svapp.share_at([s1, s2], 3) == s3
        assert svapp.share_at([s2, s3], 1) == s1
        assert svapp.share_at([s1, s3], 0) == (0, k)


def test_legacy_local_share_files_decrypt_with_new_code(legacy):
    for v in legacy["vaults"]:
        assert svapp.decrypt_local_share(v["local_share"], v["password"]) == v["share3"]


def test_legacy_local_share_wrong_password_rejected(legacy):
    v = legacy["vaults"][0]
    with pytest.raises(InvalidToken):
        svapp.decrypt_local_share(v["local_share"], "wrong-password")


def test_S11_legacy_file_with_colon_in_salt_now_opens(legacy):
    assert legacy["legacy_parser_opens_colon_salt"] is False      # the bug existed
    v = legacy["vaults"][0]
    assert svapp.decrypt_local_share(legacy["colon_salt_local_share"], v["password"]) == v["share3"]


def test_legacy_vault_entries_decrypt_with_new_key_derivation(legacy):
    for v in legacy["vaults"]:
        f = Fernet(svapp.golden_int_to_fernet(int(v["golden_key"])))
        for e in v["entries"]:
            assert f.decrypt(e["encrypted_password"].encode()).decode() == e["plain"]


def test_S15_new_files_use_v2_format_with_stronger_kdf(L):
    pkg = svapp.encrypt_share("3-12345", "pw-123456")
    raw = base64.b64decode(pkg)
    assert raw.startswith(svapp.LOCAL_SHARE_V2_MAGIC)
    assert svapp.decrypt_local_share(pkg, "pw-123456") == "3-12345"
    assert svapp.PBKDF2_V2_ITERATIONS >= 600_000
    # The legacy KDF parameters are untouched, so v1 files keep working.
    assert svapp.PBKDF2_LEGACY_ITERATIONS == 100_000
    salt = b"0123456789abcdef"
    assert svapp.derive_key("pw", salt) == L["derive_key"]("pw", salt)


def test_v1_file_whose_salt_starts_with_v2_magic_still_opens(L, monkeypatch):
    import os
    real = os.urandom
    monkeypatch.setattr(os, "urandom", lambda n: b"SV2" + b"x" * 13 if n == 16 else real(n))
    pkg = L["encrypt_share"]("3-999", "pw-abcdefg")
    monkeypatch.setattr(os, "urandom", real)
    assert svapp.decrypt_local_share(pkg, "pw-abcdefg") == "3-999"


def test_malformed_local_share_rejected():
    for bad in ["", "not base64!!", base64.b64encode(b"short").decode()]:
        with pytest.raises(InvalidToken):
            svapp.decrypt_local_share(bad, "pw")


def test_parse_share_validation():
    assert svapp.parse_share("3-42", expected_x=3) == (3, 42)
    for bad in ["", "3", "a-b", "3-42-1", "0-5", f"1-{svapp.PRIME}", "3-" + "9" * 80]:
        with pytest.raises(ValueError):
            svapp.parse_share(bad)
    with pytest.raises(ValueError):
        svapp.parse_share("2-42", expected_x=3)


def test_key_check_is_deterministic_and_not_the_key():
    k = 123456789
    kc = svapp.key_check_value(k)
    assert kc == svapp.key_check_value(k) != svapp.key_check_value(k + 1)
    assert str(k) not in kc and svapp.golden_int_to_fernet(k).decode() not in kc
