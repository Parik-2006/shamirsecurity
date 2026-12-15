"""Run the real migration files against a throwaway local Postgres (pgserver).

Each file is sent as ONE string, the way the Supabase SQL editor runs it. The database
starts from db/test/supabase_stub.sql (the pre-fix, vulnerable state). Nothing here
touches a network or any real project. Skipped when pgserver is not installed
(pip install -r requirements-dev.txt).
"""
import os
import re

import pytest

pgserver = pytest.importorskip("pgserver")
psycopg = pytest.importorskip("psycopg")

from conftest import REPO  # noqa: E402

MIG = os.path.join(REPO, "db", "migrations")
STUB = os.path.join(REPO, "db", "test", "supabase_stub.sql")
APP_TABLES = ["shares", "pending_registrations", "totp_secrets", "recovery_sessions",
              "vault_accounts", "sv_rate_limits"]
LEGACY_TABLES = APP_TABLES[:4]
FUNCS = {"sv_rate_limit_hit": "text, integer, integer",
         "sv_rotate_vault": "text, text, text, text, jsonb"}


def sql(name):
    with open(os.path.join(MIG, name), encoding="utf-8") as fh:
        return fh.read()


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    srv = pgserver.get_server(str(tmp_path_factory.mktemp("pgdata")), cleanup_mode="stop")
    yield srv
    srv.cleanup()


@pytest.fixture
def conn(server, request):
    name = "t_" + re.sub(r"\W", "_", request.node.name)[:50].lower()
    with psycopg.connect(server.get_uri(), autocommit=True) as admin:
        admin.execute(f'DROP DATABASE IF EXISTS "{name}"')
        admin.execute(f'CREATE DATABASE "{name}"')
    c = psycopg.connect(server.get_uri(name), autocommit=True)
    run(c, open(STUB, encoding="utf-8").read())
    yield c
    c.close()


def run(c, text):
    c.execute(text)


def as_role(c, role, stmt, params=None):
    """Execute stmt as an API role; return None on success or the SQLSTATE on failure."""
    try:
        with c.transaction():
            c.execute(f"SET LOCAL ROLE {role}")
            cur = c.execute(stmt, params)
            return cur.fetchall() if cur.description else None
    except psycopg.Error as e:
        return e.sqlstate or "error"


def denied(result):
    return isinstance(result, str)


def apply_all(c):
    for f in ("001_additive.sql", "002_rls_lockdown.sql", "002b_storage_lockdown.sql"):
        run(c, sql(f))


def assert_locked(c):
    for role in ("anon", "authenticated"):
        for t in APP_TABLES:
            assert denied(as_role(c, role, f"SELECT * FROM public.{t} LIMIT 1")), (role, t)
            assert denied(as_role(c, role, f"DELETE FROM public.{t}")), (role, t)
        assert denied(as_role(c, role, "INSERT INTO public.shares (username, share_data) VALUES ('x', '1-1')"))
        assert denied(as_role(c, role, "UPDATE public.totp_secrets SET secret = 'x'"))
        for fn, sig in FUNCS.items():
            ok = c.execute(f"SELECT has_function_privilege('{role}', 'public.{fn}({sig})', 'EXECUTE')").fetchone()[0]
            assert ok is False, (role, fn)
        assert denied(as_role(c, role, "SELECT public.sv_rate_limit_hit('b', 60, 5)"))
    for t in LEGACY_TABLES:
        assert c.execute(f"SELECT relrowsecurity FROM pg_class WHERE oid = 'public.{t}'::regclass").fetchone()[0]
    n = c.execute("SELECT count(*) FROM pg_policies WHERE schemaname='public' AND tablename = ANY(%s)",
                  (APP_TABLES,)).fetchone()[0]
    assert n == 0
    assert c.execute("SELECT public FROM storage.buckets WHERE id='vault_shares'").fetchone()[0] is False
    assert c.execute("SELECT count(*) FROM pg_policies WHERE schemaname='storage'").fetchone()[0] == 0


