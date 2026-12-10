"""Vercel Python Function entrypoint.

Every /api/* request (and /healthz) is rewritten here by vercel.json. Vercel's
Python runtime serves the WSGI `app` object exported by this module. The Flask
application itself lives in backend/app.py so the same code runs locally
(`python backend/app.py`) and under gunicorn.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "backend"))

from app import app  # noqa: E402,F401  (re-exported for the Vercel runtime)


# Vercel's Python runtime serves requests with http.server and writes an access line
# (full request URL) to stderr itself, outside the logging module. Redact the OAuth
# query parameters (single-use `code`, `state`, ids) from that line too.
import http.server  # noqa: E402

from app import _RedactQueryFilter  # noqa: E402

_orig_log_message = http.server.BaseHTTPRequestHandler.log_message


def _redacted_log_message(self, format, *args):  # noqa: A002 (stdlib signature)
    pat = _RedactQueryFilter._pat
    args = tuple(pat.sub(r"\1<redacted>", a) if isinstance(a, str) else a for a in args)
    return _orig_log_message(self, format, *args)


http.server.BaseHTTPRequestHandler.log_message = _redacted_log_message
