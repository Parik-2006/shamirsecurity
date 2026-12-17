#!/usr/bin/env python
"""Affected-user audit for legacy golden-key storage (S2) and broken recovery (S3/S4).

DEFAULT MODE IS READ-ONLY. It prints ONLY usernames and a status — never keys,
shares or vault contents.

    python backend/scripts/audit_legacy_keys.py                 # dry run (read-only)
    python backend/scripts/audit_legacy_keys.py --json          # machine-readable

Write modes exist for the APPROVED cleanup plan and refuse to run unless
SV_AUDIT_APPROVED=<today's date YYYY-MM-DD> is set in the environment:

    --backfill-key-check   store vault_accounts.key_check for users whose stored
                           golden key decrypts every entry of a non-empty vault
    --repair-rotated       for users broken by the old recovery (share2 rotated,
                           Drive share1 not), rewrite share2 back onto the ORIGINAL
                           polynomial so Drive share1 + share2 and the user's original
                           local_share.enc all reconstruct the original golden key again.

A stored golden key is only acted on when it is PROVEN: it decrypts every entry and no
verifier (vault_accounts.key_check) contradicts it. The legacy table was world-writable and
keeps the OLD key after an owner rotates theirs, so an unproven key is reported, never used.

Statuses
    OK                  pending row's share1 + current share2 == stored golden key
    ROTATED_REPAIRABLE  share2 mismatch, and the stored key is proven: repair is safe
    RE_REGISTERED       several pending rows; one matches (older vault data may
                        have been deleted by the old destructive registration — S3)
    KEY_ROTATED         the vault's verifier belongs to another key (the owner already
                        rotated): nothing to repair
    KEY_MISMATCH        the stored key does not decrypt every entry: review by hand
    EMPTY_MISMATCH      share2 mismatch in a vault without entries: nothing proves the
                        stored key, review by hand
    NO_PENDING          vault exists but no legacy registration row (cannot verify)
    UNRECOVERABLE       mismatch and no usable stored material
    NO_SHARE2           registration row without a current share2
Each status is additionally tagged with whether stored vault entries decrypt
under the stored golden key (entries=<n> ok=<n>).
"""
import argparse
import datetime
import json
import os
import sys
import time
from collections import defaultdict

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from cryptography.fernet import Fernet  # noqa: E402

import app as svapp  # noqa: E402


def _all(table, columns):
    out, start, page = [], 0, 1000
    while True:
        res = svapp.db().table(table).select(columns).range(start, start + page - 1).execute()
        out.extend(res.data or [])
        if not res.data or len(res.data) < page:
            return out
        start += page


def _parse(s, x=None):
    try:
        return svapp.parse_share(s, expected_x=x)
    except Exception:
        return None


def _candidate(row, s2, tokens, verifier):
    """What one legacy registration row can prove about the vault, or None if unusable."""
    try:
        k = int(row["golden_key"])
        f = Fernet(svapp.golden_int_to_fernet(k))
    except Exception:
        return None
    ok = 0
    for token in tokens:
        try:
            f.decrypt(token.encode())
            ok += 1
        except Exception:
            pass
    s1 = _parse(row.get("share1", ""), 1)
    return {"k": k, "s1": s1, "ok": ok,
            "line": bool(s1) and svapp.recover_secret([s1, s2]) == k,
            "verified": verifier is None or verifier == svapp.key_check_value(k)}


