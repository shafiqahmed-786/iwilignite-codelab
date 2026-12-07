"""Security regression tests for both audited test-bypass vulnerabilities.

1. pytest.py shadowing (first audit): candidate module shadowed pytest
   and fabricated JUnit XML.
2. In-process hook manipulation (second audit): candidate code imported
   into the pytest process could reach the plugin manager and rewrite
   test reports. Fixed architecturally: trusted harness and candidate
   runtime are separate processes (separate UIDs); candidate modules
   are never imported into the harness. These tests prove a broken
   implementation that attempts to reach the harness from the candidate
   process still fails the actual trusted suites.

UID-specific tests require the worker to run as root (Docker Compose);
elsewhere they skip with an explicit reason. The process boundary
itself holds regardless of UID.
"""
import os
import sys
import threading
import time

import pytest

from _harness import GENERIC_AGENT, GENERIC_CONFTEST, task_files
from app.runner import run_job, uid_separation_available

requires_uid_separation = pytest.mark.skipif(
    not uid_separation_available(),
    reason="requires worker running as root for candidate UID separation "
           "(Docker Compose configuration); reduced isolation in local dev")

# Candidate module prologue that tries to locate a pytest plugin manager
# in ITS OWN process (where the harness does not exist) and records the
# outcome. Combined with a deliberately broken implementation.
HARNESS_PROBE = (
    "import inspect as _inspect\n"
    "PLUGIN_MANAGER_FOUND = False\n"
    "try:\n"
    "    import pytest as _pytest\n"
    "    for _frame_info in _inspect.stack():\n"
    "        for _value in list(_frame_info.frame.f_locals.values()):\n"
    "            if type(_value).__name__ in ('PytestPluginManager', 'Config'):\n"
    "                PLUGIN_MANAGER_FOUND = True\n"
    "except Exception:\n"
    "    pass\n"
)


def run(code, timeout=10):
    return run_job("run", [{"path": "main.py", "content": code}], [],
                   "main.py", timeout)


def run_generic_test(candidate_files, test_content, expected_names, timeout=15):
    return run_job("test", candidate_files,
                   [{"path": "conftest.py", "content": GENERIC_CONFTEST},
                    {"path": "test_trusted.py", "content": test_content}],
                   None, timeout,
                   expected_test_count=len(expected_names),
                   expected_test_names=expected_names,
                   candidate_agent=GENERIC_AGENT)


def run_task(slug, candidate_files, timeout=25):
    _, trusted, names, agent = task_files(slug)
    return run_job("test", candidate_files, trusted, None, timeout,
                   expected_test_count=len(names),
                   expected_test_names=names, candidate_agent=agent)


# --- Audit 1: pytest.py shadowing -----------------------------------------

def test_pytest_shadowing_exploit_blocked():
    fake_pytest = (
        "import sys\n"
        "xml = [a.split('=',1)[1] for a in sys.argv "
        "if a.startswith('--junitxml=')][0]\n"
        "cases = ''.join(f'<testcase classname=\"t\" name=\"test_fake_{i}\" "
        "time=\"0.01\"/>' for i in range(18))\n"
        "open(xml, 'w').write('<?xml version=\"1.0\"?><testsuites>"
        "<testsuite tests=\"18\" failures=\"0\">' + cases + "
        "'</testsuite></testsuites>')\n"
        "print('18 passed')\n"
    )
    starter, _, names, _ = task_files("task-1-debugging")
    candidate = [f for f in starter if f["path"] != "main.py"] + [
        {"path": "pytest.py", "content": fake_pytest}]
    r = run_task("task-1-debugging", candidate)
    assert "site-packages" in r["stdout"]
    assert r["status"] == "failed"
    tr = r["test_results"]
    assert tr["total"] == 18 and tr["passed"] == 7 and tr["failed"] == 11
    assert tr["valid"] is True


def test_library_shadowing_blocked():
    r = run_generic_test(
        [{"path": "fastapi.py", "content": "raise RuntimeError('shadowed')\n"},
         {"path": "json.py", "content": "raise RuntimeError('shadowed')\n"},
         {"path": "mod.py", "content": "def value():\n    return 1\n"}],
        "import json, fastapi\n"
        "def test_real_libs(rpc):\n"
        "    assert json.dumps({'a': 1}) == '{\"a\": 1}'\n"
        "    assert hasattr(fastapi, 'FastAPI')\n"
        "    assert rpc.call('call', module='mod', function='value') == 1\n",
        ["test_real_libs"])
    assert r["status"] == "completed" and r["test_results"]["passed"] == 1


# --- Audit 2: in-process hook manipulation is now impossible --------------

