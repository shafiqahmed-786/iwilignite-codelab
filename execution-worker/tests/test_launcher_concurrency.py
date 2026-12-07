"""Launcher architecture + concurrency/soak regression tests.

The supervisor is multithreaded; job processes are spawned through the
single-threaded app/launcher.py with NO preexec_fn anywhere. These tests
prove simultaneous starts, repeated cycles, cleanup, fd hygiene, and a
mixed run/test soak all behave deterministically.
"""
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from _harness import task_files
from app.runner import run_job

APP_DIR = os.path.join(os.path.dirname(__file__), "..", "app")


def _run_job(i: int) -> dict:
    return run_job("run",
                   [{"path": "main.py",
                     "content": f"import os\nprint('job-{i}', os.getuid())\n"}],
                   [], "main.py", 15)


def test_no_preexec_fn_anywhere_in_worker_source():
    for name in os.listdir(APP_DIR):
        if name.endswith(".py"):
            src = open(os.path.join(APP_DIR, name)).read()
            # Mentions in comments/docstrings are fine; usage is not.
            assert not re.search(r"preexec_fn\s*=", src), name
            # os.fork is banned in the multithreaded supervisor; the
            # single-threaded launcher may fork for userns fallback.
            if name != "launcher.py":
                assert "os.fork(" not in src, name


def test_launcher_exists_and_is_single_threaded_design():
    src = open(os.path.join(APP_DIR, "launcher.py")).read()
    assert "CLONE_NEWNET" in src and "execve" in src
    assert "PR_SET_NO_NEW_PRIVS" in src
    assert "threading" not in src


def test_eight_simultaneous_job_starts():
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(_run_job, range(8)))
    for i, r in enumerate(results):
        assert r["status"] == "completed", r
        assert f"job-{i}" in r["stdout"]
        assert r["netns_isolated"] is True
    uids = {r["stdout"].split()[-1] for r in results}
    if os.geteuid() == 0:
        assert len(uids) == 8  # distinct candidate UID per concurrent job


def test_repeated_create_terminate_cycles():
    for i in range(10):
        r = _run_job(i)
        assert r["status"] == "completed" and f"job-{i}" in r["stdout"]


def test_timeout_cleanup_no_leaked_processes():
    r = run_job("run",
                [{"path": "main.py",
                  "content": "import subprocess, time\n"
                             "subprocess.Popen(['sleep', '60'])\n"
                             "time.sleep(60)\n"}],
                [], "main.py", 2)
    assert r["status"] == "timeout"
    time.sleep(0.5)
    # No sleep processes may survive (sweep by job UID / process group).
    survivors = []
    for pid in os.listdir("/proc"):
        if not pid.isdigit() or int(pid) == os.getpid():
            continue
        try:
            cmd = open(f"/proc/{pid}/cmdline", "rb").read()
            if cmd.startswith(b"sleep\x0060"):
                survivors.append(pid)
        except OSError:
            continue
    assert survivors == []


def test_supervisor_fd_count_stable():
    before = len(os.listdir("/proc/self/fd"))
    for i in range(6):
        assert _run_job(i)["status"] == "completed"
    after = len(os.listdir("/proc/self/fd"))
    assert after <= before + 2, f"fd leak: {before} -> {after}"


def test_candidate_sees_only_stdio_fds():
    r = run_job("run",
                [{"path": "main.py",
                  "content": "import os\nprint(sorted(os.listdir('/proc/self/fd')))\n"}],
                [], "main.py", 10)
    assert r["status"] == "completed", r
    fds = eval(r["stdout"].strip())  # list of fd name strings from candidate
    # 0,1,2 plus the transient listdir fd itself; nothing else.
    assert set(fds) <= {"0", "1", "2", "3"}, fds


def test_mixed_soak_three_rounds_six_concurrent():
    starter, trusted, names, agent = task_files("task-1-debugging")

    def test_job(_):
        return run_job("test", starter, trusted, None, 25,
                       expected_test_count=len(names),
                       expected_test_names=names, candidate_agent=agent)

    for round_no in range(3):
        with ThreadPoolExecutor(max_workers=6) as pool:
            run_futures = [pool.submit(_run_job, i) for i in range(3)]
            test_futures = [pool.submit(test_job, i) for i in range(3)]
            for i, f in enumerate(run_futures):
                r = f.result(timeout=60)
                assert r["status"] == "completed", (round_no, r)
                assert f"job-{i}" in r["stdout"]
            for f in test_futures:
                r = f.result(timeout=60)
                assert r["status"] == "failed", (round_no, r)
                assert r["test_results"]["passed"] == 7
                assert r["test_results"]["total"] == 18
                assert r["test_results"]["valid"] is True
                assert r["netns_isolated"] is True
