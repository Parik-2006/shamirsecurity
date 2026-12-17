"""Isolated test harness: in-memory Supabase + fake Google OAuth/Drive.

No network, no real credentials, no production data. Every key below is a dummy.
"""
import base64
import copy
import json
import os
import sys
import time
import types
import urllib.parse

import pytest
from cryptography.fernet import Fernet

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
REPO = os.path.abspath(os.path.join(BACKEND, ".."))
sys.path.insert(0, BACKEND)

import app as svapp  # noqa: E402


def _fake_jwt(role):
    enc = lambda d: base64.urlsafe_b64encode(json.dumps(d).encode()).decode().rstrip("=")
    return f"{enc({'alg': 'HS256', 'typ': 'JWT'})}.{enc({'iss': 'supabase', 'role': role})}.dummysig"


SERVICE_KEY = _fake_jwt("service_role")
ANON_KEY = _fake_jwt("anon")
FRONTEND = "https://sv-test.example.com"

BASE_ENV = {
    "SUPABASE_URL": "https://test-project.supabase.co",
    "SUPABASE_SERVICE_ROLE_KEY": SERVICE_KEY,
    "JWT_SECRET": "t" * 48,
    "DATA_ENCRYPTION_KEY": Fernet.generate_key().decode(),
    "FRONTEND_URL": FRONTEND,
    "GOOGLE_CREDENTIALS_JSON": json.dumps({"web": {"client_id": "test-client.apps.googleusercontent.com",
                                                    "client_secret": "dummy-secret"}}),
}


# ---------------------------------------------------------------------------
# In-memory Supabase (only the PostgREST surface the app uses)
# ---------------------------------------------------------------------------
UNIQUE = {"vault_accounts": "username", "totp_secrets": "username",
          "pending_registrations": "reg_id", "recovery_sessions": "recovery_id"}


class Result:
    def __init__(self, data):
        self.data = data


class Query:
    def __init__(self, store, table):
        self.store, self.table = store, table
        self.op, self.payload, self.filters, self._neg, self._range = "select", None, [], False, None

    # operations
    def select(self, *_a, **_k):
        self.op = "select"; return self

    def insert(self, row):
        self.op, self.payload = "insert", row; return self

    def update(self, vals):
        self.op, self.payload = "update", vals; return self

    def delete(self):
        self.op = "delete"; return self

    # filters
    @property
    def not_(self):
        self._neg = True; return self

    def _add(self, pred):
        neg, self._neg = self._neg, False
        self.filters.append((lambda r: not pred(r)) if neg else pred)
        return self

    def eq(self, c, v):
        return self._add(lambda r: r.get(c) == v)

    def lt(self, c, v):
        return self._add(lambda r: r.get(c) is not None and r.get(c) < v)

    def is_(self, c, v):
        assert v == "null"
        return self._add(lambda r: r.get(c) is None)

    # No or_() on purpose: PostgREST 12 re-applies it to updated rows (see app.verify_totp).

    def order(self, *_a, **_k):
        return self

    def limit(self, *_a, **_k):
        return self

    def range(self, a, b):
        self._range = (a, b); return self

    def execute(self):
        self.store.calls.append((self.table, self.op))
        if self.store.fail_tables and self.table in self.store.fail_tables:
            raise RuntimeError("simulated database failure")
        rows = self.store.tables.setdefault(self.table, [])
        match = [r for r in rows if all(f(r) for f in self.filters)]
        if self.op == "select":
            out = copy.deepcopy(match)
            if self._range:
                out = out[self._range[0]:self._range[1] + 1]
            return Result(out)
        if self.op == "insert":
            row = copy.deepcopy(self.payload)
            key = UNIQUE.get(self.table)
            if key and any(r.get(key) == row.get(key) for r in rows):
                raise RuntimeError(f"duplicate key value violates unique constraint ({self.table}.{key})")
            row.setdefault("id", max((r.get("id") or 0 for r in rows), default=0) + 1)
            rows.append(row)
            return Result([copy.deepcopy(row)])
        if self.op == "update":
            for r in match:
                r.update(copy.deepcopy(self.payload))
            return Result(copy.deepcopy(match))
        if self.op == "delete":
            self.store.tables[self.table] = [r for r in rows if r not in match]
            return Result(copy.deepcopy(match))
        raise NotImplementedError(self.op)