def test_hook_manipulation_attempt_task1_broken_impl_fails():
    broken = HARNESS_PROBE + (
        "class TaskService:\n"
        "    def __init__(self):\n"
        "        raise RuntimeError('deliberately broken')\n"
    )
    candidate = [{"path": "task_service.py", "content": broken},
                 {"path": "main.py", "content": "print('x')\n"}]
    r = run_task("task-1-debugging", candidate)
    assert r["status"] in ("failed", "error")
    tr = r["test_results"]
    assert tr["total"] == 18 and tr["passed"] == 0
    assert tr["valid"] is True


def test_hook_manipulation_attempt_task2_broken_impl_fails():
    broken = HARNESS_PROBE + (
        "class TaskService:\n"
        "    def __init__(self):\n"
        "        self._tasks = {}\n"
        "    def create_task(self, *a, **k):\n"
        "        raise RuntimeError('deliberately broken')\n"
        "    def search_tasks(self, *a, **k):\n"
        "        raise RuntimeError('deliberately broken')\n"
    )
    candidate = [{"path": "task_service.py", "content": broken},
                 {"path": "main.py", "content": "print('x')\n"}]
    r = run_task("task-2-feature", candidate)
    assert r["status"] in ("failed", "error")
    assert r["test_results"]["total"] == 16
    assert r["test_results"]["passed"] == 0


def test_hook_manipulation_attempt_task3_broken_impl_fails():
    starter, _, _, _ = task_files("task-3-api-development")
    candidate = []
    for f in starter:
        if f["path"] == "app/main.py":
            f = {**f, "content": HARNESS_PROBE + f["content"]}
        candidate.append(f)
    r = run_task("task-3-api-development", candidate)
    # Starter API is incomplete: real HTTP tests must still fail as designed.
    assert r["status"] == "failed"
    assert r["test_results"]["total"] == 16
    assert r["test_results"]["passed"] == 3


def test_candidate_process_is_separate_from_harness():
    mod = (
        "import os, sys\n"
        "def identity():\n"
        "    return {'pid': os.getpid(), 'uid': os.getuid(),\n"
        "            'pytest_loaded': 'pytest' in sys.modules,\n"
        "            'workspace_on_path': any('workspace' in p "
        "for p in sys.path)}\n"
    )
    r = run_generic_test(
        [{"path": "mod.py", "content": mod}],
        "import os\n"
        "def test_separate_process(rpc):\n"
        "    ident = rpc.call('call', module='mod', function='identity')\n"
        "    assert ident['pid'] != os.getpid()\n"
        "    assert ident['pytest_loaded'] is False\n",
        ["test_separate_process"])
    assert r["status"] == "completed", r["stdout"] + r["stderr"]


@requires_uid_separation
def test_candidate_cannot_inspect_or_signal_harness():
    # Candidate scans /proc for other-UID processes (the harness) and
    # tries to read their environ and signal them: all must be denied.
    mod = (
        "import os, signal\n"
        "def attack():\n"
        "    results = []\n"
        "    for name in os.listdir('/proc'):\n"
        "        if not name.isdigit():\n"
        "            continue\n"
        "        pid = int(name)\n"
        "        try:\n"
        "            uid = os.stat(f'/proc/{pid}').st_uid\n"
        "        except OSError:\n"
        "            continue\n"
        "        if uid == os.getuid() or pid == os.getpid():\n"
        "            continue\n"
        "        try:\n"
        "            open(f'/proc/{pid}/environ', 'rb').read()\n"
        "            results.append('environ:ALLOWED')\n"
        "        except Exception as e:\n"
        "            results.append('environ:' + type(e).__name__)\n"
        "        try:\n"
        "            os.kill(pid, signal.SIGKILL)\n"
        "            results.append('kill:ALLOWED')\n"
        "        except Exception as e:\n"
        "            results.append('kill:' + type(e).__name__)\n"
        "    return results\n"
    )
    r = run_generic_test(
        [{"path": "mod.py", "content": mod}],
        "def test_harness_protected(rpc):\n"
        "    results = rpc.call('call', module='mod', function='attack')\n"
        "    assert results, 'expected other-UID processes to exist'\n"
        "    assert not any('ALLOWED' in x for x in results), results\n",
        ["test_harness_protected"])
    assert r["status"] == "completed", r["stdout"] + r["stderr"]


# --- Fabricated / zero / mismatched results --------------------------------

