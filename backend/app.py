#!/usr/bin/env python
# =============================================================================
# Shamir Vault Backend — app.py
#
# Flows (all JSON under /api):
#   1. Registration  : POST /api/register/init  → Google OAuth → GET /api/google/callback
#                      → POST /api/register/result (one-time, nonce-bound)
#   2. Normal unlock : POST /api/unlock/verify-share → [POST /api/totp/setup]
#                      → POST /api/unlock/complete   → vault token
#   3. Recovery      : POST /api/recovery/init → Google OAuth → GET /api/recovery/callback
#                      → POST /api/recovery/complete (TOTP + user-chosen password)
#   4. Vault ops     : POST /api/add_password, /api/get_passwords, /api/update_password, /api/delete_password
#                      (Authorization: Bearer <vault token>)
#
# Security model (see SECURITY.md):
#   * Supabase is reached ONLY with a server-side secret/service-role key.
#     The anon/publishable key is refused.
#   * The golden key never leaves the server in clear: the browser holds an
#     encrypted, short-lived vault token instead.
#   * Every secret is required from the environment; nothing falls back to a
#     hardcoded or random value.
# =============================================================================

import base64
import functools
import hashlib
import hmac
import io
import json
import logging
import os
import random
import re
import secrets
import time
import urllib.parse
import uuid

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from flask import Flask, jsonify, redirect, request
import pyotp

log = logging.getLogger("shamir")
logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"))


class _RedactQueryFilter(logging.Filter):
    """Strip OAuth query parameters (one-time `code`, `state`) from any log line."""
    _pat = re.compile(r"([?&](?:code|state|recovery_id|stepup_id|session_token)=)[^&\s\"]+")

    def filter(self, record):
        try:
            msg = record.getMessage()
        except Exception:
            return True
        clean = self._pat.sub(r"\1<redacted>", msg)
        if clean != msg:
            record.msg, record.args = clean, ()
        return True


for _h in logging.getLogger().handlers:
    _h.addFilter(_RedactQueryFilter())
# Access-log lines carry full callback URLs; request-level HTTP client lines carry
# usernames and record ids. Neither is needed in production logs.
for _name in ("werkzeug", "httpx", "httpcore", "hpack", "googleapiclient.discovery_cache"):
    logging.getLogger(_name).setLevel(logging.WARNING)
# Google may return a superset/subset of the requested scopes; let the token exchange
# finish and verify the scopes we need explicitly (require_drive_scope).
os.environ.setdefault("OAUTHLIB_RELAX_TOKEN_SCOPE", "1")

APP_VERSION = "2.0.0-security"

# ---------------------------------------------------------------------------
# Tunables
# ---------------------------------------------------------------------------
SHARE_SESSION_TTL = 300          # share-verified token (password + file proven)
VAULT_SESSION_TTL = 30 * 60      # vault token
REGISTRATION_TTL = 15 * 60       # OAuth must finish within this window
REGISTRATION_RESULT_TTL = 60 * 60
RECOVERY_TTL = 15 * 60
RECOVERY_MAX_ATTEMPTS = 5
STEPUP_TTL = 15 * 60             # Google step-up (TOTP enrolment / key rotation)
STEPUP_PURPOSES = ("totp_enroll", "rotate")
PBKDF2_LEGACY_ITERATIONS = 100_000   # local_share.enc v1 (never change: existing files)
PBKDF2_V2_ITERATIONS = 600_000       # local_share.enc v2 (OWASP 2023 for SHA-256)
LOCAL_SHARE_V2_MAGIC = b"SV2"
TOTP_ENC_PREFIX = "enc:v1:"
KEY_CHECK_INFO = b"shamir-vault-key-check-v1"

NEW_USERNAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._@-]{2,63}$")
MIN_PASSWORD_LEN = 8
MAX_PASSWORD_LEN = 1024
MAX_FIELD_LEN = 512
MAX_SECRET_LEN = 4096

DRIVE_SCOPE = "https://www.googleapis.com/auth/drive.file"
GOOGLE_SCOPES = [
    DRIVE_SCOPE,
    "https://www.googleapis.com/auth/userinfo.email",
    "https://www.googleapis.com/auth/userinfo.profile",
    "openid",
]

# ---------------------------------------------------------------------------
# Configuration (read from the environment, validated, never defaulted)
# ---------------------------------------------------------------------------
REQUIRED_ENV = (
    "SUPABASE_URL",
    "SUPABASE_SERVICE_ROLE_KEY",
    "JWT_SECRET",
    "DATA_ENCRYPTION_KEY",
    "FRONTEND_URL",
    "GOOGLE_CREDENTIALS_JSON",
)


class ConfigError(RuntimeError):
    pass


def _b64url_json(segment):
    pad = "=" * (-len(segment) % 4)
    return json.loads(base64.urlsafe_b64decode(segment + pad))


def assert_server_side_key(key):
    """Refuse any Supabase key that is not a server-side (secret/service_role) key."""
    if not key:
        raise ConfigError("SUPABASE_SERVICE_ROLE_KEY is not set")
    if key.startswith("sb_publishable_"):
        raise ConfigError("SUPABASE_SERVICE_ROLE_KEY is a publishable key; a secret key is required")
    if key.startswith("sb_secret_"):
        return
    parts = key.split(".")
    if len(parts) == 3:
        try:
            role = _b64url_json(parts[1]).get("role")
        except Exception:
            raise ConfigError("SUPABASE_SERVICE_ROLE_KEY is not a valid key")
        if role != "service_role":
            raise ConfigError("SUPABASE_SERVICE_ROLE_KEY must have role=service_role (got a non-server key)")
        return
    raise ConfigError("SUPABASE_SERVICE_ROLE_KEY has an unrecognised format")


def _load_config():
    env = os.environ
    missing = [k for k in REQUIRED_ENV if not env.get(k)]
    if missing:
        raise ConfigError("Missing required environment variables: " + ", ".join(missing))
    assert_server_side_key(env["SUPABASE_SERVICE_ROLE_KEY"])
    if len(env["JWT_SECRET"]) < 32:
        raise ConfigError("JWT_SECRET must be at least 32 characters")
    try:
        Fernet(env["DATA_ENCRYPTION_KEY"].encode())
    except Exception:
        raise ConfigError("DATA_ENCRYPTION_KEY must be a Fernet key (Fernet.generate_key())")
    try:
        creds = json.loads(env["GOOGLE_CREDENTIALS_JSON"])
        if "web" not in creds and "installed" not in creds:
            raise ValueError
    except Exception:
        raise ConfigError("GOOGLE_CREDENTIALS_JSON must be the OAuth client JSON ('web' or 'installed')")

    frontend = env["FRONTEND_URL"].rstrip("/")
    backend = env.get("BACKEND_URL", "").rstrip("/") or frontend   # same origin on Vercel
    for name, url in (("FRONTEND_URL", frontend), ("BACKEND_URL", backend)):
        if not re.match(r"^https://[^/\s]+$", url) and not re.match(r"^http://(localhost|127\.0\.0\.1)(:\d+)?$", url):
            raise ConfigError(f"{name} must be an https origin (no path)")

    origins = {frontend}
    for o in env.get("ALLOWED_ORIGINS", "").split(","):
        o = o.strip().rstrip("/")
        if o:
            if o == "*":
                raise ConfigError("ALLOWED_ORIGINS must not contain '*'")
            origins.add(o)

    return {
        "supabase_url": env["SUPABASE_URL"],
        "supabase_key": env["SUPABASE_SERVICE_ROLE_KEY"],
        "jwt_secret": env["JWT_SECRET"].encode(),
        "data_key": env["DATA_ENCRYPTION_KEY"].encode(),
        "google_creds": json.loads(env["GOOGLE_CREDENTIALS_JSON"]),
        "frontend_url": frontend,
        "backend_url": backend,
        "redirect_uri": env.get("GOOGLE_REDIRECT_URI") or f"{backend}/api/google/callback",
        "recovery_redirect_uri": env.get("GOOGLE_RECOVERY_REDIRECT_URI") or f"{backend}/api/recovery/callback",
        "allowed_origins": sorted(origins),
    }


_state = {"config": None, "supabase": None}


def cfg():
    if _state["config"] is None:
        _state["config"] = _load_config()
    return _state["config"]


def config_ok():
    try:
        cfg()
        return True
    except ConfigError as e:
        # Messages name the failing variable/check only; they never contain values.
        log.error("configuration invalid: %s", e)
        return False


def get_supabase():
    if _state["supabase"] is None:
        from supabase import ClientOptions, create_client
        c = cfg()
        _state["supabase"] = create_client(
            c["supabase_url"], c["supabase_key"],
            options=ClientOptions(postgrest_client_timeout=10, storage_client_timeout=10),
        )
    return _state["supabase"]


def reset_state(supabase_client=None):
    """Test hook: drop cached config/clients (optionally inject a fake client)."""
    _state["config"] = None
    _state["supabase"] = supabase_client


