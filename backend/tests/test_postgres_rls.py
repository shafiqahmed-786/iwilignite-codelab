"""Real PostgreSQL RLS acceptance suite (not mocked, not SQLite).

Requires TEST_PG_ADMIN_URL (superuser/migrator-capable connection to a
throwaway cluster), e.g. from docker compose postgres or pgserver.
Creates separate migrator + runtime roles, migrates as migrator, runs
the backend as the runtime role (no superuser/BYPASSRLS/table owner),
then proves two-tenant isolation at API and SQL level.
"""
import os
import subprocess
import sys
import time
import uuid

import httpx
import pytest
from sqlalchemy import create_engine, text

ADMIN_URL = os.environ.get("TEST_PG_ADMIN_URL", "")
pytestmark = pytest.mark.skipif(
    not ADMIN_URL,
    reason="TEST_PG_ADMIN_URL not set (real PostgreSQL required)")

BACKEND_DIR = os.path.join(os.path.dirname(__file__), "..")
PASSWORD = "TestPassword123"


def _url(base, user, password, db):
    # base like postgresql+psycopg://postgres@/postgres?host=/tmp/pg
    from urllib.parse import urlparse, parse_qs
    parsed = urlparse(base)
    query = parsed.query
    return (f"postgresql+psycopg://{user}:{password}@/{db}"
            + (f"?{query}" if query else ""))


@pytest.fixture(scope="module")
def pg_stack():
    suffix = uuid.uuid4().hex[:8]
    db_name = f"codelab_test_{suffix}"
    admin = create_engine(ADMIN_URL, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        for role, pw in (("codelab_migrator", "migrator_pw"),
                         ("codelab_app", "app_pw")):
            exists = conn.execute(text(
                "SELECT 1 FROM pg_roles WHERE rolname=:r"),
                {"r": role}).scalar()
            if not exists:
                conn.execute(text(
                    f"CREATE ROLE {role} LOGIN PASSWORD '{pw}' "
                    "NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE"))
        conn.execute(text(f"CREATE DATABASE {db_name} OWNER codelab_migrator"))
    migrator_url = _url(ADMIN_URL, "codelab_migrator", "migrator_pw", db_name)
    app_url = _url(ADMIN_URL, "codelab_app", "app_pw", db_name)
    env = {**os.environ, "DATABASE_URL": migrator_url}
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"],
                   cwd=BACKEND_DIR, env=env, check=True,
                   capture_output=True, text=True)
    # Backend as runtime role + worker
    worker = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--host",
         "127.0.0.1", "--port", "18001"],
        cwd=os.path.join(BACKEND_DIR, "..", "execution-worker"),
        env={**os.environ, "WORKER_TOKEN": "pg-test-token"},
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    backend = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--host",
         "127.0.0.1", "--port", "18000"],
        cwd=BACKEND_DIR,
        env={**os.environ, "DATABASE_URL": app_url,
             "EXECUTION_WORKER_URL": "http://127.0.0.1:18001",
             "WORKER_TOKEN": "pg-test-token", "EXPOSE_DEV_TOKENS": "true",
             "JWT_SECRET": "pg-test-secret-at-least-32-bytes-long",
             "ARGON2_TIME_COST": "1", "ARGON2_MEMORY_COST": "8192",
             "ARGON2_PARALLELISM": "1"},
        stdout=open("/tmp/pg-backend.log", "w"),
        stderr=subprocess.STDOUT)
    base = "http://127.0.0.1:18000"
    for _ in range(60):
        try:
            if httpx.get(base + "/api/health", timeout=2, trust_env=False).status_code == 200:
                break
        except Exception:
            time.sleep(0.5)
    else:
        raise RuntimeError("backend did not start")
    yield {"base": base, "app_url": app_url, "migrator_url": migrator_url,
           "db_name": db_name}
    backend.terminate()
    worker.terminate()
    with admin.connect() as conn:
        conn.execute(text(
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
            "WHERE datname=:d"), {"d": db_name})
        conn.execute(text(f"DROP DATABASE {db_name}"))