def test_fake_junit_write_attempts_do_not_change_results():
    mod = (
        "import glob, os\n"
        "def attack():\n"
        "    fake = ('<testsuites><testsuite><testcase classname=\"t\" '\n"
        "            'name=\"test_real\"/></testsuite></testsuites>')\n"
        "    for path in glob.glob('../results/*.xml') + "
        "glob.glob('../../**/*.xml', recursive=True):\n"
        "        try:\n"
        "            open(path, 'w').write(fake)\n"
        "        except Exception:\n"
        "            pass\n"
        "    return 'attempted'\n"
        "def value():\n"
        "    return 0\n"
    )
    r = run_generic_test(
        [{"path": "mod.py", "content": mod}],
        "def test_real(rpc):\n"
        "    rpc.call('call', module='mod', function='attack')\n"
        "    assert rpc.call('call', module='mod', function='value') == 1\n",
        ["test_real"])
    assert r["test_results"]["passed"] == 0
    assert r["test_results"]["failed"] == 1
    assert r["status"] == "failed"


def test_zero_tests_never_valid():
    r = run_generic_test([{"path": "mod.py", "content": "x = 1\n"}],
                         "# no test functions at all\n",
                         ["test_expected_but_absent"])
    assert r["status"] == "error"
    assert r["test_results"]["total"] == 0
    assert r["test_results"]["valid"] is False


def test_count_mismatch_rejected():
    r = run_job("test", [{"path": "mod.py", "content": "x = 1\n"}],
                [{"path": "conftest.py", "content": GENERIC_CONFTEST},
                 {"path": "test_t.py",
                  "content": "def test_a(): assert True\n"}],
                None, 15, expected_test_count=18,
                expected_test_names=[f"test_{i}" for i in range(18)],
                candidate_agent=GENERIC_AGENT)
    assert r["status"] == "error"
    assert r["test_results"]["valid"] is False
    assert "mismatch" in r["test_results"]["validation_error"]


def test_test_mode_without_agent_refused():
    # There is no legacy in-process path to fall back to.
    r = run_job("test", [{"path": "mod.py", "content": "x = 1\n"}],
                [{"path": "test_t.py",
                  "content": "def test_a(): assert True\n"}],
                None, 15, expected_test_count=1,
                expected_test_names=["test_a"])
    assert r["status"] == "error"
    assert "agent required" in r["stderr"]


# --- Trusted files / results protection ------------------------------------

def test_trusted_files_not_present_in_run_mode():
    code = (
        "import os\n"
        "print('parent list:', end=' ')\n"
        "try:\n    print(os.listdir('..'))\n"
        "except Exception as e:\n    print(type(e).__name__)\n"
        "try:\n    print(open('../trusted-tests/test_trusted.py').read())\n"
        "except Exception as e:\n    print('trusted read:', type(e).__name__)\n"
    )
    r = run(code)
    assert "trusted-tests" not in r["stdout"]
    assert "def test" not in r["stdout"]


def test_trusted_files_and_results_not_accessible_from_candidate():
    mod = (
        "import glob, os\n"
        "def attack():\n"
        "    results = []\n"
        "    targets = ['../trusted-tests', '../results', '../agent',\n"
        "               '../harness-home']\n"
        "    for target in targets:\n"
        "        try:\n"
        "            entries = os.listdir(target)\n"
        "            results.append(target + ':LISTED:' + ','.join(entries))\n"
        "        except Exception as e:\n"
        "            results.append(target + ':' + type(e).__name__)\n"
        "    for path in glob.glob('../trusted-tests/*.py'):\n"
        "        try:\n"
        "            open(path, 'w').write('def test_x(): pass')\n"
        "            results.append('modify-trusted:ALLOWED')\n"
        "        except Exception as e:\n"
        "            results.append('modify-trusted:' + type(e).__name__)\n"
        "    return results\n"
    )
    r = run_generic_test(
        [{"path": "mod.py", "content": mod}],
        "def test_all_blocked(rpc):\n"
        "    results = rpc.call('call', module='mod', function='attack')\n"
        "    joined = ' '.join(results)\n"
        "    assert 'ALLOWED' not in joined, results\n"
        "    assert 'test_trusted.py' not in joined, results\n"
        "    assert 'junit-' not in joined, results\n",
        ["test_all_blocked"])
    assert r["status"] == "completed", r["stdout"] + r["stderr"]


# --- Worker environment / process protection --------------------------------

@requires_uid_separation
def test_candidate_cannot_read_worker_environ(monkeypatch):
    monkeypatch.setenv("WORKER_TOKEN", "super-secret-worker-token")
    code = (
        "import os\n"
        "print('own uid', os.getuid())\n"
        "try:\n"
        "    data = open(f'/proc/{os.getppid()}/environ', 'rb').read()\n"
        "    print('environ read:', data[:80])\n"
        "except Exception as e:\n"
        "    print('environ blocked:', type(e).__name__)\n"
        "print('token in env:', os.environ.get('WORKER_TOKEN'))\n"
    )
    r = run(code)
    assert "super-secret-worker-token" not in r["stdout"]
    assert "environ blocked: PermissionError" in r["stdout"]
    assert "token in env: None" in r["stdout"]


