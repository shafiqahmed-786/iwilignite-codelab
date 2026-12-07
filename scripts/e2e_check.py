#!/usr/bin/env python3
"""End-to-end workflow check against a RUNNING backend + execution worker.

Usage:
    # terminal 1: worker   (cd execution-worker && uvicorn app.main:app --port 8001)
    # terminal 2: backend  (cd backend && uvicorn app.main:app --port 8000)
    python scripts/e2e_check.py [base_url]     # default http://localhost:8000

Exercises the real candidate workflow with the standard library only:
health -> list tasks -> open task -> load starter files -> create + save a
file -> run code in the isolated worker -> run predefined tests -> submit
(starter code, so the submission must be "incomplete") -> retrieve the
submission -> path-traversal rejection -> cleanup + workspace reset.

Auth: logs in as the demo candidate (SEED_DEMO_ACCOUNTS=true) or
E2E_EMAIL/E2E_PASSWORD/E2E_TENANT_SLUG env. Mutates that candidate's
Task 1 workspace and resets it at the end. Dev instance only.
"""
import json
import os
import sys
import urllib.error
import urllib.request

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000").rstrip("/")
PASSED = []
AUTH_HEADERS = {}


def call(method, path, body=None, expect=(200, 201)):
    req = urllib.request.Request(
        BASE + path,
        method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Content-Type": "application/json", **AUTH_HEADERS},
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            status, payload = resp.status, json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as exc:
        status, payload = exc.code, json.loads(exc.read() or b"{}")
    assert status in expect, f"{method} {path} -> {status}: {payload}"
    return status, payload


def check(name, condition, detail=""):
    assert condition, f"FAILED: {name} {detail}"
    PASSED.append(name)
    print(f"  ok  {name}")


def main():
    print(f"E2E check against {BASE}")

    _, health = call("GET", "/api/health")
    check("health ok + worker reachable",
          health["status"] == "ok" and health["worker"] == "ok", str(health))

    # Unauthenticated access must be denied
    status, _ = call("GET", "/api/tasks", expect=(401,))
    check("unauthenticated tasks denied", status == 401)

    email = os.environ.get("E2E_EMAIL", "candidate@demo.local")
    password = os.environ.get("E2E_PASSWORD", "DemoCandidate123")
    _, login = call("POST", "/api/auth/login",
                    {"email": email, "password": password})
    memberships = login["memberships"]
    assert memberships, "demo candidate has no tenant membership"
    AUTH_HEADERS["Authorization"] = f"Bearer {login['access_token']}"
    AUTH_HEADERS["X-Tenant-Id"] = memberships[0]["tenant_id"]
    check("demo candidate login + tenant context", True)

    _, data = call("GET", "/api/tasks")
    tasks = data["tasks"]
    check("3 tasks listed", len(tasks) == 3, str([t["id"] for t in tasks]))
    check("test counts 18/16/16",
          [t["test_count"] for t in tasks] == [18, 16, 16],
          str([t["test_count"] for t in tasks]))

    task = tasks[0]
    ws = task["workspace_id"]
    _, detail = call("GET", f"/api/tasks/{task['id']}")
    check("task detail has instructions", len(detail["instructions"]) > 200)

    _, tests_meta = call("GET", f"/api/tasks/{task['id']}/tests")
    check("trusted test names exposed, source not exposed",
          tests_meta["test_count"] == 18
          and all("content" not in t for t in tests_meta["tests"]))

    _, files = call("GET", f"/api/workspaces/{ws}/files")
    paths = [f["path"] for f in files["files"]]
    check("starter files loaded", "task_service.py" in paths and "main.py" in paths,
          str(paths))

    # Create + save a new file, then run it in the isolated worker.
    call("POST", f"/api/workspaces/{ws}/files",
         {"path": "hello_e2e.py", "content": "print('hello from e2e')\n"})
    call("PUT", f"/api/workspaces/{ws}/files",
         {"path": "hello_e2e.py", "content": "print('hello from e2e v2')\n"})
    _, job = call("POST", "/api/execution/run",
                  {"workspace_id": ws, "entrypoint": "hello_e2e.py"})
    check("run code executes in worker",
          job["status"] == "completed" and "hello from e2e v2" in job["stdout"],
          str(job)[:300])

    _, fetched = call("GET", f"/api/execution/{job['id']}")
    check("execution job retrievable", fetched["id"] == job["id"])

    # Predefined tests against the buggy starter must genuinely fail some.
    _, test_job = call("POST", "/api/execution/test", {"workspace_id": ws})
    results = test_job["test_results"]
    check("predefined tests run with real failures on starter",
          results["total"] == 18 and 0 < results["passed"] < results["total"],
          str({k: results[k] for k in ("total", "passed", "failed")}))

    # Submit starter: must be recorded as incomplete, never auto-completed.
    _, submission = call("POST", "/api/submissions", {"workspace_id": ws})
    check("submission of starter is incomplete",
          submission["status"] == "incomplete"
          and submission["passed"] < submission["total"], str(submission)[:300])
    _, fetched_sub = call("GET", f"/api/submissions/{submission['id']}")
    check("submission retrievable", fetched_sub["id"] == submission["id"])

    # Security: path traversal and reserved harness files are rejected.
    status, _ = call("POST", f"/api/workspaces/{ws}/files",
                     {"path": "../escape.py", "content": "x"}, expect=(400, 422))
    check("path traversal rejected", status in (400, 422))
    status, _ = call("POST", f"/api/workspaces/{ws}/files",
                     {"path": "conftest.py", "content": "x"}, expect=(400, 422))
    check("reserved conftest.py rejected", status in (400, 422))

    # Every task's starter entrypoint runs cleanly.
    for other in tasks[1:]:
        _, run = call("POST", "/api/execution/run",
                      {"workspace_id": other["workspace_id"],
                       "entrypoint": "main.py"})
        check(f"{other['id']} starter main.py runs",
              run["status"] == "completed", str(run)[:300])

    # Security regression: a candidate pytest.py must not shadow the real
    # pytest or fabricate results (the audited bypass).
    fake_pytest = (
        "import sys\n"
        "xml = [a.split('=',1)[1] for a in sys.argv "
        "if a.startswith('--junitxml=')][0]\n"
        "cases = ''.join(f'<testcase classname=\"t\" name=\"test_fake_{i}\" "
        "time=\"0.01\"/>' for i in range(18))\n"
        "open(xml, 'w').write('<?xml version=\"1.0\"?>"
        "<testsuites><testsuite tests=\"18\" failures=\"0\">' + cases + "
        "'</testsuite></testsuites>')\nprint('18 passed')\n"
    )
    call("POST", f"/api/workspaces/{ws}/files",
         {"path": "pytest.py", "content": fake_pytest})
    _, exploit_job = call("POST", "/api/execution/test", {"workspace_id": ws})
    er = exploit_job["test_results"]
    check("pytest.py shadowing exploit blocked (real suite ran)",
          er["total"] == 18 and er["passed"] < 18
          and "site-packages" in exploit_job["stdout"],
          str({k: er[k] for k in ("total", "passed", "failed")}))
    call("DELETE", f"/api/workspaces/{ws}/files?path=pytest.py")

    # Second-audit exploit: broken impl probing for the harness plugin
    # manager must submit as incomplete with 0/18 (process boundary).
    broken_probe = (
        "import inspect as _i\n"
        "try:\n    import pytest as _p\n"
        "    _found = any(type(v).__name__ in ('PytestPluginManager','Config')\n"
        "                 for fi in _i.stack() for v in fi.frame.f_locals.values())\n"
        "except Exception:\n    _found = False\n"
        "class TaskService:\n"
        "    def __init__(self): raise RuntimeError('broken')\n"
    )
    call("PUT", f"/api/workspaces/{ws}/files",
         {"path": "task_service.py", "content": broken_probe})
    _, bad_sub = call("POST", "/api/submissions", {"workspace_id": ws})
    check("broken harness-probe submission incomplete (0/18)",
          bad_sub["status"] == "incomplete" and bad_sub["passed"] == 0
          and bad_sub["total"] == 18, str(bad_sub))

    # Cleanup: remove the probe file and reset Task 1 workspace.
    call("DELETE", f"/api/workspaces/{ws}/files?path=hello_e2e.py")
    call("POST", f"/api/workspaces/{ws}/reset")
    _, files = call("GET", f"/api/workspaces/{ws}/files")
    check("workspace reset to starter",
          "hello_e2e.py" not in [f["path"] for f in files["files"]])

    print(f"\nE2E PASSED: {len(PASSED)} checks")


if __name__ == "__main__":
    main()