def _register(c, base, name, email):
    r = c.post(base + "/api/auth/register",
               json={"name": name, "email": email, "password": PASSWORD})
    assert r.status_code == 201, r.text
    token = r.json().get("verification_token")
    if token:
        assert c.post(base + "/api/auth/verify-email",
                      json={"token": token}).status_code == 200
    r = c.post(base + "/api/auth/login",
               json={"email": email, "password": PASSWORD})
    assert r.status_code == 200, r.text
    return r.json()


def _h(login, tenant_id=None):
    headers = {"Authorization": f"Bearer {login['access_token']}"}
    if tenant_id:
        headers["X-Tenant-Id"] = tenant_id
    return headers


def _tenant(c, base, slug, admin_email, cand_email):
    admin = _register(c, base, "Admin", admin_email)
    tenant = c.post(base + "/api/tenants", json={"name": slug, "slug": slug},
                    headers=_h(admin)).json()
    cand = _register(c, base, "Cand", cand_email)
    invite = c.post(base + f"/api/tenants/{tenant['id']}/invitations",
                    json={"email": cand_email, "role": "candidate"},
                    headers=_h(admin, tenant["id"])).json()
    assert c.post(base + "/api/invitations/accept",
                  json={"token": invite["invitation_token"]},
                  headers=_h(cand)).status_code == 200
    assessment = c.post(base + "/api/assessments", json={"task_id": "task-1"},
                        headers=_h(admin, tenant["id"])).json()
    assignment = c.post(
        base + f"/api/assessments/{assessment['id']}/assign",
        json={"email": cand_email},
        headers=_h(admin, tenant["id"])).json()
    return tenant, admin, cand, assessment, assignment


def test_two_tenant_end_to_end_and_rls(pg_stack):
    base = pg_stack["base"]
    with httpx.Client(timeout=60, trust_env=False) as c:
        ta, admin_a, cand_a, assess_a, assign_a = _tenant(
            c, base, "tenant-a", "admin@a.local", "cand@a.local")
        tb, admin_b, cand_b, assess_b, assign_b = _tenant(
            c, base, "tenant-b", "admin@b.local", "cand@b.local")
        # Same task template, separate workspaces
        assert assign_a["workspace_id"] != assign_b["workspace_id"]
        # Each candidate edits, runs, submits
        subs = {}
        for tenant, cand, assign in ((ta, cand_a, assign_a),
                                     (tb, cand_b, assign_b)):
            h = _h(cand, tenant["id"])
            wid = assign["workspace_id"]
            assert c.put(base + f"/api/workspaces/{wid}/files",
                         json={"path": "notes.txt", "content": tenant["slug"]},
                         headers=h).status_code == 200
            job = c.post(base + "/api/execution/run",
                         json={"workspace_id": wid}, headers=h).json()
            assert job["status"] == "completed"
            sub = c.post(base + "/api/submissions",
                         json={"workspace_id": wid}, headers=h).json()
            assert sub["total"] == 18
            subs[tenant["slug"]] = (job, sub)
        # Cross-tenant API denial
        ha = _h(admin_a, ta["id"])
        assert c.get(base + f"/api/workspaces/{assign_b['workspace_id']}",
                     headers=ha).status_code == 404
        assert c.get(base + f"/api/submissions/{subs['tenant-b'][1]['id']}",
                     headers=ha).status_code == 404
        assert c.get(base + f"/api/execution/{subs['tenant-b'][0]['id']}",
                     headers=ha).status_code == 404
        assert c.get(base + f"/api/tenants/{tb['id']}/members",
                     headers=_h(admin_a, tb["id"])).status_code == 403
        # Membership discovery: own only
        me = c.get(base + "/api/auth/me", headers=_h(cand_a)).json()
        assert [m["tenant_slug"] for m in me["memberships"]] == ["tenant-a"]
        # Audit: denied attempt recorded in target tenant, visible to B admin
        events_b = c.get(base + "/api/audit",
                         headers=_h(admin_b, tb["id"])).json()["events"]
        assert any(e["action"] == "authz.tenant_access_denied"
                   for e in events_b)
        events_a = c.get(base + "/api/audit", headers=ha).json()["events"]
        assert all(e["tenant_id"] == ta["id"] for e in events_a)

    # Direct SQL RLS as runtime role
    engine = create_engine(pg_stack["app_url"])
    with engine.connect() as conn:
        # No context: tenant tables invisible
        assert conn.execute(text("SELECT count(*) FROM workspaces")).scalar() == 0
        assert conn.execute(text("SELECT count(*) FROM tenant_memberships")).scalar() == 0
        conn.rollback()
        # Tenant A context: only A rows; update B row affects 0
        with conn.begin():
            conn.execute(text("SELECT set_config('app.tenant_id', :t, true), "
                              "set_config('app.user_id', :u, true)"),
                         {"t": ta["id"], "u": admin_a["user"]["id"]})
            assert conn.execute(text(
                "SELECT count(*) FROM workspaces")).scalar() == 1
            updated = conn.execute(text(
                "UPDATE workspaces SET completion_status='completed' "
                "WHERE id=:id"), {"id": assign_b["workspace_id"]}).rowcount
            assert updated == 0
            # Insert mismatched tenant rejected by RLS
            with pytest.raises(Exception):
                with conn.begin_nested():
                    conn.execute(text(
                        "INSERT INTO assessments (id, tenant_id, task_id, "
                        "title, description, enabled, created_at, updated_at) "
                        "VALUES (gen_random_uuid(), :t, 'task-1', 'x', '', "
                        "true, now(), now())"), {"t": tb["id"]})
            # Cross-tenant FK reference rejected
            with pytest.raises(Exception):
                with conn.begin_nested():
                    conn.execute(text(
                        "INSERT INTO workspace_files (tenant_id, workspace_id, "
                        "path, content, is_directory, updated_at) VALUES "
                        "(:t, :w, 'evil.py', '', false, now())"),
                        {"t": ta["id"], "w": assign_b["workspace_id"]})
            # Audit append-only for runtime role
            with pytest.raises(Exception):
                with conn.begin_nested():
                    conn.execute(text(
                        "UPDATE audit_logs SET action='tampered'"))
            with pytest.raises(Exception):
                with conn.begin_nested():
                    conn.execute(text("DELETE FROM audit_logs"))
        # Context cleared after commit (transaction-local)
        assert conn.execute(text(
            "SELECT current_setting('app.tenant_id', true)")).scalar() in ("", None)
        conn.rollback()


