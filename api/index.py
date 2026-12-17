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

# Vercel's runtime writes its own access log to stdout, outside `logging`, with the full callback URL.
# It overrides log_message but inherits log_request, so Google's one-time `code` and our `state`
# are taken out there.
def _log_request(self, code="-", size="-"):
    line = _RedactQueryFilter._pat.sub(r"\1<redacted>", self.requestline)
    self.log_message('"%s" %s %s', line, str(getattr(code, "value", code)), str(size))


BaseHTTPRequestHandler.log_request = _log_request