def assert_service_role_works(c):
    assert as_role(c, "service_role", "INSERT INTO public.shares (username, share_data) VALUES ('svc', '2-5')") is None
    assert as_role(c, "service_role", "SELECT count(*) FROM public.shares")[0][0] >= 1
    assert as_role(c, "service_role", "SELECT public.sv_rate_limit_hit('svc-b', 60, 5)") == [(True,)]
    for t in APP_TABLES:
        assert not denied(as_role(c, "service_role", f"SELECT * FROM public.{t} LIMIT 1")), t


# --------------------------------------------------------------------------- tests
def test_stub_reproduces_the_live_vulnerability(conn):
    run(conn, "INSERT INTO public.shares (username, share_data) VALUES ('victim', '2-123')")
    assert as_role(conn, "anon", "SELECT share_data FROM public.shares") == [("2-123",)]


def test_001_adds_columns_to_the_production_shaped_tables_and_drops_the_bogus_default(conn):
    run(conn, sql("001_additive.sql"))
    d = conn.execute("SELECT column_default FROM information_schema.columns WHERE table_name='pending_registrations' "
                     "AND column_name='code_verifier'").fetchone()[0]
    assert d is None
    # the patched backend's inserts work against the production column set
    assert as_role(conn, "service_role", """INSERT INTO public.pending_registrations
        (reg_id, username, share1, golden_key, local_share, secret_enc, nonce_hash, code_verifier, created_at,
         completed, result_consumed) VALUES ('r1', 'u', '', '', 'ls', 'enc', 'h', NULL, 1, false, false)""") is None
    assert as_role(conn, "service_role", """INSERT INTO public.recovery_sessions
        (recovery_id, username, purpose, payload_enc, nonce_hash, attempts) VALUES ('s1', 'u', 'rotate', 'p', 'h', 0)""") is None


def test_001_002_002b_lock_out_api_roles_and_keep_service_role(conn):
    run(conn, "INSERT INTO public.shares (username, share_data) VALUES ('victim', '2-123')")
    apply_all(conn)
    assert_locked(conn)
    assert_service_role_works(conn)
    assert conn.execute("SELECT count(*) FROM public.shares WHERE username='victim'").fetchone()[0] == 1  # no data loss


def test_migrations_are_idempotent_and_order_independent(conn):
    for f in ("002_rls_lockdown.sql", "002b_storage_lockdown.sql", "001_additive.sql",
              "001_additive.sql", "002_rls_lockdown.sql", "002b_storage_lockdown.sql"):
        run(conn, sql(f))
    assert_locked(conn)
    assert_service_role_works(conn)


def test_rate_limit_function_counts_and_resets(conn):
    apply_all(conn)
    hits = [as_role(conn, "service_role", "SELECT public.sv_rate_limit_hit('b1', 60, 2)")[0][0] for _ in range(3)]
    assert hits == [True, True, False]
    run(conn, "UPDATE public.sv_rate_limits SET window_start = window_start - 120 WHERE bucket = 'b1'")
    assert as_role(conn, "service_role", "SELECT public.sv_rate_limit_hit('b1', 60, 2)")[0][0] is True


def _seed_vault(c):
    run(c, """INSERT INTO public.vault_accounts (username, key_check) VALUES ('v1', 'old-check');
              INSERT INTO public.shares (username, share_data) VALUES ('v1', '2-old');
              INSERT INTO public.shares (username, service_name, encrypted_password) VALUES ('v1', 'a', 'c-a'), ('v1', 'b', 'c-b');""")
    return [r[0] for r in c.execute("SELECT id FROM public.shares WHERE username='v1' AND encrypted_password IS NOT NULL ORDER BY id")]


def _state(c):
    return (c.execute("SELECT key_check, session_epoch FROM public.vault_accounts WHERE username='v1'").fetchone(),
            c.execute("SELECT share_data, encrypted_password FROM public.shares WHERE username='v1' ORDER BY id").fetchall())


