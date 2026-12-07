import os
import sys
import tempfile

# Configure a throwaway DB BEFORE importing the app.
_tmp = tempfile.mkdtemp(prefix="codelab-backend-test-")
os.environ["DATABASE_URL"] = "sqlite:///" + os.path.join(_tmp, "test.db")
os.environ.setdefault("WORKER_TOKEN", "test-worker-token")
os.environ["EXPOSE_DEV_TOKENS"] = "true"
os.environ["JWT_SECRET"] = "test-jwt-secret-at-least-32-bytes-long"
os.environ["ARGON2_TIME_COST"] = "1"
os.environ["ARGON2_MEMORY_COST"] = "8192"
os.environ["ARGON2_PARALLELISM"] = "1"
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.database.base import Base  # noqa: E402
from app.database.connection import SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.services import task_service  # noqa: E402

PASSWORD = "TestPassword123"


def register_and_login(c: TestClient, name: str, email: str) -> dict:
    r = c.post("/api/auth/register",
               json={"name": name, "email": email, "password": PASSWORD})
    assert r.status_code == 201, r.text
    token = r.json().get("verification_token")
    if token:
        assert c.post("/api/auth/verify-email",
                      json={"token": token}).status_code == 200
    r = c.post("/api/auth/login", json={"email": email, "password": PASSWORD})
    assert r.status_code == 200, r.text
    return r.json()


def auth_headers(login: dict, tenant_id: str | None = None) -> dict:
    headers = {"Authorization": f"Bearer {login['access_token']}"}
    if tenant_id:
        headers["X-Tenant-Id"] = tenant_id
    return headers


def make_tenant_with_candidate(c: TestClient, slug: str,
                               admin_email: str, candidate_email: str,
                               assign_tasks=("task-1", "task-2", "task-3")):
    """Admin creates tenant, invites candidate, assigns task templates.
    Returns (tenant, admin_login, candidate_login, workspace_by_task)."""
    admin = register_and_login(c, "Admin", admin_email)
    r = c.post("/api/tenants", json={"name": slug.title(), "slug": slug},
               headers=auth_headers(admin))
    assert r.status_code == 201, r.text
    tenant = r.json()
    candidate = register_and_login(c, "Candidate", candidate_email)
    r = c.post(f"/api/tenants/{tenant['id']}/invitations",
               json={"email": candidate_email, "role": "candidate"},
               headers=auth_headers(admin, tenant["id"]))
    assert r.status_code == 201, r.text
    r = c.post("/api/invitations/accept",
               json={"token": r.json()["invitation_token"]},
               headers=auth_headers(candidate))
    assert r.status_code == 200, r.text
    workspaces = {}
    for task_id in assign_tasks:
        r = c.post("/api/assessments", json={"task_id": task_id},
                   headers=auth_headers(admin, tenant["id"]))
        assert r.status_code == 201, r.text
        assessment = r.json()
        r = c.post(f"/api/assessments/{assessment['id']}/assign",
                   json={"email": candidate_email},
                   headers=auth_headers(admin, tenant["id"]))
        assert r.status_code == 201, r.text
        workspaces[task_id] = r.json()["workspace_id"]
    return tenant, admin, candidate, workspaces


@pytest.fixture()
def raw_client():
    from app.services import auth_service
    auth_service._RATE_LIMIT_BUCKETS.clear()
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        task_service.seed_tasks(db)
    finally:
        db.close()
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def client(raw_client):
    """Authenticated candidate client (tenant A) for the legacy IDE tests."""
    tenant, admin, candidate, workspaces = make_tenant_with_candidate(
        raw_client, "tenant-a", "admin@a.local", "candidate@a.local")
    raw_client.headers.update(auth_headers(candidate, tenant["id"]))
    raw_client.tenant = tenant
    raw_client.admin_login = admin
    raw_client.candidate_login = candidate
    raw_client.workspaces = workspaces
    return raw_client


@pytest.fixture()
def workspace_id(client):
    return dict(client.workspaces)
