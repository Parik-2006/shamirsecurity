"""Generate compatibility fixtures with the UNMODIFIED pre-fix code (legacy `main`, 003188a).

Only pure functions are extracted (via ast) from `git show <LEGACY_COMMIT>:backend/app.py`,
so nothing with side effects (Supabase client, hardcoded key) is executed.
All values are synthetic test data. Re-run:  python backend/tests/fixtures/make_legacy_fixtures.py
"""
import ast
import json
import os
import subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
# The last pre-fix production commit. Pinned (not `main`): after the release, `main` holds the new code.
LEGACY_COMMIT = "003188ad61cd8e7e9a93ec9f7352b6d4b9040347"  # pragma: allowlist secret (git commit id)
WANTED = {"make_random_shares", "recover_secret", "_lagrange_interpolate", "_extended_gcd",
          "_divmod", "derive_key", "golden_int_to_fernet", "decrypt_local_share", "encrypt_share"}


def legacy_namespace():
    src = subprocess.check_output(["git", "show", f"{LEGACY_COMMIT}:backend/app.py"], cwd=HERE).decode()
    tree = ast.parse(src)
    keep = [n for n in tree.body
            if (isinstance(n, ast.FunctionDef) and n.name in WANTED)
            or (isinstance(n, ast.Assign) and any(getattr(t, "id", "") == "PRIME" for t in n.targets))]
    mod = ast.Module(body=keep, type_ignores=[])
    ns = {}
    exec("import os, base64, random, hashlib\n"
         "from cryptography.fernet import Fernet\n"
         "from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC\n"
         "from cryptography.hazmat.primitives import hashes\n", ns)
    exec(compile(mod, "legacy_app", "exec"), ns)
    assert WANTED <= set(ns), WANTED - set(ns)
    return ns


def main():
    L = legacy_namespace()
    from cryptography.fernet import Fernet
    import random
    rng = random.Random(1234)
    vaults = []
    for i in range(5):
        k = rng.randint(1, L["PRIME"] - 1)
        shares = L["make_random_shares"](k, 2, 3)
        s1, s2, s3 = [f"{x}-{y}" for x, y in shares]
        pw = f"legacy-test-password-{i}"
        f = Fernet(L["golden_int_to_fernet"](k))
        vaults.append({
            "golden_key": str(k), "share1": s1, "share2": s2, "share3": s3, "password": pw,
            "local_share": L["encrypt_share"](s3, pw),
            "entries": [{"service_name": f"svc{j}", "service_username": f"user{j}",
                         "plain": f"secret-{i}-{j}",
                         "encrypted_password": f.encrypt(f"secret-{i}-{j}".encode()).decode()}
                        for j in range(i % 3)],   # includes empty vaults
        })

    # A legacy file whose random salt contains b"::" (S11): the old parser cannot open it.
    real_urandom = os.urandom
    os.urandom = lambda n: b"ab::cdefghijklmn"[:n] if n == 16 else real_urandom(n)
    try:
        colon_pkg = L["encrypt_share"](vaults[0]["share3"], vaults[0]["password"])
    finally:
        os.urandom = real_urandom
    try:
        L["decrypt_local_share"](colon_pkg, vaults[0]["password"])
        legacy_opens_colon = True
    except Exception:
        legacy_opens_colon = False

    out = {"generated_from": "git show 003188a:backend/app.py (legacy main)", "vaults": vaults,
           "colon_salt_local_share": colon_pkg, "legacy_parser_opens_colon_salt": legacy_opens_colon}
    with open(os.path.join(HERE, "legacy_fixtures.json"), "w") as fh:
        json.dump(out, fh, indent=1)
    print("written; legacy parser opens colon-salt file:", legacy_opens_colon)


if __name__ == "__main__":
    main()