def test_rotation_rpc_is_all_or_nothing(conn):
    import json
    apply_all(conn)
    ids = _seed_vault(conn)
    before = _state(conn)
    call = "SELECT public.sv_rotate_vault('v1', %s, 'new-check', '2-new', %s::jsonb)"
    good = json.dumps([{"id": ids[0], "old_encrypted_password": "c-a", "encrypted_password": "n-a"},
                       {"id": ids[1], "old_encrypted_password": "c-b", "encrypted_password": "n-b"}])
    # wrong old key verifier
    assert denied(as_role(conn, "service_role", call, ("not-the-check", good)))
    # entry set changed (one missing / duplicated)
    short = json.dumps([{"id": ids[0], "old_encrypted_password": "c-a", "encrypted_password": "n-a"}])
    dup = json.dumps([{"id": ids[0], "old_encrypted_password": "c-a", "encrypted_password": "n-a"},
                      {"id": ids[0], "old_encrypted_password": "c-a", "encrypted_password": "n-a"}])
    assert denied(as_role(conn, "service_role", call, ("old-check", short)))
    assert denied(as_role(conn, "service_role", call, ("old-check", dup)))
    assert _state(conn) == before                                   # every refusal changed nothing
    conn.execute("UPDATE public.shares SET encrypted_password='c-edited' WHERE id=%s", (ids[0],))  # pragma: allowlist secret
    edited = json.dumps([{"id": ids[0], "old_encrypted_password": "c-a", "encrypted_password": "n-a"},
                         {"id": ids[1], "old_encrypted_password": "c-b", "encrypted_password": "n-b"}])
    before_edited = _state(conn)
    assert denied(as_role(conn, "service_role", call, ("old-check", edited)))  # stale edit cannot be overwritten
    assert _state(conn) == before_edited
    conn.execute("UPDATE public.shares SET encrypted_password='c-a' WHERE id=%s", (ids[0],))  # pragma: allowlist secret
    # API roles may not call it at all
    assert denied(as_role(conn, "anon", call, ("old-check", good)))
    # success: everything switches together and the epoch is bumped
    assert as_role(conn, "service_role", call, ("old-check", good)) == [(1,)]
    (kc, epoch), rows = _state(conn)
    assert (kc, epoch) == ("new-check", 1)
    assert rows == [("2-new", None), (None, "n-a"), (None, "n-b")]


def test_failure_inside_a_migration_commits_nothing(conn):
    broken = sql("001_additive.sql").replace("COMMIT;", "SELECT 1/0;\nCOMMIT;", 1)
    with pytest.raises(psycopg.Error):
        run(conn, broken)
    run(conn, "ROLLBACK")
    assert conn.execute("SELECT to_regclass('public.vault_accounts')").fetchone()[0] is None
    cols = [r[0] for r in conn.execute("SELECT column_name FROM information_schema.columns "
                                       "WHERE table_name='totp_secrets'")]
    assert "confirmed" not in cols


def test_rollbacks_restore_previous_state_and_are_rerunnable(conn):
    apply_all(conn)
    run(conn, sql("002_rls_lockdown_rollback.sql"))
    run(conn, sql("002_rls_lockdown_rollback.sql"))                 # re-runnable
    run(conn, "INSERT INTO public.shares (username, share_data) VALUES ('victim', '2-9')")
    assert as_role(conn, "anon", "SELECT count(*) FROM public.shares")[0][0] >= 1   # exposure is back (emergency only)
    run(conn, sql("002_rls_lockdown.sql"))
    run(conn, sql("001_additive_rollback.sql"))
    run(conn, sql("001_additive_rollback.sql"))
    assert conn.execute("SELECT to_regclass('public.vault_accounts')").fetchone()[0] is None
    assert conn.execute("SELECT count(*) FROM pg_proc WHERE proname LIKE 'sv\\_%'").fetchone()[0] == 0
    cols = [r[0] for r in conn.execute("SELECT column_name FROM information_schema.columns "
                                       "WHERE table_name='recovery_sessions'")]
    assert not {"purpose", "payload_enc", "result_enc", "share1_enc"} & set(cols)
    assert "share1_temp" in cols                                     # legacy column untouched


