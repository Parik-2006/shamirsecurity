"""Deployment configuration: Vercel layout, pinned deps, no Render dependencies."""
import json
import os
import re
import subprocess
import sys

from conftest import REPO


def read(rel):
    with open(os.path.join(REPO, rel), encoding="utf-8") as fh:
        return fh.read()


def test_python_version_pinned_to_312():
    assert read(".python-version").strip() == "3.12"


def test_requirements_pinned_and_identical():
    def pins(rel):
        return [l.strip() for l in read(rel).splitlines() if l.strip() and not l.startswith("#")]
    root, backend = pins("requirements.txt"), pins("backend/requirements.txt")
    assert root == backend
    assert all(re.fullmatch(r"[A-Za-z0-9_.-]+==[0-9][\w.]*", p) for p in root), root


def test_vercel_config_routes_api_to_python_and_spa_fallback():
    cfg = json.loads(read("vercel.json"))
    assert cfg["outputDirectory"] == "frontend/dist"
    rw = {r["source"]: r["destination"] for r in cfg["rewrites"]}
    assert rw["/api/:path*"] == "/api/index" and rw["/healthz"] == "/api/index"
    assert cfg["rewrites"][-1]["destination"] == "/index.html"
    assert cfg["functions"]["api/index.py"]["maxDuration"] <= 60
    assert "env" not in cfg and "build" not in cfg      # no secrets in vercel.json


def test_vercel_entrypoint_exports_flask_app():
    code = ("import sys,runpy; g=runpy.run_path(sys.argv[1]); "
            "from flask import Flask; assert isinstance(g['app'], Flask); print('ok')")
    out = subprocess.run([sys.executable, "-c", code, os.path.join(REPO, "api", "index.py")],
                         capture_output=True, text=True, env={**os.environ})
    assert out.stdout.strip() == "ok", out.stderr


def test_no_render_urls_in_active_application_code():
    roots = [os.path.join(REPO, "frontend", "src"), os.path.join(REPO, "backend")]
    files = [os.path.join(REPO, "frontend", "vite.config.js"), os.path.join(REPO, "vercel.json")]
    for root in roots:
        for dp, dn, fns in os.walk(root):
            dn[:] = [d for d in dn if d not in (".venv", "node_modules", "__pycache__", "dist", "tests")]
            files += [os.path.join(dp, f) for f in fns if f.endswith((".py", ".js", ".jsx", ".json", ".example"))]
    hits = [f for f in files if "onrender.com" in open(f, encoding="utf-8", errors="ignore").read()]
    assert hits == []


def test_frontend_uses_single_api_config():
    for dp, _dn, fns in os.walk(os.path.join(REPO, "frontend", "src")):
        for fn in fns:
            if fn.endswith((".js", ".jsx")) and fn != "config.js":
                src = open(os.path.join(dp, fn), encoding="utf-8").read()
                assert not re.search(r"const API_URL\s*=\s*['\"]https?://", src), fn
                assert not re.search(r"fetch\(\s*[`'\"]https?://", src), fn
    assert "import.meta.env.VITE_API_URL" in read("frontend/src/config.js")


def test_logo_preserved():
    """The original logo is kept untracked in the working copy; the web assets are derived
    from it. Wherever it exists it must be byte-identical (absent in CI clones)."""
    import hashlib
    import pytest
    path = os.path.join(REPO, "LOGO.png")
    if not os.path.exists(path):
        pytest.skip("LOGO.png is untracked (not in clean clones)")
    with open(path, "rb") as fh:
        assert hashlib.sha256(fh.read()).hexdigest() == "fe08e658d9fcdb11aef36d0e5e338cf3100297c04750f23ce56b60710091a21a"  # pragma: allowlist secret (public file checksum)
