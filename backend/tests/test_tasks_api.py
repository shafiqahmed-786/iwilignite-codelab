def test_health(client, monkeypatch):
    monkeypatch.setenv("EXECUTION_WORKER_URL", "http://127.0.0.1:9")
    r = client.get("/api/health")
    # Worker unreachable => degraded 503 (readiness propagation)
    assert r.status_code == 503
    body = r.json()
    assert body["status"] == "degraded" and body["service"] == "backend"
    assert body["worker"] == "unreachable"


def test_list_tasks(client):
    tasks = client.get("/api/tasks").json()["tasks"]
    assert [t["id"] for t in tasks] == ["task-1", "task-2", "task-3"]
    for t in tasks:
        assert t["workspace_id"] >= 1
        assert t["completion_status"] == "not_started"
        assert t["test_count"] >= 12
        assert t["requirements"] and t["acceptance_criteria"]


def test_task_detail(client):
    body = client.get("/api/tasks/task-1").json()
    assert body["title"] == "Debug the Task Management Service"
    assert "specification" in body["instructions"].lower()
    assert "task_service.py" in body["starter_files"]


def test_task_files(client):
    body = client.get("/api/tasks/task-3/files").json()
    paths = [f["path"] for f in body["files"]]
    assert "app/main.py" in paths and "main.py" in paths


def test_task_tests_no_source_leak(client):
    body = client.get("/api/tasks/task-1/tests").json()
    assert body["test_count"] >= 12
    assert all(set(t) == {"name", "description"} for t in body["tests"])
    raw = str(body)
    assert "assert " not in raw and "import pytest" not in raw


def test_unknown_task_404(client):
    assert client.get("/api/tasks/task-99").status_code == 404
    assert client.get("/api/tasks/task-99/files").status_code == 404
    assert client.get("/api/tasks/task-99/tests").status_code == 404
