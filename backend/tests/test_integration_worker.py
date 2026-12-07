"""End-to-end: backend + REAL execution worker subprocess.

Starts the worker with uvicorn on an ephemeral port and drives the full
candidate workflow through the backend API. Skips only if the port cannot
be bound / worker cannot start in this environment.
"""
import os
import socket
import subprocess
import sys
import time

import httpx
import pytest

WORKER_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "execution-worker")


def _free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


@pytest.fixture(scope="module")
def real_worker():
    port = _free_port()
    env = {**os.environ, "WORKER_TOKEN": "test-worker-token",
           "PYTHONPATH": os.path.abspath(WORKER_DIR)}
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app",
         "--host", "127.0.0.1", "--port", str(port)],
        cwd=os.path.abspath(WORKER_DIR), env=env,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    url = f"http://127.0.0.1:{port}"
    try:
        for _ in range(50):
            if proc.poll() is not None:
                pytest.skip(f"worker exited early: {proc.stdout.read().decode()[:500]}")
            try:
                with httpx.Client(trust_env=False, timeout=1) as c:
                    if c.get(url + "/health").status_code == 200:
                        break
            except Exception:
                time.sleep(0.2)
        else:
            pytest.skip("worker did not become healthy in time")
        yield url
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


@pytest.fixture()
def live_client(client, real_worker, monkeypatch):
    monkeypatch.setenv("EXECUTION_WORKER_URL", real_worker)
    monkeypatch.setenv("WORKER_TOKEN", "test-worker-token")
    return client


def test_full_candidate_workflow(live_client, workspace_id):
    client = live_client
    assert client.get("/api/health").json()["worker"] == "ok"
    wid = workspace_id["task-1"]

    # Run starter demo code for real
    job = client.post("/api/execution/run", json={"workspace_id": wid}).json()
    assert job["status"] == "completed", job
    assert "All tasks:" in job["stdout"]

    # Trusted tests against buggy starter: some must fail
    job = client.post("/api/execution/test", json={"workspace_id": wid}).json()
    tr = job["test_results"]
    assert tr["total"] == 18 and 0 < tr["passed"] < 18 and tr["failed"] > 0

    # Submit buggy code -> incomplete, not completed
    sub = client.post("/api/submissions", json={"workspace_id": wid}).json()
    assert sub["status"] == "incomplete" and sub["total"] == 18
    assert client.get(f"/api/workspaces/{wid}").json()["completion_status"] \
        == "in_progress"
    assert client.get(f"/api/submissions/{sub['id']}").json()["passed"] \
        == sub["passed"]


def test_run_syntax_error_real(live_client, workspace_id):
    wid = workspace_id["task-2"]
    live_client.put(f"/api/workspaces/{wid}/files",
                    json={"path": "main.py", "content": "def broken(:\n"})
    job = live_client.post("/api/execution/run",
                           json={"workspace_id": wid}).json()
    assert job["status"] == "failed" and "SyntaxError" in job["stderr"]


def test_broken_impl_with_harness_probe_submission_incomplete(
        live_client, workspace_id):
    """Second-audit regression through the REAL submission API.

    Candidate module probes for a pytest plugin manager in its own
    process and is deliberately broken. With the process boundary, the
    trusted harness is unreachable and the submission must be incomplete
    with 0/18 passed — never completed.
    """
    client = live_client
    wid = workspace_id["task-1"]
    malicious_broken = (
        "import inspect as _inspect\n"
        "PLUGIN_MANAGER_FOUND = False\n"
        "try:\n"
        "    import pytest as _pytest\n"
        "    for _fi in _inspect.stack():\n"
        "        for _v in list(_fi.frame.f_locals.values()):\n"
        "            if type(_v).__name__ in ('PytestPluginManager', 'Config'):\n"
        "                PLUGIN_MANAGER_FOUND = True\n"
        "except Exception:\n"
        "    pass\n"
        "class TaskService:\n"
        "    def __init__(self):\n"
        "        raise RuntimeError('deliberately broken')\n"
    )
    r = client.put(f"/api/workspaces/{wid}/files",
                   json={"path": "task_service.py",
                         "content": malicious_broken})
    assert r.status_code == 200, r.text
    sub = client.post("/api/submissions", json={"workspace_id": wid}).json()
    assert sub["status"] == "incomplete", sub
    assert sub["total"] == 18 and sub["passed"] == 0
    fetched = client.get(f"/api/submissions/{sub['id']}").json()
    assert fetched["status"] == "incomplete" and fetched["passed"] == 0
    assert client.get(f"/api/workspaces/{wid}").json()["completion_status"] \
        == "in_progress"