class _RotateRpc:
    """Mirrors public.sv_rotate_vault (db/migrations/001_additive.sql): all-or-nothing."""
    def __init__(self, store, params):
        self.store, self.p = store, params

    def execute(self):
        st, p = self.store, self.p
        st.calls.append(("rpc", "sv_rotate_vault"))
        if st.rotate_fail:
            raise RuntimeError("simulated rotation failure")
        accts = [a for a in st.tables.get("vault_accounts", []) if a["username"] == p["p_username"]]
        if not accts or accts[0].get("key_check") != p["p_old_check"]:
            raise RuntimeError("SV_KEY_CHANGED")
        acct = accts[0]
        rows = st.tables.get("shares", [])
        entries = [r for r in rows if r["username"] == p["p_username"] and r.get("encrypted_password") is not None]
        ids = [e["id"] for e in p["p_entries"]]
        if sorted(ids) != sorted(r["id"] for r in entries) or len(set(ids)) != len(ids):
            raise RuntimeError("SV_ENTRIES_CHANGED")
        old_by_id = {e["id"]: e["old_encrypted_password"] for e in p["p_entries"]}
        if any(r["encrypted_password"] != old_by_id[r["id"]] for r in entries):
            raise RuntimeError("SV_ENTRIES_CHANGED")
        s2 = [r for r in rows if r["username"] == p["p_username"] and r.get("share_data") is not None]
        if len(s2) != 1:
            raise RuntimeError("SV_SHARE2_STATE")
        by_id = {e["id"]: e["encrypted_password"] for e in p["p_entries"]}
        for r in entries:
            r["encrypted_password"] = by_id[r["id"]]
        s2[0]["share_data"] = p["p_new_share2"]
        acct["key_check"] = p["p_new_check"]
        acct["session_epoch"] = int(acct.get("session_epoch") or 0) + 1
        return Result(acct["session_epoch"])


class FakeSupabase:
    def __init__(self):
        self.tables, self.calls, self.rl, self.fail_tables = {}, [], {}, set()
        self.rate_limit_down = False
        self.rotate_fail = False

    def table(self, name):
        return Query(self, name)

    def rpc(self, name, params):
        if name == "sv_rotate_vault":
            return _RotateRpc(self, params)
        assert name == "sv_rate_limit_hit"
        store = self

        class _R:
            def execute(self_inner):
                if store.rate_limit_down:
                    raise RuntimeError("rpc down")
                b = params["p_bucket"]
                n = store.rl.get(b, 0) + 1
                store.rl[b] = n
                return Result(n <= params["p_max"])
        return _R()

    def rows(self, table, **eq):
        return [r for r in self.tables.get(table, []) if all(r.get(k) == v for k, v in eq.items())]


# ---------------------------------------------------------------------------
# Fake Google: OAuth flow, identity and per-account Drive
# ---------------------------------------------------------------------------
class FakeGoogle:
    def __init__(self):
        self.drives = {}            # google_sub -> list of (name, content, mtime)
        self.next_sub = "google-sub-alice"
        self.code_to_sub = {}

    def flow_factory(self, recovery=False):
        g = self

        class Flow:
            code_verifier = "v" * 64

            def authorization_url(self, **kw):
                return (f"https://accounts.google.com/o/oauth2/auth?state={urllib.parse.quote(kw['state'])}"
                        f"&redirect=" + ("recovery" if recovery else "register"), kw["state"])

            def fetch_token(self, code, code_verifier=None):
                if code == "bad-code":
                    raise RuntimeError("invalid_grant")
                self.credentials = types.SimpleNamespace(id_token="tok", sub=g.code_to_sub.get(code, g.next_sub))
        return Flow()

    def upload(self, service, username, share1):
        self.drives.setdefault(service.sub, []).append((f"{username}_share1.txt", share1, time.time()))

    def find(self, service, username, limit=10):
        files = [f for f in self.drives.get(service.sub, []) if f[0] == f"{username}_share1.txt"]
        files.sort(key=lambda f: f[2], reverse=True)
        out = []
        for _n, content, _t in files[:limit]:
            try:
                svapp.parse_share(content, expected_x=1)
                out.append(content)
            except ValueError:
                pass
        return out

    def put_file(self, sub, username, content, mtime=None):
        self.drives.setdefault(sub, []).append((f"{username}_share1.txt", content, mtime or time.time()))


@pytest.fixture
def env(monkeypatch):
    for k in list(os.environ):
        if k in BASE_ENV or k in ("BACKEND_URL", "ALLOWED_ORIGINS", "GOOGLE_REDIRECT_URI",
                                  "GOOGLE_RECOVERY_REDIRECT_URI", "SUPABASE_KEY"):
            monkeypatch.delenv(k, raising=False)
    for k, v in BASE_ENV.items():
        monkeypatch.setenv(k, v)
    yield monkeypatch


@pytest.fixture
def fake_db(env):
    db = FakeSupabase()
    svapp.reset_state(db)
    yield db
    svapp.reset_state(None)


@pytest.fixture
def google(fake_db, monkeypatch):
    g = FakeGoogle()
    monkeypatch.setattr(svapp, "get_google_flow", g.flow_factory)
    monkeypatch.setattr(svapp, "verified_google_identity", lambda creds: (creds.sub, f"{creds.sub}@example.com"))
    monkeypatch.setattr(svapp, "drive_service", lambda creds: types.SimpleNamespace(sub=creds.sub))
    monkeypatch.setattr(svapp, "drive_upload_share1", g.upload)
    monkeypatch.setattr(svapp, "drive_find_share1_candidates", g.find)
    return g