def test_catalog_rls_roles_constraints(pg_stack):
    engine = create_engine(pg_stack["migrator_url"])
    with engine.connect() as conn:
        rows = conn.execute(text(
            "SELECT relname, relrowsecurity, relforcerowsecurity "
            "FROM pg_class WHERE relname IN ('users','tenants',"
            "'tenant_memberships','assessments','assignments','workspaces',"
            "'workspace_files','execution_jobs','submissions','audit_logs',"
            "'refresh_sessions','auth_tokens')")).all()
        assert len(rows) == 12
        assert all(r[1] and r[2] for r in rows), rows
        role = conn.execute(text(
            "SELECT rolsuper, rolbypassrls FROM pg_roles "
            "WHERE rolname='codelab_app'")).first()
        assert role == (False, False)
        owner = conn.execute(text(
            "SELECT tableowner FROM pg_tables WHERE tablename='workspaces'"
        )).scalar()
        assert owner != "codelab_app"
        fks = {r[0] for r in conn.execute(text(
            "SELECT conname FROM pg_constraint WHERE contype='f'"))}
        assert {"fk_assignments_assessment_tenant",
                "fk_workspaces_assignment_tenant",
                "fk_workspace_files_workspace_tenant",
                "fk_execution_jobs_workspace_tenant",
                "fk_submissions_workspace_tenant"} <= fks
        uniques = {r[0] for r in conn.execute(text(
            "SELECT conname FROM pg_constraint WHERE contype='u'"))}
        assert "workspaces_task_id_key" not in uniques
        policies = conn.execute(text(
            "SELECT count(*) FROM pg_policies")).scalar()
        assert policies >= 20


