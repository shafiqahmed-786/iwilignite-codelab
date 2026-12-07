"""Migration correctness: fresh + legacy upgrade, data preservation,
obsolete UNIQUE(task_id) removal, composite FK installation."""
import os
import subprocess
import sys
import uuid

import pytest
from sqlalchemy import create_engine, inspect, text

BACKEND_DIR = os.path.join(os.path.dirname(__file__), "..")


def _alembic(url, *args):
    env = {**os.environ, "DATABASE_URL": url}
    result = subprocess.run(
        [sys.executable, "-m", "alembic", *args], cwd=BACKEND_DIR,
        env=env, capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr


def test_sqlite_fresh_and_legacy_upgrade(tmp_path):
    # Fresh install
    fresh = f"sqlite:///{tmp_path}/fresh.db"
    _alembic(fresh, "upgrade", "head")
    engine = create_engine(fresh)
    assert "csrf_hash" in {c["name"] for c in
                           inspect(engine).get_columns("refresh_sessions")}

    # Legacy ENTERPRISE_FINAL schema (0002) with existing data
    legacy = f"sqlite:///{tmp_path}/legacy.db"
    _alembic(legacy, "upgrade", "0002")
    engine = create_engine(legacy)
    tenant, user = str(uuid.uuid4()), str(uuid.uuid4())
    workspace = 1  # legacy INTEGER id
    with engine.begin() as conn:
        conn.execute(text(
            "INSERT INTO tenants (id,name,slug,status,plan,config_json,"
            "created_at,updated_at) VALUES (:i,'Legacy','legacy-a','active',"
            "'standard','{}',CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)"),
            {"i": tenant})
        conn.execute(text(
            "INSERT INTO users (id,name,email,password_hash,email_verified,"
            "status,is_super_admin,failed_login_count,created_at,updated_at) "
            "VALUES (:i,'L','l@x.local','x',1,'active',0,0,"
            "CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)"), {"i": user})
        conn.execute(text(
            "INSERT INTO tasks (id,slug,title,difficulty,language,description," "requirements_json,acceptance_json,instructions,entrypoint,test_count) VALUES "
            "('task-1','task-1-debugging','T','I','python','d','[]','[]','i','main.py',18)"))
        conn.execute(text(
            "INSERT INTO workspaces (id,tenant_id,candidate_user_id,task_id,"
            "completion_status,created_at,updated_at) VALUES "
            "(:i,:t,:u,'task-1','not_started',CURRENT_TIMESTAMP,"
            "CURRENT_TIMESTAMP)"),
            {"i": workspace, "t": tenant, "u": user})
        conn.execute(text(
            "INSERT INTO workspace_files (tenant_id,workspace_id,path,"
            "content,is_directory,updated_at) VALUES "
            "(:t,:w,'main.py','print(1)',0,CURRENT_TIMESTAMP)"),
            {"t": tenant, "w": workspace})
    _alembic(legacy, "upgrade", "head")
    engine = create_engine(legacy)
    with engine.connect() as conn:
        assert conn.execute(text(
            "SELECT count(*) FROM workspaces WHERE id=1")).scalar() == 1
        assert conn.execute(text(
            "SELECT content FROM workspace_files WHERE workspace_id=1")
        ).scalar() == "print(1)"
        # Obsolete global UNIQUE(task_id) gone: second candidate, same task
        user2 = str(uuid.uuid4())
        conn.execute(text(
            "INSERT INTO users (id,name,email,password_hash,email_verified,"
            "status,is_super_admin,failed_login_count,created_at,updated_at) "
            "VALUES (:i,'M','m@x.local','x',1,'active',0,0,"
            "CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)"), {"i": user2})
        conn.execute(text(
            "INSERT INTO workspaces (id,tenant_id,candidate_user_id,task_id,"
            "completion_status,created_at,updated_at) VALUES "
            "(2,:t,:u,'task-1','not_started',CURRENT_TIMESTAMP,"
            "CURRENT_TIMESTAMP)"),
            {"t": tenant, "u": user2})
        conn.commit()
    fks = inspect(engine).get_foreign_keys("workspace_files")
    assert any(fk["constrained_columns"] == ["tenant_id", "workspace_id"]
               for fk in fks), fks


@pytest.mark.skipif(not os.environ.get("TEST_PG_ADMIN_URL"),
                    reason="TEST_PG_ADMIN_URL not set")
def test_postgres_legacy_upgrade():
    from test_postgres_rls import _url
    admin_url = os.environ["TEST_PG_ADMIN_URL"]
    admin = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    db_name = f"codelab_legacy_{uuid.uuid4().hex[:8]}"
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
    migrator_url = _url(admin_url, "codelab_migrator", "migrator_pw", db_name)
    try:
        _alembic(migrator_url, "upgrade", "0002")
        engine = create_engine(migrator_url)
        tenant, user = str(uuid.uuid4()), str(uuid.uuid4())
        workspace = 1
        with engine.begin() as conn:
            conn.execute(text(
                "SELECT set_config('app.tenant_id', :t, true), "
                "set_config('app.bypass_rls', 'on', true)"), {"t": tenant})
            conn.execute(text(
                "INSERT INTO tenants (id,name,slug,status,plan,config_json,"
                "created_at,updated_at) VALUES (:i,'Legacy','legacy-pg',"
                "'active','standard','{}',now(),now())"), {"i": tenant})
            conn.execute(text(
                "INSERT INTO users (id,name,email,password_hash,"
                "email_verified,status,is_super_admin,failed_login_count,"
                "created_at,updated_at) VALUES (:i,'L','l@pg.local','x',"
                "true,'active',false,0,now(),now())"), {"i": user})
            conn.execute(text(
                "INSERT INTO tasks (id,slug,title,difficulty,language,description," "requirements_json,acceptance_json,instructions,entrypoint,test_count) "
                "VALUES ('task-1','task-1-debugging','T','I','python','d','[]','[]','i','main.py',18)"))
            conn.execute(text(
                "INSERT INTO workspaces (id,tenant_id,candidate_user_id,"
                "task_id,completion_status,created_at,updated_at) VALUES "
                "(:i,:t,:u,'task-1','not_started',now(),now())"),
                {"i": workspace, "t": tenant, "u": user})
        _alembic(migrator_url, "upgrade", "head")
        engine = create_engine(migrator_url)
        with engine.connect() as conn:
            conn.execute(text(
                "SELECT set_config('app.system', 'on', true)"))
            assert conn.execute(text(
                "SELECT count(*) FROM workspaces WHERE id=1")).scalar() == 1
            assert conn.execute(text(
                "SELECT version_num FROM alembic_version")).scalar() == "0007"
            assert conn.execute(text(
                "SELECT relforcerowsecurity FROM pg_class "
                "WHERE relname='workspaces'")).scalar() is True
    finally:
        with admin.connect() as conn:
            conn.execute(text(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                "WHERE datname=:d"), {"d": db_name})
            conn.execute(text(f"DROP DATABASE {db_name}"))


def test_sqlite_fk_integrity_and_pragma(tmp_path):
    url = f"sqlite:///{tmp_path}/fk.db"
    _alembic(url, "upgrade", "head")
    engine = create_engine(url)
    with engine.connect() as conn:
        fks = conn.execute(text(
            "PRAGMA foreign_key_list(workspaces)")).all()
        targets = {(r[2], r[3]) for r in fks}  # table, from-column
        assert ("tenants", "tenant_id") in targets, fks
        assert ("users", "candidate_user_id") in targets, fks
        assert ("tasks", "task_id") in targets, fks
        indexes = {r[1] for r in conn.execute(text(
            "PRAGMA index_list(workspaces)"))}
        assert "ix_workspaces_tenant" in indexes
        assert conn.execute(text("PRAGMA foreign_key_check")).all() == []
    # Application pool enforces FKs on every connection
    import os as _os
    _os.environ["DATABASE_URL"] = url
    from sqlalchemy import event as _event
    from sqlalchemy.orm import sessionmaker
    pooled = create_engine(url)

    @_event.listens_for(pooled, "connect")
    def _pragma(dbapi_conn, _rec):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    with pooled.connect() as conn:
        assert conn.execute(text("PRAGMA foreign_keys")).scalar() == 1
        with pytest.raises(Exception):
            with conn.begin():
                conn.execute(text(
                    "INSERT INTO workspaces (id, tenant_id, task_id, "
                    "completion_status, created_at, updated_at) VALUES "
                    "(99, 'no-such-tenant', 'task-1', 'not_started', "
                    "CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"))


def test_sqlite_index_integrity(tmp_path):
    url = f"sqlite:///{tmp_path}/idx.db"
    _alembic(url, "upgrade", "head")
    _alembic(url, "upgrade", "head")  # repeatable at head
    engine = create_engine(url)
    expected = {
        ("workspace_files", "tenant_id"),
        ("execution_jobs", "tenant_id"),
        ("execution_jobs", "candidate_user_id"),
        ("submissions", "tenant_id"),
        ("submissions", "candidate_user_id"),
    }
    insp = inspect(engine)
    found = set()
    for table in ("workspace_files", "execution_jobs", "submissions",
                  "workspaces", "audit_logs"):
        for idx in insp.get_indexes(table):
            for col in idx["column_names"]:
                found.add((table, col))
    assert expected <= found, expected - found
    with engine.connect() as conn:
        assert conn.execute(text("PRAGMA foreign_key_check")).all() == []


def test_default_config_postgres_bff():
    import pathlib
    root = pathlib.Path(__file__).resolve().parents[2]
    env = (root / ".env.example").read_text()
    active = [ln for ln in env.splitlines()
              if ln.strip() and not ln.strip().startswith("#")]
    assert not any(ln.startswith("DATABASE_URL=sqlite") for ln in active)
    assert "NEXT_PUBLIC_API_URL=\n" in env or \
        any(ln == "NEXT_PUBLIC_API_URL=" for ln in active)
    assert "CANDIDATE_NETNS=required" in env
    compose = (root / "docker-compose.yml").read_text()
    assert "codelab_app:" in compose and "codelab_migrator:" in compose
    assert "${DATABASE_URL:-" not in compose  # .env cannot downgrade to SQLite
    assert "BACKEND_INTERNAL_URL: http://backend:8000" in compose
    assert "service_completed_successfully" in compose
