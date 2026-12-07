import os

import pytest
from fastapi.testclient import TestClient

os.environ["WORKER_TOKEN"] = "test-token"
from app.main import app  # noqa: E402

client = TestClient(app)
BODY = {"mode": "run", "files": [{"path": "main.py", "content": "print('ok')"}],
        "entrypoint": "main.py", "timeout_seconds": 5}


def test_health():
    r = client.get("/health")
    assert r.json()["service"] == "execution-worker"
    assert r.status_code == (200 if r.json()["ready"] else 503)


def test_execute_requires_token():
    assert client.post("/execute", json=BODY).status_code == 401
    assert client.post("/execute", json=BODY,
                       headers={"X-Worker-Token": "wrong"}).status_code == 401


def test_execute_with_token():
    r = client.post("/execute", json=BODY, headers={"X-Worker-Token": "test-token"})
    assert r.status_code == 200
    assert r.json()["status"] == "completed" and "ok" in r.json()["stdout"]


def test_execute_validation():
    r = client.post("/execute", json={"mode": "bogus"},
                    headers={"X-Worker-Token": "test-token"})
    assert r.status_code == 422
