"""Tests for Render API-only deployment mode (EXECUTION_ENABLED=false),
health checks, URL normalization, startup/migration enforcement, and
execution-enabled local parity.
"""
import subprocess
import sys

import pytest

from app import start as app_start
from app.core.config import (cookie_samesite, normalize_database_url,
                             validate_cookie_config)
from app.database.connection import SessionLocal
from app.models import ExecutionJob, Submission
from app.services import execution_service


def test_health_execution_enabled_checks_worker_and_db(raw_client, monkeypatch):
    monkeypatch.setenv("EXECUTION_ENABLED", "true")
    monkeypatch.setattr(execution_service, "worker_health", lambda: "ok")
    r = raw_client.get("/api/health")
    assert r.status_code == 200
    assert r.json() == {
        "status": "ok",
        "service": "backend",
        "version": "2.0.0",
        "database": "ok",
        "execution_enabled": True,
        "worker": "ok",
    }

    monkeypatch.setattr(execution_service, "worker_health", lambda: "unreachable")
    r_down = raw_client.get("/api/health")
    assert r_down.status_code == 503
    assert r_down.json()["status"] == "degraded"
    assert r_down.json()["worker"] == "unreachable"
    assert r_down.json()["database"] == "ok"


def test_health_execution_disabled_skips_worker_and_reports_db(raw_client, monkeypatch):
    monkeypatch.setenv("EXECUTION_ENABLED", "false")
    monkeypatch.delenv("EXECUTION_WORKER_UDS", raising=False)
    monkeypatch.setenv("EXECUTION_WORKER_URL", "http://127.0.0.1:1")

    def boom(*_args, **_kwargs):
        raise AssertionError("worker must not be contacted when EXECUTION_ENABLED=false")

    monkeypatch.setattr(execution_service.httpx, "Client", boom)
    r = raw_client.get("/api/health")
    assert r.status_code == 200
    assert r.json() == {
        "status": "ok",
        "service": "backend",
        "version": "2.0.0",
        "database": "ok",
        "execution_enabled": False,
        "worker": "disabled",
    }


def test_health_reports_503_when_database_fails(raw_client, monkeypatch):
    from app.database.connection import get_db
    from app.main import app

    monkeypatch.setenv("EXECUTION_ENABLED", "false")

    class BrokenSession:
        def execute(self, *_args, **_kwargs):
            raise RuntimeError("db unavailable")

    def broken_db():
        yield BrokenSession()

    app.dependency_overrides[get_db] = broken_db
    try:
        r = raw_client.get("/api/health")
        assert r.status_code == 503
        body = r.json()
        assert body["status"] == "degraded"
        assert body["database"] == "error"
        assert body["worker"] == "disabled"
    finally:
        app.dependency_overrides.pop(get_db, None)


def test_execution_and_submission_disabled_preserve_auth_and_return_503(
    raw_client, client, workspace_id, monkeypatch
):
    monkeypatch.setenv("EXECUTION_ENABLED", "false")

    def boom(*_args, **_kwargs):
        raise AssertionError("worker must not be called when EXECUTION_ENABLED=false")

    monkeypatch.setattr(execution_service, "call_worker", boom)
    monkeypatch.setattr(execution_service.httpx, "Client", boom)

    # Unauthenticated requests still get 401 before execution check.
    raw_client_unauth = type(raw_client)(raw_client.app)
    for method_path, payload in (
        ("/api/execution/run", {"workspace_id": workspace_id["task-1"]}),
        ("/api/execution/test", {"workspace_id": workspace_id["task-1"]}),
        ("/api/submissions", {"workspace_id": workspace_id["task-1"]}),
    ):
        assert raw_client_unauth.post(method_path, json=payload).status_code == 401

    # Unknown / unauthorized workspace still gets 404 before 503.
    assert client.post("/api/execution/run", json={"workspace_id": 999999}).status_code == 404
    assert client.post("/api/submissions", json={"workspace_id": 999999}).status_code == 404

    wid = workspace_id["task-1"]
    for path in ("/api/execution/run", "/api/execution/test", "/api/submissions"):
        r = client.post(path, json={"workspace_id": wid})
        assert r.status_code == 503, (path, r.status_code, r.text)
        assert "EXECUTION_ENABLED=false" in r.json()["detail"]

    # No fake execution jobs or submissions recorded.
    db = SessionLocal()
    try:
        assert db.query(ExecutionJob).count() == 0
        assert db.query(Submission).count() == 0
    finally:
        db.close()

    # Non-execution workspace/task endpoints continue working normally.
    assert client.get("/api/tasks").status_code == 200
    assert client.get(f"/api/workspaces/{wid}").status_code == 200


def test_execution_enabled_local_mode_still_works(client, workspace_id, monkeypatch):
    monkeypatch.setenv("EXECUTION_ENABLED", "true")
    monkeypatch.setattr(
        execution_service,
        "call_worker",
        lambda payload: {
            "status": "completed",
            "stdout": "local worker ok\n",
            "stderr": "",
            "exit_code": 0,
            "duration_ms": 15,
            "test_results": None,
        },
    )
    wid = workspace_id["task-1"]
    r = client.post("/api/execution/run", json={"workspace_id": wid})
    assert r.status_code == 200
    assert r.json()["stdout"] == "local worker ok\n"


def test_normalize_database_url_formats():
    assert normalize_database_url("postgres://u:p@h:5432/db") == "postgresql+psycopg://u:p@h:5432/db"
    assert normalize_database_url("postgresql://u:p@h:5432/db") == "postgresql+psycopg://u:p@h:5432/db"
    assert (
        normalize_database_url("postgresql+psycopg://u:p@h:5432/db")
        == "postgresql+psycopg://u:p@h:5432/db"
    )
    assert normalize_database_url("sqlite:///./data/codelab.db") == "sqlite:///./data/codelab.db"


def test_cookie_samesite_validation(monkeypatch):
    monkeypatch.setenv("COOKIE_SAMESITE", "none")
    monkeypatch.setenv("COOKIE_SECURE", "false")
    with pytest.raises(RuntimeError, match="COOKIE_SECURE=true"):
        validate_cookie_config()

    monkeypatch.setenv("COOKIE_SECURE", "true")
    validate_cookie_config()
    assert cookie_samesite() == "none"

    monkeypatch.setenv("COOKIE_SAMESITE", "invalid")
    with pytest.raises(RuntimeError, match="Unsupported COOKIE_SAMESITE"):
        cookie_samesite()


def test_start_entrypoint_port_and_migrations(monkeypatch):
    monkeypatch.delenv("PORT", raising=False)
    monkeypatch.delenv("RUN_MIGRATIONS", raising=False)
    assert app_start.resolve_port() == 8000
    assert app_start.should_run_migrations() is False

    monkeypatch.setenv("PORT", "10000")
    monkeypatch.setenv("RUN_MIGRATIONS", "true")
    assert app_start.resolve_port() == 10000
    assert app_start.should_run_migrations() is True

    monkeypatch.setenv("PORT", "not-a-port")
    with pytest.raises(RuntimeError, match="Invalid PORT"):
        app_start.resolve_port()

    # Migrations must fail loudly if alembic exits non-zero (never silently skip).
    monkeypatch.setenv("PORT", "10000")
    calls = []

    def fake_run(cmd, check=False):
        calls.append((cmd, check))
        raise subprocess.CalledProcessError(1, cmd)

    monkeypatch.setattr(app_start.subprocess, "run", fake_run)
    with pytest.raises(subprocess.CalledProcessError):
        app_start.main()
    assert calls == [([sys.executable, "-m", "alembic", "upgrade", "head"], True)]