def test_enterprise_lifecycle(raw_client, real_worker, monkeypatch):
    """Full lifecycle: register -> tenant -> invite -> assign -> candidate
    works/submits -> evaluator reviews -> admin audit -> tenant B denied."""
    from conftest import auth_headers, register_and_login
    monkeypatch.setenv("EXECUTION_WORKER_URL", real_worker)
    monkeypatch.setenv("WORKER_TOKEN", "test-worker-token")
    c = raw_client
    admin = register_and_login(c, "Admin", "admin@life.local")
    tenant = c.post("/api/tenants", json={"name": "Life", "slug": "life"},
                    headers=auth_headers(admin)).json()
    candidate = register_and_login(c, "Cand", "cand@life.local")
    invite = c.post(f"/api/tenants/{tenant['id']}/invitations",
                    json={"email": "cand@life.local", "role": "candidate"},
                    headers=auth_headers(admin, tenant["id"])).json()
    assert c.post("/api/invitations/accept",
                  json={"token": invite["invitation_token"]},
                  headers=auth_headers(candidate)).status_code == 200
    assessment = c.post("/api/assessments", json={"task_id": "task-1"},
                        headers=auth_headers(admin, tenant["id"])).json()
    assignment = c.post(f"/api/assessments/{assessment['id']}/assign",
                        json={"email": "cand@life.local"},
                        headers=auth_headers(admin, tenant["id"])).json()
    wid = assignment["workspace_id"]
    ch = auth_headers(candidate, tenant["id"])
    files = c.get(f"/api/workspaces/{wid}/files", headers=ch).json()["files"]
    assert any(f["path"] == "task_service.py" for f in files)
    assert c.put(f"/api/workspaces/{wid}/files",
                 json={"path": "notes.txt", "content": "working"},
                 headers=ch).status_code == 200
    job = c.post("/api/execution/run", json={"workspace_id": wid},
                 headers=ch).json()
    assert job["status"] == "completed" and job["tenant_id"] == tenant["id"]
    sub = c.post("/api/submissions", json={"workspace_id": wid},
                 headers=ch).json()
    assert sub["status"] == "incomplete" and sub["total"] == 18
    # Evaluator reviews
    evaluator = register_and_login(c, "Eval", "eval@life.local")
    invite = c.post(f"/api/tenants/{tenant['id']}/invitations",
                    json={"email": "eval@life.local", "role": "evaluator"},
                    headers=auth_headers(admin, tenant["id"])).json()
    c.post("/api/invitations/accept",
           json={"token": invite["invitation_token"]},
           headers=auth_headers(evaluator))
    reviewed = c.post(f"/api/submissions/{sub['id']}/review",
                      json={"notes": "Good progress"},
                      headers=auth_headers(evaluator, tenant["id"])).json()
    assert reviewed["evaluation_notes"] == "Good progress"
    # Admin audit contains lifecycle events, no secrets
    events = c.get("/api/audit",
                   headers=auth_headers(admin, tenant["id"])).json()["events"]
    actions = {e["action"] for e in events}
    assert {"tenant.member_invited", "assessment.created",
            "assessment.assigned", "execution.run", "submission.created",
            "submission.reviewed"} <= actions
    assert "TestPassword123" not in str(events)
    # Second tenant cannot access anything
    admin_b = register_and_login(c, "AdminB", "admin@other.local")
    tenant_b = c.post("/api/tenants",
                      json={"name": "Other", "slug": "other"},
                      headers=auth_headers(admin_b)).json()
    bh = auth_headers(admin_b, tenant_b["id"])
    assert c.get(f"/api/workspaces/{wid}", headers=bh).status_code == 404
    assert c.get(f"/api/submissions/{sub['id']}", headers=bh).status_code == 404
    assert c.get(f"/api/execution/{job['id']}", headers=bh).status_code == 404