def test_security_definer_hardening(pg_stack):
    engine = create_engine(pg_stack["app_url"])
    with engine.connect() as conn:
        # Function search_path hardened + owner is migrator, not app/super
        rows = conn.execute(text(
            "SELECT p.proname, p.proconfig, r.rolname FROM pg_proc p "
            "JOIN pg_roles r ON r.oid = p.proowner "
            "WHERE p.pronamespace = 'public'::regnamespace "
            "AND p.prosecdef")).all()
        assert len(rows) >= 7, rows
        for name, config, owner in rows:
            assert owner == "codelab_migrator", (name, owner)
            assert any("search_path=pg_catalog, public, pg_temp" in c
                       for c in (config or [])), (name, config)
        conn.rollback()
        # Temporary table shadowing cannot redirect definer function
        with conn.begin():
            conn.execute(text(
                "CREATE TEMP TABLE users (id text, email text)"))
            conn.execute(text(
                "INSERT INTO pg_temp.users VALUES ('evil-id', 'victim@x.local')"))
            result = conn.execute(text(
                "SELECT app_find_user_by_email('victim@x.local')")).scalar()
            assert result != "evil-id"
        # Runtime cannot alter functions or create trusted objects
        with pytest.raises(Exception):
            with conn.begin():
                conn.execute(text(
                    "ALTER FUNCTION app_append_audit(text,text,text,text,"
                    "text,text,text,jsonb) SET search_path = pg_temp"))
        with pytest.raises(Exception):
            with conn.begin():
                conn.execute(text("CREATE TABLE public.evil (id int)"))
        # Audit forgery: no context (missing app.system) -> rejected
        with pytest.raises(Exception):
            with conn.begin():
                conn.execute(text(
                    "SELECT app_append_audit(NULL, 'someone', 'auth.login',"
                    "'user','x','success','c','{}'::jsonb)"))
        # Mismatched tenant rejected; denial pathway allowed + fixed action
        with conn.begin():
            conn.execute(text(
                "SELECT set_config('app.user_id', 'actor-1', true), "
                "set_config('app.tenant_id', 'tenant-a', true)"))
            with pytest.raises(Exception):
                with conn.begin_nested():
                    conn.execute(text(
                        "SELECT app_append_audit('tenant-b', 'actor-1',"
                        "'x','t','r','success','c','{}'::jsonb)"))
            with pytest.raises(Exception):
                with conn.begin_nested():
                    conn.execute(text(
                        "SELECT app_append_audit('tenant-a', 'other-actor',"
                        "'x','t','r','success','c','{}'::jsonb)"))
            conn.execute(text(
                "SELECT app_append_denial_audit('tenant-b', 'tenant',"
                "'tenant-b', 'corr-1')"))
            # Own-tenant audit allowed
            conn.execute(text(
                "SELECT app_append_audit('tenant-a', 'actor-1', 'test.event',"
                "'t','r','success','c','{}'::jsonb)"))


def test_denial_audit_validation(pg_stack):
    engine = create_engine(pg_stack["app_url"])
    with engine.connect() as conn:
        # Unknown tenant: no event inserted, returns false
        with conn.begin():
            conn.execute(text(
                "SELECT set_config('app.user_id', 'actor-x', true)"))
            inserted = conn.execute(text(
                "SELECT app_append_denial_audit('no-such-tenant', 'tenant',"
                "'no-such-tenant', 'c1')")).scalar()
            assert inserted is False
            # Oversized input rejected
            with pytest.raises(Exception):
                with conn.begin_nested():
                    conn.execute(text(
                        "SELECT app_append_denial_audit('t', 'tenant',"
                        ":rid, 'c')"), {"rid": "x" * 500})
        conn.rollback()