def audit():
    shares = _all("shares", "username, share_data, encrypted_password")
    pending = _all("pending_registrations", "username, share1, golden_key, created_at")
    verifier = {a["username"]: a["key_check"] for a in _all("vault_accounts", "username, key_check")
                if a.get("key_check")}

    share2 = {}
    entries = defaultdict(list)
    for r in shares:
        if r.get("share_data"):
            share2[r["username"]] = r["share_data"]
        if r.get("encrypted_password"):
            entries[r["username"]].append(r["encrypted_password"])

    by_user = defaultdict(list)
    for p in pending:
        if (p.get("golden_key") or "").strip():
            by_user[p["username"]].append(p)

    report = {}
    for user in sorted(set(share2) | set(by_user)):
        rows = sorted(by_user.get(user, []), key=lambda r: float(r.get("created_at") or 0), reverse=True)
        s2 = _parse(share2.get(user, ""))
        if not s2:
            report[user] = {"status": "NO_SHARE2"}
            continue
        if not rows:
            report[user] = {"status": "NO_PENDING", "entries": len(entries[user])}
            continue
        # Newest row first, but a row whose key opens the vault always wins.
        found = [c for c in (_candidate(r, s2, entries[user], verifier.get(user)) for r in rows) if c]
        if not found:
            report[user] = {"status": "UNRECOVERABLE", "entries": len(entries[user])}
            continue
        best = max(found, key=lambda c: (c["verified"], c["ok"], c["line"]))   # ties: newest
        proven = bool(entries[user]) and best["ok"] == len(entries[user]) and best["verified"]
        if not best["verified"]:
            status = "KEY_ROTATED"
        elif entries[user] and not proven:
            status = "KEY_MISMATCH"
        elif best["line"]:
            status = "RE_REGISTERED" if len(rows) > 1 else "OK"
        elif not best["s1"]:
            status = "UNRECOVERABLE"
        else:
            status = "ROTATED_REPAIRABLE" if proven else "EMPTY_MISMATCH"
        report[user] = {"status": status, "entries": len(entries[user]), "decrypt_ok": best["ok"],
                        "_k": best["k"], "_s1": best["s1"], "_s2": share2[user], "_proven": proven}
    return report


def _approved():
    return os.environ.get("SV_AUDIT_APPROVED") == datetime.date.today().isoformat()


def pin_key_check(username, golden_int):
    """Store the key verifier of a vault whose entries this key opens. It does not bind a Google
    account, so the application still refuses the vault (app.get_active_account)."""
    db, kc, now = svapp.db(), svapp.key_check_value(golden_int), time.time()
    acct = svapp.get_account(username)
    if acct is None:
        db.table("vault_accounts").insert({"username": username, "key_check": kc, "created_at": now,
                                           "updated_at": now}).execute()
    elif not acct.get("key_check"):
        db.table("vault_accounts").update({"key_check": kc, "updated_at": now}).eq("username", username).execute()


def backfill_key_check(report):
    n = 0
    for user, r in report.items():
        if r["status"] in ("OK", "RE_REGISTERED", "ROTATED_REPAIRABLE") and r["_proven"]:
            pin_key_check(user, r["_k"])
            n += 1
    return n


def repair_rotated(report):
    n = 0
    for user, r in report.items():
        if r["status"] != "ROTATED_REPAIRABLE" or not r["_proven"]:
            continue
        # Original polynomial: f(0) = golden key, f(1) = original share1.
        x2, y2 = svapp.share_at([(0, r["_k"]), r["_s1"]], 2)
        # Compare-and-swap: if share2 changed since the audit (a rotation), write nothing.
        res = (svapp.db().table("shares").update({"share_data": f"{x2}-{y2}"})
               .eq("username", user).eq("share_data", r["_s2"]).execute())
        n += len(res.data or [])
    return n


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--backfill-key-check", action="store_true")
    ap.add_argument("--repair-rotated", action="store_true")
    a = ap.parse_args(argv)

    report = audit()
    public = {u: {k: v for k, v in r.items() if not k.startswith("_")} for u, r in report.items()}
    if a.json:
        print(json.dumps(public, indent=2, sort_keys=True))
    else:
        for u, r in public.items():
            extra = " ".join(f"{k}={v}" for k, v in r.items() if k != "status")
            print(f"{r['status']:<20} {u} {extra}")
        counts = defaultdict(int)
        for r in public.values():
            counts[r["status"]] += 1
        print("summary:", dict(counts))

    if a.backfill_key_check or a.repair_rotated:
        if not _approved():
            print("REFUSED: write mode requires SV_AUDIT_APPROVED=<today YYYY-MM-DD>", file=sys.stderr)
            return 2
        if a.repair_rotated:
            print("repaired:", repair_rotated(report))
            report = audit()
        if a.backfill_key_check:
            print("key_check backfilled:", backfill_key_check(report))
    return 0


if __name__ == "__main__":
    sys.exit(main())