# ---------------------------------------------------------------------------
# App, CORS, headers, errors
# ---------------------------------------------------------------------------
app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 64 * 1024


def _cors_origins():
    try:
        return cfg()["allowed_origins"]
    except ConfigError:
        return []


# Explicit origin allow-list (no wildcard, no credentials: no cookies are used).
@app.before_request
def _check_origin():
    origin = request.headers.get("Origin")
    request._sv_origin_ok = bool(origin) and origin.rstrip("/") in _cors_origins()


@app.before_request
def _require_config():
    # Fail closed: no API route runs with missing/unsafe configuration.
    if request.path.startswith("/api/") and request.path != "/api/health":
        cfg()


@app.after_request
def _security_headers(resp):
    origin = request.headers.get("Origin")
    resp.headers.pop("Access-Control-Allow-Origin", None)
    resp.headers.pop("Access-Control-Allow-Credentials", None)
    if origin and getattr(request, "_sv_origin_ok", False):
        resp.headers["Access-Control-Allow-Origin"] = origin
        resp.headers["Vary"] = "Origin"
        resp.headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization"
        resp.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Referrer-Policy"] = "no-referrer"
    resp.headers["X-Frame-Options"] = "DENY"
    if request.path.startswith("/api/"):
        resp.headers["Cache-Control"] = "no-store"
    return resp


class ApiError(Exception):
    def __init__(self, message, status=400, code="BAD_REQUEST"):
        super().__init__(message)
        self.message, self.status, self.code = message, status, code


@app.errorhandler(ApiError)
def _api_error(e):
    return jsonify({"status": "error", "code": e.code, "message": e.message}), e.status


@app.errorhandler(ConfigError)
def _config_error(e):
    log.error("configuration error: %s", e)
    return jsonify({"status": "error", "code": "SERVER_MISCONFIGURED",
                    "message": "Service is not configured."}), 503


@app.errorhandler(404)
def _not_found(_e):
    return jsonify({"status": "error", "code": "NOT_FOUND", "message": "Not Found"}), 404


@app.errorhandler(405)
def _method_not_allowed(_e):
    return jsonify({"status": "error", "code": "METHOD_NOT_ALLOWED", "message": "Method not allowed"}), 405


@app.errorhandler(413)
def _too_large(_e):
    return jsonify({"status": "error", "code": "TOO_LARGE", "message": "Request too large"}), 413


@app.errorhandler(Exception)
def _unhandled(e):
    from werkzeug.exceptions import HTTPException
    if isinstance(e, HTTPException):
        return jsonify({"status": "error", "code": "HTTP_ERROR", "message": e.name}), e.code
    error_id = uuid.uuid4().hex[:12]
    log.exception("unhandled error id=%s", error_id)
    return jsonify({"status": "error", "code": "INTERNAL",
                    "message": f"Internal error (ref {error_id})."}), 500


def body():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise ApiError("JSON body required", 400)
    return data


def field(data, name, required=True, max_len=MAX_FIELD_LEN, strip=True):
    v = data.get(name, "")
    if v is None:
        v = ""
    if not isinstance(v, str):
        raise ApiError(f"{name} must be a string", 400)
    if strip:
        v = v.strip()
    if required and not v:
        raise ApiError(f"{name} required", 400)
    if len(v) > max_len:
        raise ApiError(f"{name} too long", 400)
    return v


def existing_username(data):
    u = field(data, "username", max_len=128)
    if any(ord(ch) < 32 for ch in u):
        raise ApiError("Invalid username", 400)
    return u


def check_new_password(pw):
    if not (MIN_PASSWORD_LEN <= len(pw) <= MAX_PASSWORD_LEN):
        raise ApiError(f"Password must be {MIN_PASSWORD_LEN}-{MAX_PASSWORD_LEN} characters", 400, "WEAK_PASSWORD")


def check_nonce(n):
    if not re.fullmatch(r"[A-Za-z0-9_-]{32,128}", n or ""):
        raise ApiError("A valid client nonce is required", 400)


def sha256_hex(s):
    return hashlib.sha256(s.encode()).hexdigest()


def frontend_redirect(path, **params):
    q = urllib.parse.urlencode(params)
    return redirect(f"{cfg()['frontend_url']}{path}" + (f"?{q}" if q else ""), code=302)


def client_ip():
    # Vercel overwrites x-forwarded-for / x-real-ip with the real client address.
    ip = request.headers.get("x-real-ip") or (request.headers.get("x-forwarded-for", "").split(",")[0])
    return (ip or request.remote_addr or "unknown").strip()


# ---------------------------------------------------------------------------
# Supabase helpers
# ---------------------------------------------------------------------------
def db():
    return get_supabase()


def rate_limit(name, key, limit, window):
    """Fixed-window limiter stored in Supabase (works across stateless instances).
    Fails closed: if the limiter is unavailable the request is refused."""
    bucket = f"{name}:{sha256_hex(key)[:40]}"
    try:
        res = db().rpc("sv_rate_limit_hit", {
            "p_bucket": bucket, "p_window_seconds": int(window), "p_max": int(limit),
        }).execute()
        allowed = res.data
        if isinstance(allowed, list):
            allowed = allowed[0] if allowed else False
        if isinstance(allowed, dict):
            allowed = next(iter(allowed.values()), False)
    except Exception:
        log.exception("rate limiter unavailable")
        raise ApiError("Service temporarily unavailable", 503, "RATE_LIMITER_UNAVAILABLE")
    if not allowed:
        raise ApiError("Too many attempts. Please wait and try again.", 429, "RATE_LIMITED")


def limit_attempts(name, username, ip_limit, pair_limit, user_ceiling, window):
    """Lockout-resistant limiting for unauthenticated endpoints.

    * per IP                 — stops one client hammering many accounts;
    * per (IP, username)     — the strict limit on guessing one account;
    * per username (ceiling) — high, so a stranger on one IP cannot lock the real
      owner out, but a distributed attack on one account is still bounded.
      user_ceiling=None for endpoints that guess no secret (no per-user lockout).
    """
    ip = client_ip()
    rate_limit(f"{name}:ip", ip, ip_limit, window)
    if username:
        u = username.lower()
        rate_limit(f"{name}:ipuser", f"{ip}|{u}", pair_limit, window)
        if user_ceiling:
            rate_limit(f"{name}:user", u, user_ceiling, window)


def get_share2(username):
    resp = (db().table("shares").select("share_data")
            .eq("username", username).not_.is_("share_data", "null").execute())
    return resp.data[0]["share_data"] if resp.data else None


def get_account(username):
    resp = db().table("vault_accounts").select("*").eq("username", username).execute()
    return resp.data[0] if resp.data else None


def username_taken(username):
    if get_share2(username) or get_account(username):
        return True
    resp = db().table("totp_secrets").select("username").eq("username", username).execute()
    return bool(resp.data)


def vault_rows(username):
    resp = (db().table("shares").select("*").eq("username", username)
            .not_.is_("encrypted_password", "null").execute())
    return resp.data or []


# ---------------------------------------------------------------------------
# Shamir Math  (UNCHANGED — must stay bit-compatible with existing shares)
# ---------------------------------------------------------------------------
PRIME = 2**127 - 1


def make_random_shares(secret_int, minimum, shares, prime=PRIME):
    poly = [secret_int] + [random.SystemRandom().randint(0, prime - 1) for _ in range(minimum - 1)]
    return [(i, sum(coef * pow(i, exp) for exp, coef in enumerate(poly)) % prime)
            for i in range(1, shares + 1)]


def recover_secret(shares, prime=PRIME):
    x_s, y_s = zip(*shares)
    return _lagrange_interpolate(0, x_s, y_s, prime)


def _lagrange_interpolate(x, x_s, y_s, p):
    k = len(x_s)

    def PI(vals):
        acc = 1
        for v in vals:
            acc *= v
        return acc
    nums, dens = [], []
    for i in range(k):
        others = list(x_s)
        cur = others.pop(i)
        nums.append(PI(x - o for o in others))
        dens.append(PI(cur - o for o in others))
    den = PI(dens)
    num = sum(_divmod(nums[i] * den * y_s[i] % p, dens[i], p) for i in range(k))
    return (_divmod(num, den, p) + p) % p


def _extended_gcd(a, b):
    x, last_x, y, last_y = 0, 1, 1, 0
    while b:
        q = a // b
        a, b = b, a % b
        x, last_x = last_x - q * x, x
        y, last_y = last_y - q * y, y
    return last_x, last_y


def _divmod(num, den, p):
    inv, _ = _extended_gcd(den % p, p)
    return num * inv


def parse_share(s, expected_x=None):
    if not isinstance(s, str) or not re.fullmatch(r"\d{1,3}-\d{1,60}", s.strip()):
        raise ValueError("malformed share")
    x, y = (int(v) for v in s.strip().split("-"))
    if not (0 < x < 256 and 0 <= y < PRIME):
        raise ValueError("share out of range")
    if expected_x is not None and x != expected_x:
        raise ValueError("unexpected share index")
    return (x, y)