def test_003_refuses_without_preconditions(conn):
    today_file = sql("003_legacy_secret_cleanup.sql")
    with pytest.raises(psycopg.Error, match="today"):               # date placeholder not filled in
        run(conn, today_file)
    run(conn, "ROLLBACK")
    dated = today_file.replace("'YYYY-MM-DD', true", "to_char(now() AT TIME ZONE 'UTC', 'YYYY-MM-DD'), true", 1)
    with pytest.raises(psycopg.Error, match="001"):                  # 001 not applied
        run(conn, dated)
    run(conn, "ROLLBACK")
    run(conn, sql("001_additive.sql"))
    with pytest.raises(psycopg.Error, match="policies|anon|RLS"):    # 002 not applied
        run(conn, dated)
    run(conn, "ROLLBACK")


def test_003_cleans_plaintext_and_keeps_vault_data(conn):
    apply_all(conn)
    old = "EXTRACT(EPOCH FROM NOW()) - 200000"
    run(conn, f"""
        INSERT INTO public.shares (username, share_data, golden_key, local_share) VALUES ('u1', '2-1', '123', 'blob');
        INSERT INTO public.shares (username, service_name, encrypted_password) VALUES ('u1', 's', 'c');
        INSERT INTO public.pending_registrations (reg_id, username, golden_key, share1, local_share, created_at)
             VALUES ('old', 'u1', '123', '1-1', 'blob', {old}),
                    ('new', 'u2', '456', '1-2', 'blob', EXTRACT(EPOCH FROM NOW()));
        INSERT INTO public.recovery_sessions (recovery_id, username, share1_temp) VALUES ('r', 'u1', '1-1');""")
    dated = sql("003_legacy_secret_cleanup.sql").replace(
        "'YYYY-MM-DD', true", "to_char(now() AT TIME ZONE 'UTC', 'YYYY-MM-DD'), true", 1)
    with pytest.raises(psycopg.Error, match="key_check"):            # audit backfill missing
        run(conn, dated)
    run(conn, "ROLLBACK")
    run(conn, "INSERT INTO public.vault_accounts (username, key_check) VALUES ('u1', 'kc')")
    run(conn, dated)
    assert conn.execute("SELECT reg_id, golden_key, share1 FROM public.pending_registrations").fetchall() == [("new", "", "")]
    assert conn.execute("SELECT share1_temp FROM public.recovery_sessions").fetchall() == [(None,)]
    assert conn.execute("SELECT count(*) FROM public.shares WHERE username='u1'").fetchone()[0] == 2
    assert conn.execute("SELECT count(*) FROM public.shares WHERE golden_key IS NOT NULL "
                        "OR local_share IS NOT NULL").fetchone()[0] == 0
    assert conn.execute("SELECT share_data FROM public.shares WHERE share_data IS NOT NULL").fetchall() == [("2-1",)]


# --------------------------------------------------------------------------- 000 exposure check
def _query(label_end):
    text = sql("000_readonly_exposure_check.sql")
    blocks = re.findall(r"(select jsonb_pretty\((?:(?!select jsonb_pretty\().)*?" + re.escape(label_end) + ")",
                        text, re.S)
    assert len(blocks) == 1, label_end
    return blocks[0]


def query_a(c):
    import json
    return json.loads(c.execute(_query("as exposure_report;")).fetchone()[0])


