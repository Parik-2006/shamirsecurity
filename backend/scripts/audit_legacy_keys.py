#!/usr/bin/env python
"""Affected-user audit for legacy golden-key storage (S2) and broken recovery (S3/S4).

DEFAULT MODE IS READ-ONLY. It prints ONLY usernames and a status — never keys,
shares or vault contents.

    python backend/scripts/audit_legacy_keys.py                 # dry run (read-only)
    python backend/scripts/audit_legacy_keys.py --json          # machine-readable

Write modes exist for the APPROVED cleanup plan and refuse to run unless
SV_AUDIT_APPROVED=<today's date YYYY-MM-DD> is set in the environment:

    --backfill-key-check   store vault_accounts.key_check for users whose stored
                           golden key is confirmed (status OK / ROTATED_REPAIRABLE)
    --repair-rotated       for users broken by the old recovery (share2 rotated,
                           Drive share1 not), rewrite share2 back onto the ORIGINAL
                           polynomial so Drive share1 + share2 and the user's original
                           local_share.enc all reconstruct the original golden key again.

Statuses
    OK                  pending row's share1 + current share2 == stored golden key
    ROTATED_REPAIRABLE  mismatch, but stored golden key + original share1 allow repair
    RE_REGISTERED       several pending rows; newest matches (older vault data may
                        have been deleted by the old destructive registration — S3)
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


def audit():
    shares = _all("shares", "username, share_data, encrypted_password")
    pending = _all("pending_registrations", "username, share1, golden_key, created_at")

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
        newest = rows[0]
        s1 = _parse(newest.get("share1", ""), 1)
        try:
            k = int(newest["golden_key"])
        except Exception:
            report[user] = {"status": "UNRECOVERABLE"}
            continue
        f = Fernet(svapp.golden_int_to_fernet(k))
        ok = 0
        for token in entries[user]:
            try:
                f.decrypt(token.encode())
                ok += 1
            except Exception:
                pass
        if s1 and svapp.recover_secret([s1, s2]) == k:
            status = "RE_REGISTERED" if len(rows) > 1 else "OK"
        elif s1:
            status = "ROTATED_REPAIRABLE"
        else:
            status = "UNRECOVERABLE"
        report[user] = {"status": status, "entries": len(entries[user]), "decrypt_ok": ok,
                        "_k": k, "_s1": s1}
    return report


def _approved():
    return os.environ.get("SV_AUDIT_APPROVED") == datetime.date.today().isoformat()


def backfill_key_check(report):
    n = 0
    for user, r in report.items():
        if r["status"] in ("OK", "RE_REGISTERED", "ROTATED_REPAIRABLE") and r.get("decrypt_ok", 0) == r.get("entries", 0):
            svapp.pin_key_check(user, r["_k"])
            n += 1
    return n


def repair_rotated(report):
    n = 0
    for user, r in report.items():
        if r["status"] != "ROTATED_REPAIRABLE":
            continue
        # Original polynomial: f(0) = golden key, f(1) = original share1.
        x2, y2 = svapp.share_at([(0, r["_k"]), r["_s1"]], 2)
        (svapp.db().table("shares").update({"share_data": f"{x2}-{y2}"})
         .eq("username", user).not_.is_("share_data", "null").execute())
        n += 1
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