def share_at(shares, x):
    """Evaluate the degree-1 polynomial defined by two shares at index x.
    With a 2-of-3 scheme, share1 + share2 determine share3 exactly."""
    x_s, y_s = zip(*shares)
    return (x, _lagrange_interpolate(x, x_s, y_s, PRIME))


# ---------------------------------------------------------------------------
# Local share file crypto
#   v1 (legacy): base64( salt[16] || b"::" || Fernet(PBKDF2-100k) )
#   v2 (new)   : base64( b"SV2" || salt[16] || Fernet(PBKDF2-600k) )
# ---------------------------------------------------------------------------
def derive_key(password, salt, iterations=PBKDF2_LEGACY_ITERATIONS):
    kdf = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=iterations)
    return base64.urlsafe_b64encode(kdf.derive(password.encode()))


def golden_int_to_fernet(golden_int):
    key_bytes = hashlib.sha256(str(golden_int).encode()).digest()
    return base64.urlsafe_b64encode(key_bytes)


def _decrypt_v1(raw, password):
    # Fixed offsets: the legacy writer always used a 16-byte salt. The old
    # split(b"::") parser broke whenever the random salt itself contained "::".
    if len(raw) < 19 or raw[16:18] != b"::":
        raise InvalidToken()
    return Fernet(derive_key(password, raw[:16])).decrypt(raw[18:]).decode()


def _decrypt_v2(raw, password):
    salt, token = raw[3:19], raw[19:]
    return Fernet(derive_key(password, salt, PBKDF2_V2_ITERATIONS)).decrypt(token).decode()


def decrypt_local_share(local_share_package, password):
    """Decrypt local_share.enc (v1 or v2); return the share string e.g. '3-1234'."""
    try:
        raw = base64.b64decode(local_share_package.strip(), validate=True)
    except Exception:
        raise InvalidToken()
    if raw.startswith(LOCAL_SHARE_V2_MAGIC):
        try:
            return _decrypt_v2(raw, password)
        except InvalidToken:
            pass   # a legacy salt could start with "SV2" by chance: fall through
    return _decrypt_v1(raw, password)


def encrypt_share(share_str, password):
    """Encrypt a share string with a password (v2 format)."""
    salt = os.urandom(16)
    token = Fernet(derive_key(password, salt, PBKDF2_V2_ITERATIONS)).encrypt(share_str.encode())
    return base64.b64encode(LOCAL_SHARE_V2_MAGIC + salt + token).decode()


# ---------------------------------------------------------------------------
# Server-side sealing (sessions) and at-rest encryption
# ---------------------------------------------------------------------------
def _hkdf(secret, info):
    return base64.urlsafe_b64encode(
        HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=info).derive(secret))


def _session_fernet():
    return Fernet(_hkdf(cfg()["jwt_secret"], b"shamir-session-token-v2"))


def _data_fernet():
    return Fernet(cfg()["data_key"])


def seal_token(purpose, ttl, **claims):
    now = int(time.time())
    payload = {"p": purpose, "iat": now, "exp": now + ttl, "jti": secrets.token_urlsafe(12), **claims}
    return _session_fernet().encrypt(json.dumps(payload).encode()).decode()


def open_token(token, purpose):
    if not token or not isinstance(token, str) or len(token) > MAX_SECRET_LEN:
        raise ApiError("Session missing. Please start again.", 401, "SESSION_INVALID")
    try:
        payload = json.loads(_session_fernet().decrypt(token.encode()))
    except Exception:
        raise ApiError("Session invalid. Please start again.", 401, "SESSION_INVALID")
    if payload.get("p") != purpose:
        raise ApiError("Session invalid. Please start again.", 401, "SESSION_INVALID")
    if time.time() > payload.get("exp", 0):
        raise ApiError("Session expired. Please start again.", 401, "SESSION_EXPIRED")
    return payload


def encrypt_at_rest(obj):
    return _data_fernet().encrypt(json.dumps(obj).encode()).decode()


def decrypt_at_rest(blob):
    return json.loads(_data_fernet().decrypt(blob.encode()))


def bearer_token():
    h = request.headers.get("Authorization", "")
    return h[7:].strip() if h.lower().startswith("bearer ") else ""


def ensure_account(username):
    """vault_accounts row for a vault (legacy vaults get one with key_check NULL)."""
    acct = get_account(username)
    if acct is not None:
        return acct
    now = time.time()
    try:
        db().table("vault_accounts").insert({"username": username, "session_epoch": 0,
                                             "created_at": now, "updated_at": now}).execute()
    except Exception:
        pass            # created concurrently
    acct = get_account(username)
    if acct is None:
        raise ApiError("Service temporarily unavailable", 503, "ACCOUNT_STATE_UNAVAILABLE")
    return acct


def session_epoch(acct):
    return int(acct.get("session_epoch") or 0)


def bump_session_epoch(username):
    """Invalidate every vault token issued so far for this vault (compare-and-set)."""
    for _ in range(3):
        acct = ensure_account(username)
        e = session_epoch(acct)
        q = db().table("vault_accounts").update({"session_epoch": e + 1, "updated_at": time.time()})             .eq("username", username)
        q = q.is_("session_epoch", "null") if acct.get("session_epoch") is None else q.eq("session_epoch", e)
        if q.execute().data:
            return e + 1
    raise ApiError("Service temporarily unavailable", 503, "ACCOUNT_STATE_UNAVAILABLE")


def issue_vault_token(username, golden_int):
    e = session_epoch(ensure_account(username))
    return seal_token("vault", VAULT_SESSION_TTL, u=username, k=str(golden_int), e=e)


def require_vault(fn):
    """Vault token + server-side revocation check (fails closed if the DB is unreachable)."""
    @functools.wraps(fn)
    def wrapper(*a, **kw):
        p = open_token(bearer_token(), "vault")
        try:
            acct = get_account(p["u"])
        except Exception:
            log.exception("session check unavailable")
            raise ApiError("Service temporarily unavailable", 503, "SESSION_CHECK_UNAVAILABLE")
        if acct is None or "e" not in p or session_epoch(acct) != int(p["e"]):
            raise ApiError("Session was signed out. Please unlock again.", 401, "SESSION_REVOKED")
        return fn(p["u"], int(p["k"]), *a, **kw)
    return wrapper


# ---------------------------------------------------------------------------
# Key verification: distinguish "empty vault" from "wrong key"
# ---------------------------------------------------------------------------
def key_check_value(golden_int):
    return hmac.new(golden_int_to_fernet(golden_int), KEY_CHECK_INFO, hashlib.sha256).hexdigest()


def assess_key(username, golden_int, rows=None):
    """Return 'verified', 'empty' or 'mismatch' for a reconstructed golden key."""
    acct = get_account(username)
    if acct and acct.get("key_check"):
        return "verified" if hmac.compare_digest(acct["key_check"], key_check_value(golden_int)) else "mismatch"
    rows = vault_rows(username) if rows is None else rows
    if not rows:
        return "empty"
    f = Fernet(golden_int_to_fernet(golden_int))
    for r in rows:
        try:
            f.decrypt(r["encrypted_password"].encode())
            return "verified"
        except Exception:
            continue
    return "mismatch"


def pin_key_check(username, golden_int, google_sub=None):
    """Store the verifier once the key is known-good (or defines the first entry)."""
    acct = get_account(username)
    kc = key_check_value(golden_int)
    if acct is None:
        row = {"username": username, "key_check": kc, "created_at": time.time(), "updated_at": time.time()}
        if google_sub:
            row["google_sub"] = google_sub
        db().table("vault_accounts").insert(row).execute()
        return
    update = {}
    if not acct.get("key_check"):
        update["key_check"] = kc
    if google_sub and not acct.get("google_sub"):
        update["google_sub"] = google_sub
    if update:
        update["updated_at"] = time.time()
        db().table("vault_accounts").update(update).eq("username", username).execute()


KEY_MISMATCH_MSG = ("Your shares reconstruct a key that does not match your stored vault entries. "
                    "This account needs assisted repair; no data was changed.")


# ---------------------------------------------------------------------------
# TOTP
# ---------------------------------------------------------------------------
def _totp_row(username):
    resp = db().table("totp_secrets").select("*").eq("username", username).execute()
    return resp.data[0] if resp.data else None


def _totp_secret_plain(stored):
    if stored.startswith(TOTP_ENC_PREFIX):
        return _data_fernet().decrypt(stored[len(TOTP_ENC_PREFIX):].encode()).decode()
    return stored   # legacy plaintext secret


