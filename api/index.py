"""Vercel Python Function entrypoint.

Every /api/* request (and /healthz) is rewritten here by vercel.json. Vercel's
Python runtime serves the WSGI `app` object exported by this module. The Flask
application itself lives in backend/app.py so the same code runs locally
(`python backend/app.py`) and under gunicorn.
"""
import os
import sys
from http.server import BaseHTTPRequestHandler

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "backend"))

from app import _RedactQueryFilter, app  # noqa: E402,F401  (app is re-exported for the Vercel runtime)

# Vercel's runtime writes its own access log, outside `logging`, with the full callback URL.
# Keep Google's one-time `code` and our `state` out of it.
_log_message = BaseHTTPRequestHandler.log_message


def _redacted_log_message(self, format, *args):
    _log_message(self, "%s", _RedactQueryFilter._pat.sub(r"\1<redacted>", format % args))


BaseHTTPRequestHandler.log_message = _redacted_log_message
