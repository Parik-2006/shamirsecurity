"""Registration / recovery failures after Google sign-in.

Regression for the first staging run: the Drive API was disabled in the OAuth
client's Google Cloud project, the Share 1 upload got HTTP 403 accessNotConfigured,
and the user only saw a generic REGISTRATION_FAILED. These tests pin down:
  * Drive failures map to specific, non-revealing codes;
  * a missing Drive grant is caught before anything is written;
  * a failed callback scrubs the pending key material and leaves no vault behind;
  * the same username can then register cleanly;
  * OAuth codes never reach the logs.
"""
import json
import logging
import types
import urllib.parse

import httplib2
import pytest
from googleapiclient.errors import HttpError

import app as svapp
from conftest import NONCE, enroll_totp, register, start_recovery


def http_error(status, reason, message="simulated"):
    body = {"error": {"code": status, "message": message,
                      "errors": [{"reason": reason, "domain": "usageLimits", "message": message}]}}
    return HttpError(httplib2.Response({"status": status}), json.dumps(body).encode(), uri="https://x/drive")


class FailingDrive:
    """A Drive service whose every request fails with the given HttpError."""
    def __init__(self, err):
        self.err = err

    def files(self):
        svc = self

        class _Req:
            def execute(self_inner):
                raise svc.err

        class _Files:
            def create(self_inner, **_k): return _Req()
            def list(self_inner, **_k): return _Req()
            def get_media(self_inner, **_k): return _Req()
        return _Files()


REAL_UPLOAD = svapp.drive_upload_share1           # captured before any fixture patches them
REAL_FIND = svapp.drive_find_share1_candidates


def use_real_drive_with(monkeypatch, err):
    """Run the real Drive helpers against a Drive that fails with `err`."""
    monkeypatch.setattr(svapp, "drive_service", lambda creds: FailingDrive(err))
    monkeypatch.setattr(svapp, "drive_upload_share1", REAL_UPLOAD)
    monkeypatch.setattr(svapp, "drive_find_share1_candidates", REAL_FIND)


def use_fake_drive(monkeypatch, google):
    monkeypatch.setattr(svapp, "drive_service", lambda creds: types.SimpleNamespace(sub=creds.sub))
    monkeypatch.setattr(svapp, "drive_upload_share1", google.upload)
    monkeypatch.setattr(svapp, "drive_find_share1_candidates", google.find)


def start_registration(client, google, username="newuser01", sub="google-sub-alice"):
    google.next_sub = sub
    r = client.post("/api/register/init", json={"username": username,
                                                "password": "correct horse 1",  # pragma: allowlist secret
                                                "nonce": NONCE})
    assert r.status_code == 200, r.get_json()
    return r.get_json()["reg_id"]


def callback(client, reg_id, code="ok"):
    return client.get(f"/api/google/callback?state={urllib.parse.quote(reg_id)}&code={code}")


def assert_nothing_left(fake_db, reg_id, username):
    row = fake_db.rows("pending_registrations", reg_id=reg_id)[0]
    assert row["secret_enc"] is None and row["local_share"] == ""
    assert row["completed"] is True and row["result_consumed"] is True
    assert fake_db.rows("vault_accounts", username=username) == []
    assert fake_db.rows("shares", username=username) == []


# --- classification ---------------------------------------------------------------
@pytest.mark.parametrize("status,reason,code", [
    (403, "accessNotConfigured", "DRIVE_API_DISABLED"),
    (403, "insufficientPermissions", "DRIVE_PERMISSION_MISSING"),
    (403, "storageQuotaExceeded", "DRIVE_QUOTA_EXCEEDED"),
    (500, "backendError", "DRIVE_UNAVAILABLE"),
    (429, "rateLimitExceeded", "DRIVE_UNAVAILABLE"),
])
def test_drive_errors_are_classified(status, reason, code):
    err = svapp.drive_api_error(http_error(status, reason, "Google says: secret-ish detail"), "upload")
    assert err.code == code
    assert "secret-ish detail" not in err.message       # Google's text is never reflected


def test_non_drive_errors_are_not_classified():
    assert svapp.drive_api_error(RuntimeError("x"), "upload") is None


# --- the staging failure: Drive API disabled ----------------------------------------
def test_drive_api_disabled_fails_clearly_and_cleans_up(client, google, fake_db, monkeypatch):
    use_real_drive_with(monkeypatch, http_error(403, "accessNotConfigured"))
    reg_id = start_registration(client, google)
    cb = callback(client, reg_id)
    assert cb.status_code == 302 and cb.headers["Location"].endswith("error=DRIVE_API_DISABLED")
    assert_nothing_left(fake_db, reg_id, "newuser01")
    res = client.post("/api/register/result", json={"reg_id": reg_id, "nonce": NONCE})
    assert res.status_code in (409, 410) and "local_share" not in res.get_json()