def verify_totp(username, code):
    """Verify a 6-digit code once (replay-protected). Returns (ok, reason)."""
    if not re.fullmatch(r"\d{6}", code or ""):
        return False, "Enter the 6-digit code."
    row = _totp_row(username)
    if not row:
        return False, "Authenticator not set up for this vault."
    totp = pyotp.TOTP(_totp_secret_plain(row["secret"]))
    now_step = int(time.time()) // 30
    matched = None
    for step in (now_step - 1, now_step, now_step + 1):
        if hmac.compare_digest(totp.at(step * 30), code):
            matched = step
            break
    if matched is None:
        return False, "Invalid or expired code."
    # Atomic single-use: only succeeds if this step is newer than the last used one.
    # A NEW enrolment (confirmed = FALSE) becomes confirmed by its first valid code.
    # A LEGACY row (confirmed IS NULL) stays NULL: its secret is presumed exposed and
    # must remain replaceable by the owner via /api/totp/setup.
    update = {"last_used_step": matched}
    if row.get("confirmed") is False:
        update["confirmed"] = True
    res = (db().table("totp_secrets")
           .update(update)
           .eq("username", username)
           .or_(f"last_used_step.is.null,last_used_step.lt.{matched}")
           .execute())
    if not res.data:
        return False, "This code was already used. Wait for the next one."
    return True, "OK"


# ---------------------------------------------------------------------------
# Google OAuth / Drive  (imports are lazy: keeps cold starts and tests light)
# ---------------------------------------------------------------------------
def get_google_flow(recovery=False):
    from google_auth_oauthlib.flow import Flow
    c = cfg()
    creds_data = json.loads(json.dumps(c["google_creds"]))
    redirect_uri = c["recovery_redirect_uri"] if recovery else c["redirect_uri"]
    src = creds_data.get("web") or creds_data.get("installed")
    client_config = {"web": {
        "client_id": src["client_id"],
        "client_secret": src["client_secret"],
        "auth_uri": src.get("auth_uri", "https://accounts.google.com/o/oauth2/auth"),
        "token_uri": src.get("token_uri", "https://oauth2.googleapis.com/token"),
        "redirect_uris": [redirect_uri],
    }}
    flow = Flow.from_client_config(client_config, scopes=GOOGLE_SCOPES)
    flow.redirect_uri = redirect_uri
    return flow


def google_client_id():
    c = cfg()["google_creds"]
    return (c.get("web") or c.get("installed"))["client_id"]


def verified_google_identity(credentials):
    """Verify the OpenID id_token signature/audience; return (sub, email)."""
    from google.auth.transport.requests import Request
    from google.oauth2 import id_token
    if not getattr(credentials, "id_token", None):
        raise ApiError("Google did not return an identity token", 401, "OAUTH_NO_IDENTITY")
    info = id_token.verify_oauth2_token(credentials.id_token, Request(), google_client_id())
    return info["sub"], info.get("email")


def require_drive_scope(credentials):
    """The user can untick the Drive checkbox on Google's consent screen. Fail clearly."""
    granted = getattr(credentials, "granted_scopes", None)
    if granted is None:
        return                      # not reported: the Drive call itself will tell us
    if isinstance(granted, str):
        granted = granted.split()
    if DRIVE_SCOPE not in set(granted):
        log.warning("google: drive.file scope not granted")
        raise ApiError("Google Drive access was not granted. Start again and allow it.",
                       403, "DRIVE_PERMISSION_MISSING")


def _drive_reasons(exc):
    reasons = []
    for d in (getattr(exc, "error_details", None) or []):
        if isinstance(d, dict) and d.get("reason"):
            reasons.append(d["reason"])
    if not reasons:
        try:
            err = json.loads(getattr(exc, "content", b"") or b"{}").get("error", {})
            reasons = [e.get("reason") for e in err.get("errors", []) + err.get("details", [])
                       if isinstance(e, dict) and e.get("reason")]
        except Exception:
            pass
    return reasons


def drive_api_error(exc, stage):
    """Translate a Google Drive HttpError into an ApiError. Logs status/reason only."""
    from googleapiclient.errors import HttpError
    if not isinstance(exc, HttpError):
        return None
    status = getattr(getattr(exc, "resp", None), "status", None)
    reasons = _drive_reasons(exc)
    log.error("google drive %s failed: status=%s reason=%s", stage, status, ",".join(reasons) or "unknown")
    if "accessNotConfigured" in reasons or "SERVICE_DISABLED" in reasons:
        return ApiError("Google Drive is not enabled for this app. Please contact support.",
                        503, "DRIVE_API_DISABLED")
    if "storageQuotaExceeded" in reasons:
        return ApiError("Your Google Drive is full.", 507, "DRIVE_QUOTA_EXCEEDED")
    if status in (401, 403) and any(r in ("insufficientPermissions", "insufficientFilePermissions",
                                          "authError", "ACCESS_TOKEN_SCOPE_INSUFFICIENT") for r in reasons):
        return ApiError("Google Drive access was not granted. Start again and allow it.",
                        403, "DRIVE_PERMISSION_MISSING")
    return ApiError("Google Drive is temporarily unavailable. Please try again.", 503, "DRIVE_UNAVAILABLE")


def drive_service(credentials):
    from googleapiclient.discovery import build
    return build("drive", "v3", credentials=credentials, cache_discovery=False)


def drive_escape(s):
    return s.replace("\\", "\\\\").replace("'", "\\'")


def drive_upload_share1(service, username, share1_str):
    from googleapiclient.http import MediaIoBaseUpload
    media = MediaIoBaseUpload(io.BytesIO(share1_str.encode()), mimetype="text/plain")
    try:
        service.files().create(body={"name": f"{username}_share1.txt"}, media_body=media, fields="id").execute()
    except Exception as e:
        err = drive_api_error(e, "upload")
        if err:
            raise err from None
        raise


def drive_find_share1_candidates(service, username, limit=10):
    try:
        return _drive_find_share1_candidates(service, username, limit)
    except Exception as e:
        err = drive_api_error(e, "read")
        if err:
            raise err from None
        raise


def _drive_find_share1_candidates(service, username, limit=10):
    from googleapiclient.http import MediaIoBaseDownload
    q = f"name = '{drive_escape(username + '_share1.txt')}' and trashed = false"
    files = service.files().list(q=q, spaces="drive", orderBy="modifiedTime desc",
                                 pageSize=limit, fields="files(id, name, modifiedTime)").execute().get("files", [])
    out = []
    for f in files[:limit]:
        fh = io.BytesIO()
        dl = MediaIoBaseDownload(fh, service.files().get_media(fileId=f["id"]))
        done = False
        while not done:
            _, done = dl.next_chunk()
        content = fh.getvalue()[:256].decode("utf-8", "ignore").strip()
        try:
            parse_share(content, expected_x=1)
            out.append(content)
        except ValueError:
            continue
    return out


def safe_login_hint(username):
    return username if re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", username) else None


# ---------------------------------------------------------------------------
# Health
# ---------------------------------------------------------------------------
@app.route("/healthz")
def healthz():
    return "OK", 200


@app.route("/api/health", methods=["GET"])
def health():
    ok = config_ok()
    return jsonify({"status": "ok" if ok else "degraded", "config_ok": ok, "version": APP_VERSION}), (200 if ok else 503)


# =============================================================================
# REGISTRATION
# =============================================================================
def _expire_stale_pending():
    """Best-effort: scrub new-format pending rows whose result was never collected.
    Only touches rows written by this code (secret_enc not null); legacy rows are
    left for the approved cleanup plan."""
    try:
        (db().table("pending_registrations")
         .update({"secret_enc": None, "local_share": ""})
         .not_.is_("secret_enc", "null")
         .lt("created_at", time.time() - REGISTRATION_RESULT_TTL).execute())
    except Exception:
        log.warning("pending registration scrub failed", exc_info=True)


@app.route("/api/register/init", methods=["POST"])
def register_init():
    data = body()
    username = field(data, "username", max_len=64)
    password = field(data, "password", max_len=MAX_PASSWORD_LEN, strip=False)
    nonce = field(data, "nonce", max_len=128)
    check_nonce(nonce)
    if not NEW_USERNAME_RE.fullmatch(username):
        raise ApiError("Username must be 3-64 characters: letters, digits, . _ @ -", 400, "INVALID_USERNAME")
    check_new_password(password)
    limit_attempts("register", username, 10, 5, None, 15 * 60)

    # Never overwrite or delete an existing vault.
    if username_taken(username):
        raise ApiError("That username is not available.", 409, "USERNAME_TAKEN")

    golden_key_int = random.SystemRandom().randint(1, PRIME - 1)
    s1, s2, s3 = [f"{x}-{y}" for x, y in make_random_shares(golden_key_int, 2, 3)]
    local_share_package = encrypt_share(s3, password)

    reg_id = secrets.token_urlsafe(32)
    flow = get_google_flow()
    auth_url, _ = flow.authorization_url(
        access_type="online", prompt="consent select_account",
        state=reg_id, login_hint=safe_login_hint(username), include_granted_scopes="false")

    db().table("pending_registrations").insert({
        "reg_id": reg_id,
        "username": username,
        "share1": "",                 # legacy column: never store a plaintext share
        "golden_key": "",             # legacy column: never store the golden key
        "local_share": local_share_package,   # password-encrypted share3
        "secret_enc": encrypt_at_rest({"s1": s1, "s2": s2, "k": str(golden_key_int)}),
        "nonce_hash": sha256_hex(nonce),
        "code_verifier": getattr(flow, "code_verifier", None),
        "created_at": time.time(),
        "completed": False,
        "result_consumed": False,
    }).execute()
    _expire_stale_pending()
    log.info("register init ok")
    return jsonify({"status": "redirect", "auth_url": auth_url, "reg_id": reg_id})