def exposure_findings(rep):
    """The 'EXPOSED if any of these is true' checklist from docs/CONTAINMENT.md, in code."""
    app = {"shares", "pending_registrations", "totp_secrets", "recovery_sessions"}
    pol = rep["policies"] or []
    return {
        "rls_off_and_anon_select": [t["table"] for t in rep["tables"] or []
                                    if not t["rls_enabled"] and t["anon_select"]],
        "permissive_policy": sorted({p["table"] for p in pol if p["schema"] == "public" and p["table"] in app
                                     and set(p["roles"]) & {"anon", "public", "authenticated"}
                                     and "true" in (p["using"], p["check"])}),
        "storage_open": [b["bucket"] for b in rep["buckets"] or [] if b["public"]]
                        + [p["policy"] for p in pol if p["schema"] == "storage" and "anon" in p["roles"]],
        "anon_sv_functions": [f for f in rep["anon_executable_functions"] or [] if f.startswith("sv_")],
    }


def test_000_flags_the_vulnerable_state_and_clears_after_containment(conn):
    before = exposure_findings(query_a(conn))
    # Exactly what production's Query A showed on 2026-12-10:
    assert before["rls_off_and_anon_select"] == ["pending_registrations", "shares"]
    assert before["permissive_policy"] == ["pending_registrations", "recovery_sessions", "shares", "totp_secrets"]
    assert "vault_shares" in before["storage_open"] and len(before["storage_open"]) == 1 + 7
    run(conn, sql("001_additive.sql"))
    mid = exposure_findings(query_a(conn))
    assert mid["anon_sv_functions"] == [] and mid["permissive_policy"]          # 001 alone contains nothing
    run(conn, sql("002_rls_lockdown.sql"))
    run(conn, sql("002b_storage_lockdown.sql"))
    after = query_a(conn)
    assert all(v == [] for v in exposure_findings(after).values()), exposure_findings(after)
    assert all(not t["anon_select"] and not t["authenticated_select"] for t in after["tables"])


def test_000_counts_query_runs_on_any_legacy_column_set(conn):
    import json
    run(conn, """INSERT INTO public.pending_registrations (reg_id, username, golden_key, share1) VALUES ('r', 'u', '1', '1-1');
                 INSERT INTO public.shares (username, share_data) VALUES ('u', '2-1');""")
    counts = json.loads(conn.execute(_query("as legacy_data_counts;")).fetchone()[0])
    assert counts["pending_rows_with_golden_key"] == 1 and counts["vault_users"] == 1
    assert counts["shares_id_is_identity"] == "YES" and counts["shares_rows_with_golden_key"] == 0
    run(conn, "ALTER TABLE public.pending_registrations DROP COLUMN golden_key; "
              "ALTER TABLE public.recovery_sessions DROP COLUMN share1_temp")
    counts = json.loads(conn.execute(_query("as legacy_data_counts;")).fetchone()[0])
    assert counts["pending_rows_with_golden_key"] == 0 and counts["recovery_rows_with_share1"] == 0


def test_staging_bootstrap_then_migrations_gives_a_locked_working_schema(server):
    """db/staging/staging_bootstrap.sql on a Supabase-like empty database (roles and
    storage exist, no app tables), followed by 001 / 002 / 002b."""
    name = "t_staging_bootstrap"
    with psycopg.connect(server.get_uri(), autocommit=True) as admin:
        admin.execute(f'DROP DATABASE IF EXISTS "{name}"')
        admin.execute(f'CREATE DATABASE "{name}"')
    with psycopg.connect(server.get_uri(name), autocommit=True) as c:
        stub = open(STUB, encoding="utf-8").read()
        run(c, stub[:stub.index("-- Legacy tables")])          # roles, default privileges, storage only
        run(c, open(os.path.join(REPO, "db", "staging", "staging_bootstrap.sql"), encoding="utf-8").read())
        assert c.execute("SELECT count(*) FROM pg_policies WHERE schemaname='public'").fetchone()[0] == 0
        apply_all(c)
        assert_locked(c)
        assert_service_role_works(c)