def test_same_username_registers_after_a_failed_attempt(client, google, fake_db, monkeypatch):
    use_real_drive_with(monkeypatch, http_error(403, "accessNotConfigured"))
    callback(client, start_registration(client, google))
    use_fake_drive(monkeypatch, google)      # the Drive API gets enabled
    _, cb, res = register(client, google, username="newuser01")
    assert "reg_status=ok" in cb.headers["Location"], cb.headers["Location"]
    assert res.status_code == 200 and res.get_json()["local_share"]
    assert len(fake_db.rows("vault_accounts", username="newuser01")) == 1


def test_drive_permission_not_granted_is_caught_before_writing(client, google, fake_db, monkeypatch):
    real_factory = google.flow_factory

    def factory(recovery=False):
        flow = real_factory(recovery)
        orig = flow.fetch_token

        def fetch_token(**kw):
            orig(**kw)
            flow.credentials.granted_scopes = ["openid", "https://www.googleapis.com/auth/userinfo.email"]
        flow.fetch_token = fetch_token
        return flow
    monkeypatch.setattr(svapp, "get_google_flow", factory)
    uploads = []
    monkeypatch.setattr(svapp, "drive_upload_share1", lambda *a: uploads.append(a))
    reg_id = start_registration(client, google)
    cb = callback(client, reg_id)
    assert cb.headers["Location"].endswith("error=DRIVE_PERMISSION_MISSING")
    assert uploads == []
    assert_nothing_left(fake_db, reg_id, "newuser01")


def test_granted_scopes_as_string_with_drive_passes(client, google, fake_db, monkeypatch):
    real_factory = google.flow_factory

    def factory(recovery=False):
        flow = real_factory(recovery)
        orig = flow.fetch_token

        def fetch_token(**kw):
            orig(**kw)
            flow.credentials.granted_scopes = "openid email profile " + svapp.DRIVE_SCOPE
        flow.fetch_token = fetch_token
        return flow
    monkeypatch.setattr(svapp, "get_google_flow", factory)
    _, cb, res = register(client, google, username="newuser02")
    assert "reg_status=ok" in cb.headers["Location"] and res.status_code == 200


def test_share2_failure_removes_account_and_scrubs_pending(client, google, fake_db, monkeypatch):
    real_table = fake_db.table

    def table(name):
        q = real_table(name)
        if name == "shares":
            real_insert = q.insert

            def insert(payload):
                if "share_data" in payload:
                    raise RuntimeError("simulated share2 write failure")
                return real_insert(payload)
            q.insert = insert
        return q
    monkeypatch.setattr(fake_db, "table", table)
    reg_id = start_registration(client, google)
    cb = callback(client, reg_id)
    assert cb.headers["Location"].endswith("error=REGISTRATION_FAILED")
    assert_nothing_left(fake_db, reg_id, "newuser01")


def test_token_exchange_failure_scrubs_pending(client, google, fake_db):
    reg_id = start_registration(client, google)
    cb = callback(client, reg_id, code="bad-code")
    assert cb.headers["Location"].endswith("error=REGISTRATION_FAILED")
    assert_nothing_left(fake_db, reg_id, "newuser01")


def test_failed_callback_cannot_be_replayed(client, google, fake_db, monkeypatch):
    use_real_drive_with(monkeypatch, http_error(403, "accessNotConfigured"))
    reg_id = start_registration(client, google)
    callback(client, reg_id)
    again = callback(client, reg_id)
    assert again.headers["Location"].endswith("error=REGISTRATION_ALREADY_USED")


# --- recovery reads Drive too -------------------------------------------------------
def test_recovery_drive_failure_is_specific_and_closes_session(client, google, fake_db, monkeypatch):
    _, _, res = register(client, google, username="rec01")
    local = res.get_json()["local_share"]
    enroll_totp(client, google, "rec01", "correct horse 1", local)
    use_real_drive_with(monkeypatch, http_error(403, "accessNotConfigured"))
    rid, cb = start_recovery(client, google, "rec01", "google-sub-alice")
    assert cb.headers["Location"].endswith("recovery_error=DRIVE_API_DISABLED"), cb.headers["Location"]
    sess = fake_db.rows("recovery_sessions", recovery_id=rid)[0]
    assert sess["completed"] is True and not sess.get("share1_enc")


# --- logging ----------------------------------------------------------------------
def test_redaction_filter_strips_oauth_parameters():
    f = svapp._RedactQueryFilter()
    rec = logging.LogRecord("werkzeug", logging.INFO, __file__, 1,
                            '"GET /api/google/callback?state=%s&iss=x&code=%s&scope=openid HTTP/1.1" 302 -',
                            ("STATE-VALUE", "4/0AUn-ONE-TIME-CODE"), None)
    f.filter(rec)
    msg = rec.getMessage()
    assert "4/0AUn-ONE-TIME-CODE" not in msg and "STATE-VALUE" not in msg
    assert "code=<redacted>" in msg and "scope=openid" in msg