def _burn_registration(reg_id):
    """A failed callback can't be retried (Google codes are single-use): scrub the
    pending key material so it never lingers, and make the row unusable."""
    try:
        db().table("pending_registrations").update(
            {"completed": True, "result_consumed": True, "secret_enc": None, "local_share": ""}
        ).eq("reg_id", reg_id).execute()
    except Exception:
        log.warning("could not scrub failed registration", exc_info=True)


@app.route("/api/google/callback")
def google_callback():
    def fail(code):
        return frontend_redirect("/auth-success", error=code)

    if request.args.get("error"):
        return fail("GOOGLE_DENIED")
    state, code = request.args.get("state", ""), request.args.get("code", "")
    if not state or not code or len(state) > 128:
        return fail("MISSING_STATE")
    stage, loaded = "lookup", False
    try:
        resp = db().table("pending_registrations").select("*").eq("reg_id", state).execute()
        if not resp.data:
            return fail("REGISTRATION_NOT_FOUND")
        reg = resp.data[0]
        if reg.get("completed") or not reg.get("secret_enc"):
            return fail("REGISTRATION_ALREADY_USED")
        loaded = True
        if time.time() - float(reg.get("created_at") or 0) > REGISTRATION_TTL:
            raise ApiError("Registration expired.", 410, "REGISTRATION_EXPIRED")
        username = reg["username"]
        secret = decrypt_at_rest(reg["secret_enc"])

        stage = "token_exchange"
        flow = get_google_flow()
        if reg.get("code_verifier"):
            flow.fetch_token(code=code, code_verifier=reg["code_verifier"])
        else:
            flow.fetch_token(code=code)
        credentials = flow.credentials
        stage = "identity"
        google_sub, _email = verified_google_identity(credentials)
        require_drive_scope(credentials)

        stage = "username_check"
        if username_taken(username):          # raced with another registration
            raise ApiError("That username is not available.", 409, "USERNAME_TAKEN")

        stage = "drive_upload"
        drive_upload_share1(drive_service(credentials), username, secret["s1"])

        stage = "vault_create"
        golden_int = int(secret["k"])
        # vault_accounts.username is the primary key: this insert is the uniqueness lock.
        db().table("vault_accounts").insert({
            "username": username, "key_check": key_check_value(golden_int),
            "google_sub": google_sub, "created_at": time.time(), "updated_at": time.time(),
        }).execute()
        try:
            # Mark the result collectable *before* share2 is written: if share2 fails, the
            # account row is removed and the pending row is scrubbed (no vault row is ever deleted).
            stage = "finalize"
            db().table("pending_registrations").update({"completed": True}).eq("reg_id", state).execute()
            stage = "share2_store"
            db().table("shares").insert({"username": username, "share_data": secret["s2"]}).execute()
        except Exception:
            db().table("vault_accounts").delete().eq("username", username).execute()
            raise
        log.info("registration completed")
        return frontend_redirect("/download-share", reg_status="ok")
    except ApiError as e:
        log.warning("registration failed: stage=%s code=%s", stage, e.code)
        if loaded:
            _burn_registration(state)
        return fail(e.code)
    except Exception as e:
        log.error("registration failed: stage=%s error=%s", stage, type(e).__name__, exc_info=True)
        if loaded:
            _burn_registration(state)
        return fail("REGISTRATION_FAILED")


@app.route("/api/register/result", methods=["POST"])
def register_result():
    """One-time hand-off of the registration result to the browser that started it."""
    data = body()
    reg_id = field(data, "reg_id", max_len=128)
    nonce = field(data, "nonce", max_len=128)
    check_nonce(nonce)
    rate_limit("register_result:ip", client_ip(), 30, 15 * 60)

    resp = db().table("pending_registrations").select("*").eq("reg_id", reg_id).execute()
    reg = resp.data[0] if resp.data else None
    if (not reg or not reg.get("nonce_hash")
            or not hmac.compare_digest(reg["nonce_hash"], sha256_hex(nonce))):
        raise ApiError("Registration result not available.", 404, "RESULT_NOT_FOUND")
    if not reg.get("completed"):
        raise ApiError("Google sign-in not completed yet.", 409, "NOT_COMPLETED")
    if reg.get("result_consumed") or not reg.get("secret_enc"):
        raise ApiError("Registration result was already collected.", 410, "RESULT_CONSUMED")
    if time.time() - float(reg.get("created_at") or 0) > REGISTRATION_RESULT_TTL:
        raise ApiError("Registration result expired.", 410, "RESULT_EXPIRED")

    claimed = (db().table("pending_registrations")
               .update({"result_consumed": True})
               .eq("reg_id", reg_id).eq("result_consumed", False).execute())
    if not claimed.data:
        raise ApiError("Registration result was already collected.", 410, "RESULT_CONSUMED")

    secret = decrypt_at_rest(reg["secret_enc"])
    local_share = reg["local_share"]
    db().table("pending_registrations").update(
        {"secret_enc": None, "local_share": ""}).eq("reg_id", reg_id).execute()
    return jsonify({
        "status": "success",
        "username": reg["username"],
        "local_share": local_share,
        "vault_token": issue_vault_token(reg["username"], int(secret["k"])),
        "expires_in": VAULT_SESSION_TTL,
    })


# =============================================================================
# TOTP SETUP  (requires the share-verified session: password + local share)
# =============================================================================
# Every enrolment (first one, unconfirmed one, or replacement of a LEGACY secret that
# was publicly readable) needs password + local share AND a Google step-up proving
# control of the account that holds share1. A thief with only the password and the
# file can therefore never bind their own authenticator to someone else's vault.
@app.route("/api/totp/setup", methods=["POST"])
def totp_setup():
    data = body()
    session = open_token(field(data, "session_token", max_len=MAX_SECRET_LEN), "share_verified")
    nonce = field(data, "nonce", max_len=128)
    check_nonce(nonce)
    username = session["u"]
    rate_limit("totp_setup:user", username.lower(), 5, 15 * 60)

    row = _totp_row(username)
    if row and row.get("confirmed") is True:
        raise ApiError("An authenticator is already enrolled for this vault.", 409, "TOTP_ALREADY_ENROLLED")
    auth_url, stepup_id = start_stepup(username, "totp_enroll", nonce, {"s3": session["s3"]})
    return jsonify({"status": "redirect", "auth_url": auth_url, "stepup_id": stepup_id})


@app.route("/api/totp/setup/complete", methods=["POST"])
def totp_setup_complete():
    data = body()
    stepup_id = field(data, "stepup_id", max_len=128)
    nonce = field(data, "nonce", max_len=128)
    check_nonce(nonce)
    rate_limit("stepup_result:ip", client_ip(), 30, 15 * 60)
    sess = claim_stepup(stepup_id, nonce, "totp_enroll")
    username = sess["username"]
    payload = decrypt_at_rest(sess["result_enc"])

    row = _totp_row(username)
    if row and row.get("confirmed") is True:
        raise ApiError("An authenticator is already enrolled for this vault.", 409, "TOTP_ALREADY_ENROLLED")
    secret = pyotp.random_base32()
    stored = TOTP_ENC_PREFIX + _data_fernet().encrypt(secret.encode()).decode()
    values = {"secret": stored, "confirmed": False, "last_used_step": None, "created_at": time.time()}
    if row:
        db().table("totp_secrets").update(values).eq("username", username).execute()
    else:
        db().table("totp_secrets").insert({"username": username, **values}).execute()
    bump_session_epoch(username)          # sessions opened under the old factor end here
    uri = pyotp.TOTP(secret).provisioning_uri(name=username, issuer_name="ShamirVault")
    log.info("totp enrolment issued")
    return jsonify({"status": "success", "provisioning_uri": uri, "secret": secret, "username": username,
                    "session_token": seal_token("share_verified", SHARE_SESSION_TTL, u=username,
                                                s3=payload["s3"])})


# =============================================================================
# GOOGLE STEP-UP  (shared by TOTP enrolment and key rotation; uses the recovery
# redirect URI, so no new Google Console configuration is needed)
# =============================================================================
def _scrub_stale_stepups():
    try:
        (db().table("recovery_sessions").update({"payload_enc": None, "result_enc": None, "completed": True})
         .not_.is_("purpose", "null").lt("created_at", time.time() - STEPUP_TTL).execute())
    except Exception:
        log.warning("step-up scrub failed", exc_info=True)