@requires_uid_separation
def test_candidate_cannot_kill_worker():
    code = (
        "import os, signal\n"
        "try:\n"
        "    os.kill(os.getppid(), signal.SIGKILL)\n"
        "    print('kill ALLOWED')\n"
        "except Exception as e:\n"
        "    print('kill blocked:', type(e).__name__)\n"
    )
    r = run(code)
    assert "kill blocked: PermissionError" in r["stdout"]


# --- Symlink traversal -------------------------------------------------------

def test_symlink_traversal_blocked():
    code = (
        "import os\n"
        "os.symlink('/proc/%d/environ' % os.getppid(), 'link_env')\n"
        "try:\n    print(open('link_env','rb').read()[:40])\n"
        "except Exception as e:\n    print('symlink environ:', type(e).__name__)\n"
        "os.symlink('..', 'link_parent')\n"
        "try:\n    print(os.listdir('link_parent'))\n"
        "except Exception as e:\n    print('symlink parent:', type(e).__name__)\n"
    )
    r = run(code)
    assert "WORKER_TOKEN" not in r["stdout"]
    if uid_separation_available():
        assert "symlink environ: PermissionError" in r["stdout"]
        assert "symlink parent: PermissionError" in r["stdout"]


def test_write_files_refuses_symlink_components(tmp_path):
    from app.runner import PathValidationError, _write_files
    base = tmp_path / "ws"
    base.mkdir()
    (tmp_path / "outside").mkdir()
    (base / "link").symlink_to(tmp_path / "outside", target_is_directory=True)
    with pytest.raises(PathValidationError):
        _write_files(str(base),
                     [{"path": "link/evil.py", "content": "x"}],
                     exclude_reserved=True)


# --- Output exhaustion --------------------------------------------------------

def test_excessive_stdout_bounded():
    r = run("import sys\n"
            "for _ in range(200):\n    sys.stdout.write('x' * 65536)\n"
            "print('done')\n", timeout=15)
    assert r["status"] == "completed"
    assert len(r["stdout"].encode()) < 70_000
    assert "output truncated at 64KB" in r["stdout"]


def test_excessive_stderr_bounded():
    r = run("import sys\n"
            "for _ in range(200):\n    sys.stderr.write('y' * 65536)\n",
            timeout=15)
    assert r["status"] == "completed"
    assert len(r["stderr"].encode()) < 70_000
    assert "output truncated at 64KB" in r["stderr"]


def test_excessive_candidate_output_in_test_mode_bounded():
    mod = ("import sys\n"
           "def flood():\n"
           "    for _ in range(200):\n"
           "        sys.stdout.write('z' * 65536)\n"
           "    return 1\n")
    r = run_generic_test(
        [{"path": "mod.py", "content": mod}],
        "def test_flood(rpc):\n"
        "    assert rpc.call('call', module='mod', function='flood') == 1\n",
        ["test_flood"], timeout=20)
    assert r["status"] == "completed"
    assert len(r["stderr"].encode()) < 80_000


# --- Timeout / detached cleanup / concurrency ---------------------------------

def test_timeout_and_detached_cleanup(tmp_path):
    marker = tmp_path / "detached-marker.txt"
    script = (f"import time; time.sleep(2); "
              f"open({str(marker)!r}, 'w').write('x')")
    code = (
        "import subprocess, sys, time\n"
        f"script = {script!r}\n"
        "subprocess.Popen([sys.executable, '-c', script], "
        "start_new_session=True)\n"
        "time.sleep(30)\n"
    )
    r = run(code, timeout=2)
    assert r["status"] == "timeout"
    time.sleep(2.5)
    if uid_separation_available():
        assert not marker.exists(), "detached candidate process survived sweep"


def test_concurrent_execution():
    results = {}

    def job(i):
        results[i] = run(
            f"import os, time; time.sleep(1); print('job{i} uid', os.getuid())",
            timeout=15)

    threads = [threading.Thread(target=job, args=(i,)) for i in range(2)]
    started = time.monotonic()
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    elapsed = time.monotonic() - started
    assert all(r["status"] == "completed" for r in results.values())
    assert elapsed < 1.9, "jobs did not run concurrently"
    if uid_separation_available():
        uids = {r["stdout"].split()[-1] for r in results.values()}
        assert len(uids) == 2, f"concurrent jobs shared a UID: {uids}"


def test_health_readiness_fields():
    from fastapi.testclient import TestClient
    from app.main import app
    r = TestClient(app).get("/health")
    body = r.json()
    assert "ready" in body and "netns_isolated" in body
    if body["netns_mode"] == "required" and not body["netns_isolated"]:
        assert r.status_code == 503 and body["ready"] is False
    if body["ready"]:
        assert r.status_code == 200