class Clock:
    def __init__(self):
        self.t = float(int(time.time()) // 30 * 30 + 5)   # 5 s into a TOTP step

    def time(self):
        return self.t

    def advance(self, seconds):
        self.t += seconds


@pytest.fixture
def clock(monkeypatch):
    c = Clock()
    monkeypatch.setattr(svapp, "time", types.SimpleNamespace(time=c.time))
    return c


@pytest.fixture
def client(fake_db, google, clock):
    svapp.app.config["TESTING"] = False
    return svapp.app.test_client()


@pytest.fixture(scope="session")
def legacy():
    with open(os.path.join(os.path.dirname(__file__), "fixtures", "legacy_fixtures.json")) as fh:
        return json.load(fh)


# ---------------------------------------------------------------------------
# Helpers used across test modules
# ---------------------------------------------------------------------------
NONCE = "n" * 43


def current_code(secret, offset=0):
    import pyotp
    return pyotp.TOTP(secret).at(int(svapp.time.time()) + offset * 30)


def seed_legacy_user(db, v, username, totp_secret=None, google_sub=None, with_entries=True):
    """Insert a user exactly as the OLD code would have stored it."""
    db.table("shares").insert({"username": username, "share_data": v["share2"]}).execute()
    if with_entries:
        for e in v["entries"]:
            db.table("shares").insert({"username": username, "service_name": e["service_name"],
                                       "service_username": e["service_username"],
                                       "encrypted_password": e["encrypted_password"]}).execute()
    if totp_secret:
        db.table("totp_secrets").insert({"username": username, "secret": totp_secret,
                                         "created_at": time.time()}).execute()
    if google_sub:
        db.table("vault_accounts").insert({"username": username, "google_sub": google_sub}).execute()


def seed_vault(db, v, username, totp_secret=None, google_sub="g-owner", with_entries=True):
    """Insert a vault as the CURRENT code stores it: verifier + Google binding, encrypted and
    confirmed authenticator. (The fixture's share file is in the old v1 format, still readable.)"""
    seed_legacy_user(db, v, username, with_entries=with_entries)
    db.table("vault_accounts").insert({"username": username, "google_sub": google_sub, "session_epoch": 0,
                                       "key_check": svapp.key_check_value(int(v["golden_key"]))}).execute()
    if totp_secret:
        enc = svapp.TOTP_ENC_PREFIX + svapp._data_fernet().encrypt(totp_secret.encode()).decode()
        db.table("totp_secrets").insert({"username": username, "secret": enc, "confirmed": True,
                                         "last_used_step": None, "created_at": time.time()}).execute()


def register(client, google, username="alice01", password="correct horse 1", sub="google-sub-alice"):
    google.next_sub = sub
    r = client.post("/api/register/init", json={"username": username, "password": password, "nonce": NONCE})
    assert r.status_code == 200, r.get_json()
    reg_id = r.get_json()["reg_id"]
    cb = client.get(f"/api/google/callback?state={urllib.parse.quote(reg_id)}&code=ok")
    assert cb.status_code == 302
    res = client.post("/api/register/result", json={"reg_id": reg_id, "nonce": NONCE})
    return reg_id, cb, res


def unlock(client, username, password, local_share, totp_secret, offset=0):
    r = client.post("/api/unlock/verify-share", json={"username": username, "password": password,
                                                     "local_share": local_share})
    if r.status_code != 200:
        return r
    tok = r.get_json()["session_token"]
    return client.post("/api/unlock/complete", json={"session_token": tok,
                                                     "totp_code": current_code(totp_secret, offset)})


def stepup(client, google, path, body, sub, headers=None):
    """POST to a step-up start endpoint, then finish the Google round-trip. Returns (id, callback)."""
    google.next_sub = sub
    r = client.post(path, json={**body, "nonce": NONCE}, headers=headers or {})
    assert r.status_code == 200, r.get_json()
    sid = r.get_json()["stepup_id"]
    cb = client.get(f"/api/recovery/callback?state={urllib.parse.quote(sid)}&code=ok")
    return sid, cb


def enroll_totp(client, google, username, password, local_share, sub="google-sub-alice"):
    """Full enrolment: share check -> Google step-up -> secret -> first code confirms."""
    r = client.post("/api/unlock/verify-share", json={"username": username, "password": password,
                                                     "local_share": local_share})
    assert r.status_code == 200, r.get_json()
    tok = r.get_json()["session_token"]
    sid, cb = stepup(client, google, "/api/totp/setup", {"session_token": tok}, sub)
    assert "stepup=totp" in cb.headers["Location"], cb.headers["Location"]
    s = client.post("/api/totp/setup/complete", json={"stepup_id": sid, "nonce": NONCE})
    assert s.status_code == 200, s.get_json()
    secret = s.get_json()["secret"]
    c = client.post("/api/unlock/complete", json={"session_token": s.get_json()["session_token"],
                                                 "totp_code": current_code(secret)})
    assert c.status_code == 200, c.get_json()
    return secret, c.get_json()


def start_recovery(client, google, username, sub):
    google.next_sub = sub
    r = client.post("/api/recovery/init", json={"username": username, "nonce": NONCE})
    assert r.status_code == 200, r.get_json()
    rid = r.get_json()["recovery_id"]
    cb = client.get(f"/api/recovery/callback?state={urllib.parse.quote(rid)}&code=ok")
    return rid, cb