def start_stepup(username, purpose, nonce, payload):
    assert purpose in STEPUP_PURPOSES
    stepup_id = secrets.token_urlsafe(32)
    flow = get_google_flow(recovery=True)
    auth_url, _ = flow.authorization_url(
        access_type="online", prompt="consent select_account",
        state=stepup_id, login_hint=safe_login_hint(username), include_granted_scopes="false")
    db().table("recovery_sessions").insert({
        "recovery_id": stepup_id, "username": username, "purpose": purpose, "created_at": time.time(),
        "oauth_done": False, "totp_done": False, "completed": False,
        "code_verifier": getattr(flow, "code_verifier", None),
        "nonce_hash": sha256_hex(nonce), "attempts": 0,
        "payload_enc": encrypt_at_rest(payload),
    }).execute()
    _scrub_stale_stepups()
    return auth_url, stepup_id


def claim_stepup(stepup_id, nonce, purpose):
    """One-time collection of a finished step-up by the browser that started it."""
    resp = db().table("recovery_sessions").select("*").eq("recovery_id", stepup_id).execute()
    sess = resp.data[0] if resp.data else None
    if (not sess or sess.get("purpose") != purpose or not sess.get("nonce_hash")
            or not hmac.compare_digest(sess["nonce_hash"], sha256_hex(nonce))):
        raise ApiError("Session not found.", 404, "SESSION_NOT_FOUND")
    if sess.get("completed") or not sess.get("result_enc"):
        raise ApiError("This step was already completed. Start again.", 410, "SESSION_USED")
    if time.time() - float(sess.get("created_at") or 0) > STEPUP_TTL:
        raise ApiError("Session expired. Start again.", 410, "SESSION_EXPIRED")
    if not sess.get("oauth_done"):
        raise ApiError("Google sign-in not completed.", 401, "OAUTH_INCOMPLETE")
    claimed = (db().table("recovery_sessions").update({"completed": True})
               .eq("recovery_id", stepup_id).eq("completed", False).execute())
    if not claimed.data:
        raise ApiError("This step was already completed. Start again.", 410, "SESSION_USED")
    db().table("recovery_sessions").update({"result_enc": None, "payload_enc": None}) \
        .eq("recovery_id", stepup_id).execute()
    return sess


def check_google_binding(username, google_sub, credentials, expected_golden):
    """The signed-in Google account must be the one that owns this vault's share1.

    Bound vaults compare the verified Google `sub`. Legacy vaults without a binding
    must prove it: a share1 in that Drive has to reconstruct, with share2, the same
    key the caller already proved (so a stranger's Drive cannot claim the vault).
    """
    acct = ensure_account(username)
    if acct.get("google_sub"):
        if not hmac.compare_digest(acct["google_sub"], google_sub):
            raise ApiError("Wrong Google account for this vault.", 403, "GOOGLE_ACCOUNT_MISMATCH")
        return
    share2 = get_share2(username)
    if not share2:
        raise ApiError("Vault not found.", 404, "ACCOUNT_NOT_FOUND")
    s2 = parse_share(share2)
    for cand in drive_find_share1_candidates(drive_service(credentials), username):
        s1 = parse_share(cand, expected_x=1)
        if s1[0] != s2[0] and recover_secret([s1, s2]) == expected_golden:
            db().table("vault_accounts").update({"google_sub": google_sub, "updated_at": time.time()}) \
                .eq("username", username).is_("google_sub", "null").execute()
            return
    raise ApiError("This Google account does not hold this vault's share.", 403, "GOOGLE_ACCOUNT_MISMATCH")


def _stepup_callback(sess, credentials, google_sub):
    """Runs inside /api/recovery/callback for step-up sessions. Returns the redirect."""
    username, purpose, sid = sess["username"], sess["purpose"], sess["recovery_id"]
    payload = decrypt_at_rest(sess["payload_enc"])
    share2 = get_share2(username)
    if not share2:
        raise ApiError("Vault not found.", 404, "ACCOUNT_NOT_FOUND")

    try:
        if purpose == "totp_enroll":
            golden = recover_secret([parse_share(share2), parse_share(payload["s3"], 3)])
            check_google_binding(username, google_sub, credentials, golden)
            result = {"s3": payload["s3"]}
        else:                               # rotate
            old = int(payload["k_old"])
            check_google_binding(username, google_sub, credentials, old)
            result = rotate_vault_key(username, old, payload, credentials)
    except Exception:
        # Burn the session: never leave the pending key material behind.
        db().table("recovery_sessions").update({"completed": True, "payload_enc": None})             .eq("recovery_id", sid).execute()
        raise

    db().table("recovery_sessions").update({
        "oauth_done": True, "payload_enc": None, "result_enc": encrypt_at_rest(result),
    }).eq("recovery_id", sid).execute()
    return frontend_redirect("/", stepup="totp" if purpose == "totp_enroll" else "rotate", stepup_id=sid)


# =============================================================================
# NORMAL UNLOCK  (local share + password → TOTP → vault token)
# =============================================================================
UNLOCK_FAILED = "Unlock failed. Check your username, password and share file."


@app.route("/api/unlock/verify-share", methods=["POST"])
def unlock_verify_share():
    data = body()
    username = existing_username(data)
    password = field(data, "password", max_len=MAX_PASSWORD_LEN, strip=False)
    local_share = field(data, "local_share", max_len=MAX_SECRET_LEN)
    limit_attempts("unlock_share", username, 30, 10, 300, 15 * 60)

    try:
        share3 = decrypt_local_share(local_share, password)
        parse_share(share3, expected_x=3)
    except Exception:
        raise ApiError(UNLOCK_FAILED, 401, "UNLOCK_FAILED")
    if not get_share2(username):
        raise ApiError(UNLOCK_FAILED, 401, "UNLOCK_FAILED")

    row = _totp_row(username)
    return jsonify({
        "status": "success",
        "message": "Share verified. Enter your authenticator code.",
        "session_token": seal_token("share_verified", SHARE_SESSION_TTL, u=username, s3=share3),
        "totp_enrolled": bool(row and row.get("confirmed") is not False),
        "totp_legacy": bool(row and row.get("confirmed") is None),
    })


@app.route("/api/unlock/complete", methods=["POST"])
def unlock_complete():
    data = body()
    session = open_token(field(data, "session_token", max_len=MAX_SECRET_LEN), "share_verified")
    totp_code = field(data, "totp_code", max_len=16)
    username = session["u"]
    # Only holders of password + local share get here, so per-user limits cannot be
    # used by strangers to lock the owner out. Per-token cap: minting a new token
    # costs a full share verification.
    rate_limit("unlock_totp:jti", session["jti"], 5, 5 * 60)
    rate_limit("unlock_totp:ip", client_ip(), 30, 5 * 60)
    rate_limit("unlock_totp:user", username.lower(), 30, 15 * 60)

    ok, msg = verify_totp(username, totp_code)
    if not ok:
        raise ApiError(msg, 401, "TOTP_INVALID")

    share2 = get_share2(username)
    if not share2:
        raise ApiError(UNLOCK_FAILED, 401, "UNLOCK_FAILED")
    golden_int = recover_secret([parse_share(share2), parse_share(session["s3"], 3)])

    status = assess_key(username, golden_int)
    if status == "mismatch":
        raise ApiError(KEY_MISMATCH_MSG, 409, "KEY_MISMATCH")
    if status == "verified":
        pin_key_check(username, golden_int)
    log.info("unlock completed key_status=%s", status)
    return jsonify({"status": "success", "username": username, "key_status": status,
                    "vault_token": issue_vault_token(username, golden_int),
                    "expires_in": VAULT_SESSION_TTL})


# =============================================================================
# RECOVERY  (Google OAuth → TOTP → re-issue share3 under a user-chosen password)
#
#   This is share RECONSTRUCTION, not key revocation: the golden key, share1 and
#   share2 are unchanged, so the old local file keeps working and recovery can be
#   repeated. See SECURITY.md §Recovery vs revocation.
# =============================================================================
@app.route("/api/recovery/init", methods=["POST"])
def recovery_init():
    data = body()
    username = existing_username(data)
    nonce = field(data, "nonce", max_len=128)
    check_nonce(nonce)
    limit_attempts("recovery_init", username, 10, 5, None, 15 * 60)

    # Deliberately no "user exists" check here (no username enumeration); an
    # unknown user fails later, after Google sign-in.
    recovery_id = secrets.token_urlsafe(32)
    flow = get_google_flow(recovery=True)
    auth_url, _ = flow.authorization_url(
        access_type="online", prompt="consent select_account",
        state=recovery_id, login_hint=safe_login_hint(username), include_granted_scopes="false")
    db().table("recovery_sessions").insert({
        "recovery_id": recovery_id, "username": username, "created_at": time.time(),
        "oauth_done": False, "totp_done": False, "completed": False,
        "code_verifier": getattr(flow, "code_verifier", None),
        "nonce_hash": sha256_hex(nonce), "attempts": 0,
    }).execute()
    return jsonify({"status": "redirect", "auth_url": auth_url, "recovery_id": recovery_id})


