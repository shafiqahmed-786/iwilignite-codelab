import glob
import os
import tempfile

from app.runner import run_job
from _harness import GENERIC_AGENT, GENERIC_CONFTEST


def run(code, **kw):
    return run_job("run", [{"path": "main.py", "content": code}], [], "main.py",
                   kw.get("timeout", 5))


def test_valid_execution():
    r = run("print('hello world')")
    assert r["status"] == "completed" and r["exit_code"] == 0
    assert "hello world" in r["stdout"] and r["test_results"] is None


def test_syntax_error():
    r = run("def broken(:\n")
    assert r["status"] == "failed" and r["exit_code"] != 0
    assert "SyntaxError" in r["stderr"]


def test_runtime_exception():
    r = run("raise RuntimeError('boom')")
    assert r["status"] == "failed" and "boom" in r["stderr"]


def test_timeout_kills_process():
    r = run("import time; time.sleep(30)", timeout=2)
    assert r["status"] == "timeout" and r["exit_code"] is None
    assert r["duration_ms"] < 8000


def test_test_mode_pass_and_fail_parsing():
    r = run_job("test",
                [{"path": "mod.py", "content": "def add(a,b): return a+b\n"}],
                [{"path": "conftest.py", "content": GENERIC_CONFTEST},
                 {"path": "test_mod.py",
                  "content": "def test_ok(rpc): "
                             "assert rpc.call('call', module='mod', "
                             "function='add', args=[1,2]) == 3\n"
                             "def test_bad(rpc): "
                             "assert rpc.call('call', module='mod', "
                             "function='add', args=[1,2]) == 4\n"}],
                None, 10, expected_test_count=2,
                expected_test_names=["test_ok", "test_bad"],
                candidate_agent=GENERIC_AGENT)
    tr = r["test_results"]
    assert tr["total"] == 2 and tr["passed"] == 1 and tr["failed"] == 1
    bad = [t for t in tr["tests"] if t["status"] == "failed"]
    assert bad and "test_bad" in bad[0]["name"] and bad[0]["message"]


def test_path_traversal_rejected():
    r = run_job("run", [{"path": "../evil.py", "content": "print(1)"}], [],
                "main.py", 5)
    assert r["status"] == "error"
    r = run_job("run", [{"path": "/abs.py", "content": "print(1)"}], [],
                "main.py", 5)
    assert r["status"] == "error"


def test_candidate_conftest_excluded():
    # A planted conftest that would break collection must be dropped.
    r = run_job("test",
                [{"path": "mod.py", "content": "x=1\n"},
                 {"path": "conftest.py", "content": "raise SystemExit('pwned')\n"}],
                [{"path": "conftest.py", "content": GENERIC_CONFTEST},
                 {"path": "test_mod.py",
                  "content": "def test_x(rpc): "
                             "assert rpc.call('getattr', module='mod', "
                             "name='x') == 1\n"}],
                None, 10, expected_test_count=1,
                expected_test_names=["test_x"],
                candidate_agent=GENERIC_AGENT)
    assert r["test_results"]["passed"] == 1


def test_environment_secrets_not_visible(monkeypatch):
    monkeypatch.setenv("SUPER_SECRET_TOKEN", "should-not-leak")
    r = run("import os; print(os.environ.get('SUPER_SECRET_TOKEN'))")
    assert "should-not-leak" not in r["stdout"]
    assert "None" in r["stdout"]


def test_output_truncation():
    r = run("print('x' * 200000)")
    assert "output truncated" in r["stdout"]
    assert len(r["stdout"].encode()) < 70000


def test_temp_dir_cleanup():
    before = set(glob.glob(os.path.join(tempfile.gettempdir(), "codelab-exec-*")))
    run("print('hi')")
    after = set(glob.glob(os.path.join(tempfile.gettempdir(), "codelab-exec-*")))
    assert after <= before


def test_memory_limit():
    # Allocating far beyond the 512MB RLIMIT_AS must fail, not OOM the host.
    r = run("x = bytearray(2_000_000_000); print(len(x))", timeout=10)
    assert r["status"] in ("failed", "timeout", "error")
    assert "2000000000" not in r["stdout"]


def test_missing_entrypoint():
    r = run_job("run", [{"path": "other.py", "content": "print(1)"}], [],
                "main.py", 5)
    assert r["status"] == "error" and "not found" in r["stderr"].lower()


def test_protected_files_not_present():
    # Candidate workspace contains only submitted files; no app secrets.
    r = run("import os; print(sorted(os.listdir('.')))")
    assert "main.py" in r["stdout"]
    assert ".env" not in r["stdout"]
