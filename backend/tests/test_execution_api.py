import pytest

from app.services import execution_service, task_service


def make_test_result(slug, passed_count, status=None):
    """Realistic worker result naming the actual trusted tests."""
    names = [i["name"] for i in task_service.test_infos(slug)]
    tests = [{"name": n,
              "status": "passed" if i < passed_count else "failed",
              "message": "" if i < passed_count else "assertion failed",
              "duration_ms": 1}
             for i, n in enumerate(names)]
    failed = len(names) - passed_count
    return {"status": status or ("completed" if failed == 0 else "failed"),
            "stdout": f"{passed_count} passed", "stderr": "",
            "exit_code": 0 if failed == 0 else 1, "duration_ms": 100,
            "test_results": {"total": len(names), "passed": passed_count,
                             "failed": failed, "skipped": 0,
                             "duration_ms": 100, "tests": tests,
                             "valid": True, "validation_error": None}}


def fake_worker_factory(result):
    def fake(payload):
        fake.payload = payload
        return result
    return fake


RUN_OK = {"status": "completed", "stdout": "hello\n", "stderr": "",
          "exit_code": 0, "duration_ms": 42, "test_results": None}


def test_run_code_mocked(client, workspace_id, monkeypatch):
    fake = fake_worker_factory(RUN_OK)
    monkeypatch.setattr(execution_service, "call_worker", fake)
    wid = workspace_id["task-1"]
    r = client.post("/api/execution/run", json={"workspace_id": wid})
    assert r.status_code == 200
    job = r.json()
    assert job["status"] == "completed" and job["stdout"] == "hello\n"
    assert job["mode"] == "run" and job["task_id"] == "task-1"
    assert fake.payload["entrypoint"] == "main.py"
    assert fake.payload["test_files"] == []
    # job retrievable
    assert client.get(f"/api/execution/{job['id']}").json()["id"] == job["id"]
    assert client.get("/api/execution/9999").status_code == 404


def test_run_tests_sends_trusted_files(client, workspace_id, monkeypatch):
    fake = fake_worker_factory(make_test_result("task-2-feature", 16))
    monkeypatch.setattr(execution_service, "call_worker", fake)
    wid = workspace_id["task-2"]
    job = client.post("/api/execution/test", json={"workspace_id": wid}).json()
    assert job["test_results"]["passed"] == 16
    assert fake.payload["expected_test_count"] == 16
    assert len(fake.payload["expected_test_names"]) == 16
    sent = [f["path"] for f in fake.payload["test_files"]]
    assert any(p.startswith("test_") for p in sent)
    candidate = [f["path"] for f in fake.payload["files"]]
    assert not any(p.startswith("test_") for p in candidate)


def test_worker_unreachable_502_and_job_recorded(client, workspace_id, monkeypatch):
    def boom(payload):
        raise execution_service.WorkerUnreachable("connection refused")
    monkeypatch.setattr(execution_service, "call_worker", boom)
    wid = workspace_id["task-1"]
    r = client.post("/api/execution/run", json={"workspace_id": wid})
    assert r.status_code == 502
    from app.database.connection import SessionLocal
    from app.models import ExecutionJob
    db = SessionLocal()
    try:
        jobs = db.query(ExecutionJob).all()
        assert len(jobs) == 1 and jobs[0].status == "error"
    finally:
        db.close()


def test_execution_unknown_workspace_404(client):
    assert client.post("/api/execution/run",
                       json={"workspace_id": 9999}).status_code == 404


def test_submission_completed(client, workspace_id, monkeypatch):
    monkeypatch.setattr(execution_service, "call_worker",
                        fake_worker_factory(make_test_result("task-1-debugging", 18)))
    wid = workspace_id["task-1"]
    r = client.post("/api/submissions", json={"workspace_id": wid})
    assert r.status_code == 201
    sub = r.json()
    assert sub["status"] == "completed" and sub["passed"] == 18 and sub["total"] == 18
    assert client.get(f"/api/workspaces/{wid}").json()["completion_status"] \
        == "completed"
    assert client.get(f"/api/submissions/{sub['id']}").json()["id"] == sub["id"]
    assert client.get("/api/submissions/9999").status_code == 404


def test_submission_incomplete_does_not_complete(client, workspace_id, monkeypatch):
    monkeypatch.setattr(execution_service, "call_worker",
                        fake_worker_factory(make_test_result("task-1-debugging", 2)))
    wid = workspace_id["task-1"]
    sub = client.post("/api/submissions", json={"workspace_id": wid}).json()
    assert sub["status"] == "incomplete" and sub["passed"] == 2
    assert client.get(f"/api/workspaces/{wid}").json()["completion_status"] \
        == "in_progress"


# --- security regression: fabricated results must never complete a task ---

def _fabricated(total, passed, names):
    return {"status": "completed", "stdout": f"{passed} passed", "stderr": "",
            "exit_code": 0, "duration_ms": 10,
            "test_results": {"total": total, "passed": passed, "failed": 0,
                             "skipped": 0, "duration_ms": 10,
                             "tests": [{"name": n, "status": "passed",
                                        "message": "", "duration_ms": 1}
                                       for n in names],
                             "valid": True, "validation_error": None}}


def test_submission_fabricated_names_rejected(client, workspace_id, monkeypatch):
    # The audited exploit's payload shape: 18/18 with invented test names.
    fake = _fabricated(18, 18, [f"test_fake_{i}" for i in range(18)])
    monkeypatch.setattr(execution_service, "call_worker",
                        fake_worker_factory(fake))
    wid = workspace_id["task-1"]
    sub = client.post("/api/submissions", json={"workspace_id": wid}).json()
    assert sub["status"] == "incomplete"
    assert client.get(f"/api/workspaces/{wid}").json()["completion_status"] \
        != "completed"


def test_submission_zero_tests_rejected(client, workspace_id, monkeypatch):
    monkeypatch.setattr(execution_service, "call_worker",
                        fake_worker_factory(_fabricated(0, 0, [])))
    wid = workspace_id["task-1"]
    sub = client.post("/api/submissions", json={"workspace_id": wid}).json()
    assert sub["status"] == "incomplete" and sub["total"] == 0


def test_submission_count_mismatch_rejected(client, workspace_id, monkeypatch):
    names = [i["name"] for i in task_service.test_infos("task-1-debugging")][:5]
    monkeypatch.setattr(execution_service, "call_worker",
                        fake_worker_factory(_fabricated(5, 5, names)))
    wid = workspace_id["task-1"]
    sub = client.post("/api/submissions", json={"workspace_id": wid}).json()
    assert sub["status"] == "incomplete"