@app.route("/api/recovery/callback")
def recovery_callback():
    err_param = {"name": "recovery_error"}

    def fail(code):
        return frontend_redirect("/", **{err_param["name"]: code})

    if request.args.get("error"):
        return fail("GOOGLE_DENIED")
    recovery_id, code = request.args.get("state", ""), request.args.get("code", "")
    if not recovery_id or not code or len(recovery_id) > 128:
        return fail("MISSING_STATE")
    try:
        resp = db().table("recovery_sessions").select("*").eq("recovery_id", recovery_id).execute()
        if not resp.data:
            return fail("SESSION_NOT_FOUND")
        sess = resp.data[0]
        is_stepup = sess.get("purpose") in STEPUP_PURPOSES
        if is_stepup:
            err_param["name"] = "stepup_error"
        if sess.get("completed") or sess.get("oauth_done") or (is_stepup and not sess.get("payload_enc")):
            return fail("SESSION_ALREADY_USED")
        if time.time() - float(sess.get("created_at") or 0) > (STEPUP_TTL if is_stepup else RECOVERY_TTL):
            return fail("SESSION_EXPIRED")
        username = sess["username"]

        flow = get_google_flow(recovery=True)
        if sess.get("code_verifier"):
            flow.fetch_token(code=code, code_verifier=sess["code_verifier"])
        else:
            flow.fetch_token(code=code)
        credentials = flow.credentials
        google_sub, _email = verified_google_identity(credentials)
        require_drive_scope(credentials)
        if is_stepup:
            return _stepup_callback(sess, credentials, google_sub)

        acct = get_account(username)
        if acct and acct.get("google_sub") and not hmac.compare_digest(acct["google_sub"], google_sub):
            log.warning("recovery: google account mismatch")
            return fail("GOOGLE_ACCOUNT_MISMATCH")

        candidates = drive_find_share1_candidates(drive_service(credentials), username)
        if not candidates:
            return fail("SHARE1_NOT_FOUND")

        db().table("recovery_sessions").update({
            "oauth_done": True,
            "share1_enc": encrypt_at_rest({"c": candidates, "sub": google_sub}),
        }).eq("recovery_id", recovery_id).execute()
        return frontend_redirect("/", recovery_totp="1", recovery_id=recovery_id)
    except ApiError as e:
        log.warning("%s callback failed: code=%s", err_param["name"].split("_")[0], e.code)
        _burn_session(recovery_id)
        return fail(e.code)
    except Exception as e:
        log.error("recovery callback failed: error=%s", type(e).__name__, exc_info=True)
        _burn_session(recovery_id)
        return fail("RECOVERY_FAILED")


def _burn_session(sid):
    """Single-use Google code is spent: close the session and drop pending material."""
    try:
        db().table("recovery_sessions").update(
            {"completed": True, "payload_enc": None, "share1_enc": None}
        ).eq("recovery_id", sid).eq("completed", False).execute()
    except Exception:
        log.warning("could not close failed session", exc_info=True)


@app.route("/api/recovery/complete", methods=["POST"])
def recovery_complete():
    data = body()
    recovery_id = field(data, "recovery_id", max_len=128)
    nonce = field(data, "nonce", max_len=128)
    totp_code = field(data, "totp_code", max_len=16)
    new_password = field(data, "new_password", max_len=MAX_PASSWORD_LEN, strip=False)
    check_nonce(nonce)
    check_new_password(new_password)
    rate_limit("recovery_complete:ip", client_ip(), 20, 15 * 60)

    resp = db().table("recovery_sessions").select("*").eq("recovery_id", recovery_id).execute()
    sess = resp.data[0] if resp.data else None
    if (not sess or sess.get("purpose") not in (None, "recovery") or not sess.get("nonce_hash")
            or not hmac.compare_digest(sess["nonce_hash"], sha256_hex(nonce))):
        raise ApiError("Recovery session not found.", 404, "SESSION_NOT_FOUND")
    if sess.get("completed"):
        raise ApiError("Recovery session already used. Start again.", 410, "SESSION_USED")
    if time.time() - float(sess.get("created_at") or 0) > RECOVERY_TTL:
        raise ApiError("Recovery session expired. Start again.", 410, "SESSION_EXPIRED")
    if not sess.get("oauth_done") or not sess.get("share1_enc"):
        raise ApiError("Google sign-in not completed.", 401, "OAUTH_INCOMPLETE")
    attempts = int(sess.get("attempts") or 0) + 1
    db().table("recovery_sessions").update({"attempts": attempts}).eq("recovery_id", recovery_id).execute()
    if attempts > RECOVERY_MAX_ATTEMPTS:
        db().table("recovery_sessions").update({"completed": True, "share1_enc": None}) \
            .eq("recovery_id", recovery_id).execute()
        raise ApiError("Too many attempts. Start recovery again.", 429, "TOO_MANY_ATTEMPTS")

    username = sess["username"]
    rate_limit("recovery_complete:user", username.lower(), 10, 15 * 60)
    ok, msg = verify_totp(username, totp_code)
    if not ok:
        raise ApiError(msg, 401, "TOTP_INVALID")

    share2 = get_share2(username)
    if not share2:
        raise ApiError("Recovery failed for this account.", 404, "ACCOUNT_NOT_FOUND")
    s2 = parse_share(share2)
    blob = decrypt_at_rest(sess["share1_enc"])

    rows = vault_rows(username)
    chosen, chosen_status, saw_mismatch = None, None, False
    for cand in blob["c"]:                      # newest Drive file first
        s1 = parse_share(cand, expected_x=1)
        if s1[0] == s2[0]:
            continue
        g = recover_secret([s1, s2])
        st = assess_key(username, g, rows)
        if st == "verified":
            chosen, chosen_status = (s1, g), st
            break
        if st == "empty" and chosen is None:
            chosen, chosen_status = (s1, g), st
        if st == "mismatch":
            saw_mismatch = True
    if chosen is None:
        db().table("recovery_sessions").update({"completed": True, "share1_enc": None}) \
            .eq("recovery_id", recovery_id).execute()
        if saw_mismatch:
            raise ApiError(KEY_MISMATCH_MSG, 409, "KEY_MISMATCH")
        raise ApiError("Recovery failed for this account.", 422, "NO_VALID_SHARE")

    s1, golden_int = chosen
    share3 = share_at([s1, s2], 3)
    new_local_share = encrypt_share(f"{share3[0]}-{share3[1]}", new_password)
    if chosen_status == "verified":
        pin_key_check(username, golden_int, google_sub=blob.get("sub"))

    db().table("recovery_sessions").update({"totp_done": True, "completed": True, "share1_enc": None}) \
        .eq("recovery_id", recovery_id).execute()
    bump_session_epoch(username)        # recovery signs out every other session
    log.info("recovery completed key_status=%s", chosen_status)
    return jsonify({
        "status": "success",
        "username": username,
        "key_status": chosen_status,
        "new_local_share": new_local_share,
        "vault_token": issue_vault_token(username, golden_int),
        "expires_in": VAULT_SESSION_TTL,
        "message": "Recovery successful. Download your new local share; it uses the password you just chose.",
    })


# =============================================================================
# VAULT OPERATIONS  (Authorization: Bearer <vault token>)
# =============================================================================
@app.route("/api/add_password", methods=["POST"])
@require_vault
def add_password(username, golden_int):
    data = body()
    s_name = field(data, "service_name", max_len=256)
    s_user = field(data, "service_username", required=False, max_len=256)
    s_pass = field(data, "password_to_save", max_len=MAX_PASSWORD_LEN, strip=False)
    rate_limit("vault_write:user", username.lower(), 60, 15 * 60)

    rows = vault_rows(username)
    status = assess_key(username, golden_int, rows)
    if status == "mismatch":
        raise ApiError(KEY_MISMATCH_MSG, 409, "KEY_MISMATCH")
    pin_key_check(username, golden_int)   # first entry defines / confirms the verifier

    f = Fernet(golden_int_to_fernet(golden_int))
    db().table("shares").insert({
        "username": username,
        "service_name": s_name,
        "service_username": s_user,
        "encrypted_password": f.encrypt(s_pass.encode()).decode(),
    }).execute()
    return jsonify({"status": "success", "message": "Password stored!"})