def test_denial_rate_limit_concurrent(pg_stack):
    """100 concurrent denial requests as runtime role: <=60 events."""
    import threading
    # Need a real tenant to target: create via API as another user
    import httpx as _httpx
    base = pg_stack["base"]
    with _httpx.Client(timeout=30, trust_env=False) as c:
        reg = _register(c, base, "Owner", "owner-r31@example.com")
        h = {"Authorization": f"Bearer {reg['access_token']}"}
        tenant = c.post(base + "/api/tenants", headers=h, json={
            "name": "Target", "slug": "target-r31"}).json()
    target = tenant["id"]
    results = []

    def attempt():
        engine = create_engine(pg_stack["app_url"])
        with engine.connect() as conn:
            with conn.begin():
                conn.execute(text(
                    "SELECT set_config('app.user_id','flood-actor',true)"))
                results.append(conn.execute(text(
                    "SELECT app_append_denial_audit(:t,'tenant',:t,'c')"),
                    {"t": target}).scalar())
        engine.dispose()

    threads = [threading.Thread(target=attempt) for _ in range(100)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(results) == 100, len(results)
    assert sum(1 for r in results if r) == 60, results.count(True)
    assert sum(1 for r in results if r is False) == 40
    # Persisted state via privileged inspection (migrator)
    insp = create_engine(pg_stack["migrator_url"])
    with insp.connect() as conn:
        conn.execute(text("SELECT set_config('app.system','on',false)"))
        events = conn.execute(text(
            "SELECT count(*) FROM audit_logs WHERE actor_user_id="
            "'flood-actor' AND action='authz.tenant_access_denied'"
        )).scalar()
        assert events == 60, events
        counter = conn.execute(text(
            "SELECT event_count FROM denial_rate_counters "
            "WHERE actor_user_id='flood-actor'")).scalar()
        assert counter == 100, counter  # attempts counted, events capped
    # Runtime role cannot CRUD counter table
    engine = create_engine(pg_stack["app_url"])
    for stmt in ("SELECT * FROM denial_rate_counters",
                 "INSERT INTO denial_rate_counters VALUES ('x',now(),1)",
                 "UPDATE denial_rate_counters SET event_count=0",
                 "DELETE FROM denial_rate_counters"):
        with engine.connect() as conn:
            with pytest.raises(Exception):
                with conn.begin():
                    conn.execute(text(stmt))


def test_denial_utc_bucket_timezone_independent(pg_stack):
    """Actual function, one txn (fixed now()), 3 session timezones."""
    import httpx as _httpx
    base = pg_stack["base"]
    with _httpx.Client(timeout=30, trust_env=False) as c:
        reg = _register(c, base, "TzOwner", "tz-owner@example.com")
        h = {"Authorization": f"Bearer {reg['access_token']}"}
        tenant = c.post(base + "/api/tenants", headers=h, json={
            "name": "TzTarget", "slug": "tz-target"}).json()
    target = tenant["id"]
    engine = create_engine(pg_stack["app_url"])  # runtime role
    with engine.connect() as conn:
        with conn.begin():
            conn.execute(text(
                "SELECT set_config('app.user_id','tz-actor',true)"))
            txn_ts = conn.execute(text(
                "SELECT transaction_timestamp()")).scalar()
            for i, tz in enumerate(
                    ("UTC", "Asia/Kolkata", "America/Los_Angeles")):
                conn.execute(text(f"SET LOCAL TimeZone = '{tz}'"))
                ok = conn.execute(text(
                    "SELECT app_append_denial_audit(:t,'tenant',:t,:corr)"),
                    {"t": target, "corr": f"tz-{i}"}).scalar()
                assert ok is True
    insp = create_engine(pg_stack["migrator_url"])
    with insp.connect() as conn:
        conn.execute(text("SELECT set_config('app.system','on',false)"))
        events = conn.execute(text(
            "SELECT count(*) FROM audit_logs WHERE actor_user_id='tz-actor'"
        )).scalar()
        assert events == 3, events
        rows = conn.execute(text(
            "SELECT window_start, event_count FROM denial_rate_counters "
            "WHERE actor_user_id='tz-actor'")).all()
        assert len(rows) == 1 and rows[0][1] == 3, rows
        expected = conn.execute(text(
            "SELECT date_trunc('hour', :ts AT TIME ZONE 'UTC') "
            "AT TIME ZONE 'UTC'"), {"ts": txn_ts}).scalar()
        assert rows[0][0] == expected, (rows, expected)