def test_failed_registration_logs_stage_but_no_secrets(client, google, fake_db, monkeypatch, caplog):
    use_real_drive_with(monkeypatch, http_error(403, "accessNotConfigured"))
    caplog.set_level(logging.INFO)
    reg_id = start_registration(client, google)
    callback(client, reg_id, code="ok-SECRET-CODE")
    text = caplog.text
    assert "stage=drive_upload" in text and "accessNotConfigured" in text
    for secret in ("ok-SECRET-CODE", reg_id, "correct horse 1"):
        assert secret not in text


def test_noisy_loggers_are_quiet():
    for name in ("werkzeug", "httpx"):
        assert logging.getLogger(name).getEffectiveLevel() >= logging.WARNING

# --- first production sign-in: Google refused the stored client secret ---------------
REAL_FLOW = svapp.get_google_flow                 # captured before any fixture patches it
GOOGLE_INVALID_CLIENT = {"error": "invalid_client", "error_description": "The provided client secret is invalid."}

def use_real_flow_with_bad_secret(monkeypatch):
    """The real google-auth/oauthlib code path; only the HTTP answer is simulated."""
    import requests
    import requests_oauthlib
    sent = []

    class Session(requests_oauthlib.OAuth2Session):
        def request(self, method, url, *a, **k):
            sent.append(url)
            resp = requests.Response()
            resp.status_code = 401
            resp.headers["Content-Type"] = "application/json"
            resp._content = json.dumps(GOOGLE_INVALID_CLIENT).encode()
            resp.request = requests.Request(method, url).prepare()
            return resp
    monkeypatch.setattr(requests_oauthlib, "OAuth2Session", Session)
    monkeypatch.setattr(svapp, "get_google_flow", REAL_FLOW)
    return sent

def test_invalid_client_secret_is_reported_as_a_server_fault(client, google, fake_db, monkeypatch, caplog):
    reg_id = start_registration(client, google)
    sent = use_real_flow_with_bad_secret(monkeypatch)
    uploads = []
    monkeypatch.setattr(svapp, "drive_upload_share1", lambda *a: uploads.append(a))
    with caplog.at_level(logging.INFO):
        cb = callback(client, reg_id, code="one-time-code-123")
    assert sent, "the real token request was not exercised"
    assert cb.headers["Location"].endswith("/auth-success?error=OAUTH_CLIENT_INVALID")
    assert uploads == []
    assert_nothing_left(fake_db, reg_id, "newuser01")
    assert "invalid_client" in caplog.text
    secret = svapp.cfg()["google_creds"]
    secret = (secret.get("web") or secret.get("installed"))["client_secret"]
    assert secret not in caplog.text and "one-time-code-123" not in caplog.text

def test_invalid_client_secret_in_recovery(client, google, fake_db, monkeypatch):
    register(client, google, username="newuser01")
    r = client.post("/api/recovery/init", json={"username": "newuser01", "nonce": NONCE}).get_json()
    rid = urllib.parse.parse_qs(urllib.parse.urlparse(r["auth_url"]).query)["state"][0]
    use_real_flow_with_bad_secret(monkeypatch)
    cb = client.get(f"/api/recovery/callback?state={urllib.parse.quote(rid)}&code=x1")
    assert "recovery_error=OAUTH_CLIENT_INVALID" in cb.headers["Location"]
    assert len(fake_db.rows("shares", username="newuser01")) == 1       # the vault is untouched

def test_vercel_access_log_hides_oauth_codes(env, capsys):
    import importlib.util
    import pathlib
    import sys
    from http import HTTPStatus
    from http.server import BaseHTTPRequestHandler

    class VercelHandler(BaseHTTPRequestHandler):          # as in vercel_runtime/vc_init.py
        def __init__(self):
            pass

        def log_message(self, format, *args):
            sys.stdout.write(format % args + "\n")

    before = BaseHTTPRequestHandler.log_request
    path = pathlib.Path(svapp.__file__).resolve().parent.parent / "api" / "index.py"
    spec = importlib.util.spec_from_file_location("vercel_entry", path)
    try:
        spec.loader.exec_module(importlib.util.module_from_spec(spec))
        h = VercelHandler()
        h.requestline = "GET /api/google/callback?state=STATE1&iss=x&code=4/CODE1&scope=s HTTP/1.1"
        h.log_request(HTTPStatus.FOUND)
    finally:
        BaseHTTPRequestHandler.log_request = before
    out = capsys.readouterr().out
    assert "/api/google/callback" in out and '" 302 -' in out
    assert "STATE1" not in out and "CODE1" not in out