@app.route("/api/get_passwords", methods=["POST"])
@require_vault
def get_passwords(username, golden_int):
    f = Fernet(golden_int_to_fernet(golden_int))
    rows = vault_rows(username)
    result, failed = [], 0
    for row in rows:
        try:
            dec = f.decrypt(row["encrypted_password"].encode()).decode()
            result.append({"id": row.get("id"), "service": row.get("service_name"),
                           "username": row.get("service_username") or "", "password": dec})
        except Exception:
            failed += 1
    if rows and not result:
        raise ApiError(KEY_MISMATCH_MSG, 409, "KEY_MISMATCH")
    return jsonify({"status": "success", "passwords": result, "undecryptable": failed,
                    "empty": not rows})


def entry_id(data):
    v = data.get("id")
    if isinstance(v, bool) or not isinstance(v, int) or not 0 < v < 2**63:
        raise ApiError("id must be a positive integer", 400)
    return v


def own_entry(query, username, eid):
    """Scope a shares query to ONE vault entry of this user: never a share2 row, never another user."""
    return (query.eq("id", eid).eq("username", username)
            .not_.is_("encrypted_password", "null").is_("share_data", "null"))


@app.route("/api/update_password", methods=["POST"])
@require_vault
def update_password(username, golden_int):
    data = body()
    eid = entry_id(data)
    s_name = field(data, "service_name", max_len=256)
    s_user = field(data, "service_username", required=False, max_len=256)
    s_pass = field(data, "password_to_save", max_len=MAX_PASSWORD_LEN, strip=False)
    rate_limit("vault_write:user", username.lower(), 60, 15 * 60)

    rows = own_entry(db().table("shares").select("*"), username, eid).execute().data or []
    if not rows:
        raise ApiError("Entry not found", 404, "ENTRY_NOT_FOUND")
    old_ct = rows[0]["encrypted_password"]
    f = Fernet(golden_int_to_fernet(golden_int))
    try:
        f.decrypt(old_ct.encode())   # the entry must belong to the key this session holds
    except Exception:
        raise ApiError(KEY_MISMATCH_MSG, 409, "KEY_MISMATCH")

    # Compare-and-swap on the old ciphertext: if a key rotation (or another tab) changed the
    # entry since we read it, nothing is written. This can never store old-key ciphertext.
    done = own_entry(db().table("shares").update({
        "service_name": s_name,
        "service_username": s_user,
        "encrypted_password": f.encrypt(s_pass.encode()).decode(),
    }), username, eid).eq("encrypted_password", old_ct).execute().data
    if not done:
        raise ApiError("This entry changed meanwhile. Reload the vault and try again.", 409, "ENTRY_CHANGED")
    return jsonify({"status": "success", "message": "Entry updated."})


@app.route("/api/delete_password", methods=["POST"])
@require_vault
def delete_password(username, _golden_int):
    eid = entry_id(body())
    rate_limit("vault_write:user", username.lower(), 60, 15 * 60)
    # The only delete on `shares` in this codebase: exactly one entry row of the token's user.
    # A delete racing a key rotation makes sv_rotate_vault refuse (SV_ENTRIES_CHANGED); nothing is lost.
    gone = own_entry(db().table("shares").delete(), username, eid).execute().data
    if not gone:
        raise ApiError("Entry not found", 404, "ENTRY_NOT_FOUND")
    return jsonify({"status": "success", "message": "Entry deleted."})


@app.route("/api/session/revoke-all", methods=["POST"])
@require_vault
def session_revoke_all(username, _golden_int):
    """Sign out everywhere: every vault token issued so far stops working."""
    bump_session_epoch(username)
    return jsonify({"status": "success", "message": "All sessions were signed out."})


# =============================================================================
# MASTER-KEY ROTATION  (= revocation of compromised shares)
#
#   New golden key, new share1/2/3, every entry re-encrypted, new key verifier,
#   all sessions revoked. Old shares (Drive file, old local file, old share2
#   copies) reconstruct only the OLD key, which no longer decrypts anything stored.
#   Authorization: vault token + fresh TOTP + Google step-up + new password.
#   Write order: new share1 to Drive first, then ONE database transaction
#   (sv_rotate_vault). A crash in between leaves the old key fully working and
#   recovery still finds the old share1 (candidates are verified by key_check).
# =============================================================================
@app.route("/api/rotate/init", methods=["POST"])
@require_vault
def rotate_init(username, golden_int):
    data = body()
    totp_code = field(data, "totp_code", max_len=16)
    new_password = field(data, "new_password", max_len=MAX_PASSWORD_LEN, strip=False)
    nonce = field(data, "nonce", max_len=128)
    check_nonce(nonce)
    check_new_password(new_password)
    rate_limit("rotate:user", username.lower(), 5, 60 * 60)

    ok, msg = verify_totp(username, totp_code)
    if not ok:
        raise ApiError(msg, 401, "TOTP_INVALID")
    status = assess_key(username, golden_int)
    if status == "mismatch":
        raise ApiError(KEY_MISMATCH_MSG, 409, "KEY_MISMATCH")
    pin_key_check(username, golden_int)      # rotation needs a stored verifier to compare against

    new_golden = random.SystemRandom().randint(1, PRIME - 1)
    n1, n2, n3 = [f"{x}-{y}" for x, y in make_random_shares(new_golden, 2, 3)]
    payload = {"k_old": str(golden_int), "k_new": str(new_golden), "s1": n1, "s2": n2,
               "ls": encrypt_share(n3, new_password)}
    auth_url, stepup_id = start_stepup(username, "rotate", nonce, payload)
    return jsonify({"status": "redirect", "auth_url": auth_url, "stepup_id": stepup_id})


class RotationConflict(ApiError):
    pass


def rotate_vault_key(username, old_golden, payload, credentials):
    new_golden = int(payload["k_new"])
    f_old = Fernet(golden_int_to_fernet(old_golden))
    f_new = Fernet(golden_int_to_fernet(new_golden))
    entries = []
    for r in vault_rows(username):
        try:
            plain = f_old.decrypt(r["encrypted_password"].encode())
        except Exception:
            raise RotationConflict("An entry cannot be decrypted with the current key.", 409, "ROTATION_CONFLICT")
        entries.append({
            "id": r["id"],
            "old_encrypted_password": r["encrypted_password"],
            "encrypted_password": f_new.encrypt(plain).decode(),
        })

    drive_upload_share1(drive_service(credentials), username, payload["s1"])   # 1. Drive first
    try:                                                                         # 2. one DB transaction
        res = db().rpc("sv_rotate_vault", {
            "p_username": username,
            "p_old_check": key_check_value(old_golden),
            "p_new_check": key_check_value(new_golden),
            "p_new_share2": payload["s2"],
            "p_entries": entries,
        }).execute()
    except Exception:
        log.exception("rotation transaction refused")
        raise RotationConflict("The vault changed during rotation; nothing was changed. Try again.",
                               409, "ROTATION_CONFLICT")
    epoch = res.data[0] if isinstance(res.data, list) else res.data
    log.info("vault key rotated entries=%d", len(entries))
    return {"ls": payload["ls"], "k": str(new_golden), "e": int(epoch)}


@app.route("/api/rotate/result", methods=["POST"])
def rotate_result():
    data = body()
    stepup_id = field(data, "stepup_id", max_len=128)
    nonce = field(data, "nonce", max_len=128)
    check_nonce(nonce)
    rate_limit("stepup_result:ip", client_ip(), 30, 15 * 60)
    sess = claim_stepup(stepup_id, nonce, "rotate")
    result = decrypt_at_rest(sess["result_enc"])
    username = sess["username"]
    return jsonify({
        "status": "success", "username": username,
        "new_local_share": result["ls"],
        "vault_token": issue_vault_token(username, int(result["k"])),
        "expires_in": VAULT_SESSION_TTL,
        "message": "Vault key rotated. Download your new local share now: the old file no longer works.",
    })


# =============================================================================
# Retired endpoints (were unauthenticated or leaked secrets) — explicit 410
# =============================================================================
_RETIRED = {
    "/api/login": "Legacy unlock without TOTP was removed. Use the normal unlock flow.",
    "/api/register/complete": "Removed: it disclosed the golden key. Use /api/register/result.",
    "/api/totp/verify": "Removed: unauthenticated TOTP oracle.",
    "/api/recovery/upload-new-share1": "Removed: recovery no longer rotates share1.",
    "/api/check_credentials": "Removed: username enumeration.",
    "/api/debug_google_creds": "Removed.",
    "/api/test-callback": "Removed.",
    "/api/login/google": "Removed.",
    "/api/login/google/callback": "Removed.",
}


def _retired_view(msg):
    def view():
        return jsonify({"status": "error", "code": "GONE", "message": msg}), 410
    return view


for _path, _msg in _RETIRED.items():
    app.add_url_rule(_path, endpoint="retired" + _path.replace("/", "_"),
                     view_func=_retired_view(_msg), methods=["GET", "POST"])


# =============================================================================
# Local entry point (Vercel imports `app` via api/index.py)
# =============================================================================
if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8080))
    app.run(debug=False, host="127.0.0.1", port=port)
