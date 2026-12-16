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


def test_vercel_functions_run_next_to_the_database():
    # Both Supabase projects are in ap-south-1. From Vercel's default region (iad1) the
    # Supabase edge answered 526 on 2026-12-16, so every request failed closed; bom1 works.
    # Exactly one region: the Hobby plan allows one, and more would add cost.
    cfg = json.loads(read("vercel.json"))
    assert cfg["regions"] == ["bom1"]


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
    """The production-ready logo assets are tracked; optional originals stay untracked."""
    import hashlib
    expected = {
        "LOGO.png": "197ffb534d6aa0f4485434a4ec2336062fd8ff65fdd38c701b95600a852fd937",  # pragma: allowlist secret (public file checksum)
        "logo2.png": "792bb3668f00b0f9a18160a27fdeb65aedbc77ca3dfa7172b9246877b8c6b8d9",  # pragma: allowlist secret (public file checksum)
    }
    web_assets = (
        "frontend/public/brand/logo-480.webp",
        "frontend/public/brand/logo-960.webp",
        "frontend/public/brand/emblem-128.webp",
        "frontend/public/favicon.ico",
    )
    assert all(os.path.isfile(os.path.join(REPO, path)) for path in web_assets)
    present = [n for n in expected if os.path.exists(os.path.join(REPO, n))]
    for name in present:
        with open(os.path.join(REPO, name), "rb") as fh:
            assert hashlib.sha256(fh.read()).hexdigest() == expected[name], name
