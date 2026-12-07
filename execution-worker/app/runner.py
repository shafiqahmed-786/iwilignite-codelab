"""Restricted execution runner — genuine harness/candidate process boundary.

Test execution uses THREE identities/processes:

* worker supervisor (this process; root in Compose only to drop
  privileges) — orchestrates, never executes candidate or test code;
* trusted harness process (dedicated harness UID) — runs trusted pytest
  and trusted assertions via app/trusted_runner.py (``python -I``).
  Candidate modules are NEVER imported into it; the candidate workspace
  is not on its sys.path at all;
* candidate runtime process (dedicated candidate UID per job) — the only
  place candidate code is imported/executed during tests, via a task
  adapter (JSON-lines RPC socketpair for library tasks, HTTP over a
  Unix-domain socket for the API task).

The harness asserts on serialized IPC responses / real HTTP responses.
Candidate code cannot inspect or modify the harness process, its pytest
plugin manager, hooks, globals, memory, environment, or result files —
the boundary is the operating system's, not a Python-level restriction.

Preserved protections: per-job UIDs, trusted tests harness-owned
read-only and hash-checked, protected random-name JUnit file in a
harness-owned directory, independent result validation in worker and
backend (zero/count/name/exit/summary), bounded output collection for
every process, rlimits, timeouts with process-group kill, post-job
detached-process sweep for both job UIDs, scrubbed environments,
path/symlink validation, temp-dir cleanup, and a per-job network
namespace for BOTH the candidate runtime and the trusted harness
(CANDIDATE_NETNS=auto|required|off, default auto): a dedicated
single-threaded launcher (app/launcher.py, spawned WITHOUT preexec_fn
because the supervisor is multithreaded) unshares
CLONE_NEWNET, leaving it with no routes and loopback down — no
internet, DNS, backend/database/worker TCP, metadata endpoint, or
other-candidate reachability. IPC is unaffected: the RPC socketpair is
inherited by fd and the Task 3 pathname Unix socket is filesystem
based, both namespace-independent (abstract Unix sockets, by contrast,
are per-netns and cannot cross). If unshare fails: mode=required makes
the job error without running networked; mode=auto continues and
reports netns_isolated=false. Under Compose the worker container
itself additionally runs network_mode: none (backend reaches it over
a shared Unix socket), so even a failed unshare has no network. When the worker is not root
(local dev) UID separation is reduced but the process boundary — the
critical property — still holds. See docs/security.md.
"""
from __future__ import annotations

import hashlib
import os
import re
import secrets
import select
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import xml.etree.ElementTree as ET

RESERVED_FILENAMES = {"conftest.py", "sitecustomize.py", "usercustomize.py"}
MAX_FILE_BYTES = 256 * 1024
MAX_TOTAL_BYTES = 2 * 1024 * 1024
MAX_OUTPUT_BYTES = 64 * 1024
MEMORY_LIMIT_BYTES = 512 * 1024 * 1024
_APP_DIR = os.path.dirname(os.path.abspath(__file__))
TRUSTED_RUNNER = os.path.join(_APP_DIR, "trusted_runner.py")
AGENT_RUNNER = os.path.join(_APP_DIR, "candidate_agent_runner.py")
LAUNCHER = os.path.join(_APP_DIR, "launcher.py")

# --- UID pools -------------------------------------------------------------
# Each concurrent job gets its own candidate UID and harness UID so the
# post-job sweep can kill detached processes of exactly that job, and so
# harness and candidate can never signal or inspect each other. Numeric
# UIDs need no passwd entries.
_CANDIDATE_UID_BASE = int(os.environ.get("CANDIDATE_UID_BASE", "10002"))
_HARNESS_UID_BASE = int(os.environ.get("HARNESS_UID_BASE", "10102"))
_UID_POOL_SIZE = 8
_uid_lock = threading.Lock()
_uid_in_use: set[int] = set()


def uid_separation_available() -> bool:
    """True when jobs can run under different UIDs than the worker."""
    return os.geteuid() == 0 and _CANDIDATE_UID_BASE != 0


def _allocate_uid(base: int) -> int | None:
    if not uid_separation_available():
        return None
    with _uid_lock:
        for offset in range(_UID_POOL_SIZE):
            uid = base + offset
            if uid not in _uid_in_use:
                _uid_in_use.add(uid)
                return uid
    return None


def _release_uid(uid: int | None) -> None:
    if uid is not None:
        with _uid_lock:
            _uid_in_use.discard(uid)


# --- per-job network namespace ---------------------------------------------
# CANDIDATE_NETNS: required (default; per-job netns mandatory, job
# fails before candidate code runs if unshare fails). 'auto' is a
# legacy alias treated as required — NO shared-netns fallback.
# 'off' is test-only and must never be used in deployment.
_NETNS_EXIT = 126  # child exit code when required netns could not be created


def netns_mode() -> str:
    mode = os.environ.get("CANDIDATE_NETNS", "required").strip().lower()
    if mode == "auto":
        return "required"  # legacy alias, fail closed
    return mode if mode in ("required", "off") else "required"


_netns_probe_cache: bool | None = None


def netns_available() -> bool:
    """Probe (once) whether CLONE_NEWNET unshare works, via the launcher
    in a fresh single-threaded subprocess (never fork in this
    multithreaded supervisor)."""
    global _netns_probe_cache
    if netns_mode() == "off":
        return False
    if _netns_probe_cache is not None:
        return _netns_probe_cache
    try:
        # Full mandatory sequence: netns + lo + no_new_privs + cap drop
        # + groups/gid/uid + rlimits + fd closure, via real launcher.
        result = subprocess.run(
            [sys.executable, LAUNCHER, "--netns", "required",
             "--uid", str(_CANDIDATE_UID_BASE), "--gid",
             str(_CANDIDATE_UID_BASE), "--cwd", "/tmp",
             "--rlimit-cpu", "5", "--", "/bin/true"],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, timeout=10)
        ok = result.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        ok = False
    _netns_probe_cache = ok
    return ok


class PathValidationError(ValueError):
    pass


def validate_relative_path(path: str) -> str:
    if not path or len(path) > 300:
        raise PathValidationError(f"Invalid path: {path!r}")
    if "\\" in path or path.startswith("/") or "\x00" in path:
        raise PathValidationError(f"Invalid path: {path!r}")
    if any(ord(c) < 32 for c in path):
        raise PathValidationError(f"Invalid path: {path!r}")
    parts = path.split("/")
    if any(part in ("", ".", "..") for part in parts):
        raise PathValidationError(f"Invalid path: {path!r}")
    return path


def _write_files(base: str, files: list[dict], *, exclude_reserved: bool) -> None:
    """Write files under base, refusing symlink components (O_NOFOLLOW)."""
    total = 0
    for f in files:
        path = validate_relative_path(f["path"])
        content = f.get("content") or ""
        if exclude_reserved and os.path.basename(path) in RESERVED_FILENAMES:
            continue  # silently drop attempts to plant harness hooks
        data = content.encode("utf-8", "replace")
        if len(data) > MAX_FILE_BYTES:
            raise PathValidationError(f"File too large: {path}")
        total += len(data)
        if total > MAX_TOTAL_BYTES:
            raise PathValidationError("Total submission size limit exceeded")
        dest = os.path.join(base, path)
        parent = os.path.dirname(dest)
        os.makedirs(parent, exist_ok=True)
        # No component of the destination may be a symlink.
        rel = os.path.relpath(dest, base)
        cursor = base
        for part in rel.split(os.sep):
            cursor = os.path.join(cursor, part)
            if os.path.islink(cursor):
                raise PathValidationError(f"Symlink in path: {path}")
        fd = os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_TRUNC
                     | getattr(os, "O_NOFOLLOW", 0), 0o644)
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)


def _chown_tree(root: str, uid: int) -> None:
    for dirpath, dirnames, filenames in os.walk(root):
        os.chown(dirpath, uid, uid)
        for name in filenames:
            p = os.path.join(dirpath, name)
            if not os.path.islink(p):
                os.chown(p, uid, uid)


def _make_read_only_tree(root: str, dir_mode=0o555, file_mode=0o444) -> None:
    for dirpath, dirnames, filenames in os.walk(root):
        os.chmod(dirpath, dir_mode)
        for name in filenames:
            os.chmod(os.path.join(dirpath, name), file_mode)
    os.chmod(root, dir_mode)


def _hash_tree(root: str) -> str:
    h = hashlib.sha256()
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames.sort()
        for name in sorted(filenames):
            p = os.path.join(dirpath, name)
            h.update(os.path.relpath(p, root).encode())
            with open(p, "rb") as fh:
                h.update(fh.read())
    return h.hexdigest()


# --- bounded output -------------------------------------------------------

class _BoundedReader(threading.Thread):
    """Drain a pipe fully but retain only the first MAX_OUTPUT_BYTES."""

    def __init__(self, stream):
        super().__init__(daemon=True)
        self._fd = stream.fileno()
        self.retained = bytearray()
        self.total = 0

    def run(self) -> None:
        try:
            while True:
                chunk = os.read(self._fd, 8192)
                if not chunk:
                    break
                self.total += len(chunk)
                room = MAX_OUTPUT_BYTES - len(self.retained)
                if room > 0:
                    self.retained.extend(chunk[:room])
                # Beyond the cap: keep draining, discard. Memory stays
                # bounded no matter how much the candidate prints.
        except OSError:
            pass

    def text(self) -> str:
        out = bytes(self.retained).decode("utf-8", "replace")
        if self.total > MAX_OUTPUT_BYTES:
            out += (f"\n... [output truncated at 64KB; "
                    f"{self.total} bytes produced]")
        return out




_PROXY_VARS = ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY",
               "all_proxy", "ALL_PROXY", "ftp_proxy", "FTP_PROXY",
               "no_proxy", "NO_PROXY")


def _base_env(home: str, tmpdir: str) -> dict:
    # Whitelist construction: proxy variables (and every other inherited
    # variable) are absent by design, never copied through.
    env = {
        "PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"),
        "HOME": home,
        "TMPDIR": tmpdir,
        "LANG": "C.UTF-8",
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONNOUSERSITE": "1",
    }
    for var in _PROXY_VARS:
        env.pop(var, None)
    return env


def _sweep_uid_processes(candidate_uid: int | None) -> None:
    """Kill detached processes left behind by a job UID.

    Runs before results are read so a background process cannot rewrite
    the JUnit file after pytest exits.
    """
    if candidate_uid is None:
        return
    for pid_name in os.listdir("/proc"):
        if not pid_name.isdigit():
            continue
        pid = int(pid_name)
        if pid == os.getpid():
            continue
        try:
            with open(f"/proc/{pid}/status", encoding="utf-8") as fh:
                for line in fh:
                    if line.startswith("Uid:"):
                        if int(line.split()[1]) == candidate_uid:
                            os.kill(pid, signal.SIGKILL)
                        break
        except (OSError, ValueError, IndexError):
            continue


# --- result parsing + independent validation ------------------------------

def _parse_junit(xml_path: str, duration_ms: int) -> dict | None:
    tests = []
    total = passed = failed = skipped = 0
    try:
        root = ET.parse(xml_path).getroot()
    except (ET.ParseError, OSError):
        return None
    for case in root.iter("testcase"):
        name = case.get("name", "unknown")
        classname = case.get("classname", "")
        full = f"{classname}::{name}" if classname else name
        try:
            case_ms = int(float(case.get("time", "0")) * 1000)
        except ValueError:
            case_ms = 0
        status, message = "passed", ""
        for tag, st in (("failure", "failed"), ("error", "error"),
                        ("skipped", "skipped")):
            el = case.find(tag)
            if el is not None:
                status = st
                message = (el.get("message") or el.text or "")[:2000]
                break
        total += 1
        if status == "passed":
            passed += 1
        elif status == "skipped":
            skipped += 1
        else:
            failed += 1
        tests.append({"name": full, "status": status, "message": message,
                      "duration_ms": case_ms})
    return {"total": total, "passed": passed, "failed": failed,
            "skipped": skipped, "duration_ms": duration_ms, "tests": tests}


def _bare_test_name(name: str) -> str:
    """'mod.Class::test_x[param]' -> 'test_x'."""
    bare = name.rsplit("::", 1)[-1]
    return bare.split("[", 1)[0]


_SUMMARY_RE = re.compile(
    r"(\d+) (passed|failed|error|errors|skipped|deselected|xfailed|xpassed)")


def _stdout_summary_counts(stdout: str) -> dict | None:
    """Counts from pytest's final summary line, if present."""
    summary = None
    for line in stdout.splitlines():
        if " in " in line and ("passed" in line or "failed" in line
                                or "error" in line):
            counts = {}
            for num, kind in _SUMMARY_RE.findall(line):
                counts["failed" if kind.startswith("error") else kind] = \
                    counts.get("failed" if kind.startswith("error") else kind, 0) \
                    + int(num)
            if counts:
                summary = counts  # keep the LAST summary-shaped line
    return summary


def validate_test_results(results: dict | None, exit_code: int | None,
                          stdout: str, expected_count: int | None,
                          expected_names: list[str] | None) -> str | None:
    """Return a validation error string, or None if results are trusted."""
    if results is None:
        return "trusted test run produced no parseable JUnit results"
    total, passed, failed = results["total"], results["passed"], results["failed"]
    if total == 0:
        return "zero tests executed; refusing to trust empty results"
    if expected_count is not None and total != expected_count:
        return (f"test count mismatch: expected {expected_count} trusted "
                f"tests, results contain {total}")
    if expected_names:
        got = {_bare_test_name(t["name"]) for t in results["tests"]}
        want = {_bare_test_name(n) for n in expected_names}
        if got != want:
            return ("test name mismatch: results do not match the trusted "
                    f"suite (missing={sorted(want - got)}, "
                    f"unexpected={sorted(got - want)})")
    # pytest exit codes: 0=all passed, 1=tests failed, 5=no tests collected.
    if exit_code == 5:
        return "pytest collected no tests"
    if exit_code == 0 and failed > 0:
        return "pytest exit code 0 but JUnit reports failures"
    if exit_code not in (0, 1) and failed == 0 and passed == total:
        return f"pytest exit code {exit_code} but JUnit reports all passed"
    summary = _stdout_summary_counts(stdout)
    if summary is not None:
        if summary.get("passed", 0) != passed or \
                summary.get("failed", 0) != failed:
            return ("pytest stdout summary does not match JUnit results "
                    f"(stdout={summary}, junit passed={passed} failed={failed})")
    return None


def _empty_results(duration_ms: int, error: str) -> dict:
    return {"total": 0, "passed": 0, "failed": 0, "skipped": 0,
            "duration_ms": duration_ms, "tests": [],
            "valid": False, "validation_error": error}


def _spawn(cmd, *, cwd, env, timeout_seconds, uid, pass_fds=()):
    """Spawn a job process via the dedicated launcher; returns
    (proc, out, err, netns_isolated).

    The supervisor is multithreaded, so NO preexec_fn is used anywhere:
    a plain Popen starts app/launcher.py (single-threaded), which does
    netns unshare, rlimits, no_new_privs, UID/GID drop, fd closing,
    then execve()s the job. close_fds=True (explicit): the launcher
    inherits only stdio, the RPC socketpair fd when passed, and the
    netns status pipe write-end (closed by the launcher before exec).
    """
    status_r, status_w = os.pipe()
    os.set_inheritable(status_w, True)
    launcher_cmd = [sys.executable, LAUNCHER,
                    "--netns", netns_mode(),
                    "--cwd", cwd,
                    "--umask", "0077",
                    "--rlimit-cpu", str(timeout_seconds + 2),
                    "--rlimit-as", str(MEMORY_LIMIT_BYTES),
                    "--status-fd", str(status_w)]
    if uid is not None:
        launcher_cmd += ["--uid", str(uid), "--gid", str(uid)]
    for fd in pass_fds:
        launcher_cmd += ["--allow-fd", str(fd)]
    if os.environ.get("CODELAB_FORCE_NETNS_FAILURE") == "1":
        launcher_cmd.append("--simulate-netns-failure")  # test hook
    _sim = os.environ.get("CODELAB_LAUNCHER_SIMULATE_FAILURE", "")
    if _sim in ("prctl", "rlimit", "uid", "gid", "groups", "netns",
                "capdrop", "fdclose"):
        launcher_cmd += ["--simulate-failure", _sim]  # test hook
    launcher_cmd += ["--"] + list(cmd)
    try:
        proc = subprocess.Popen(
            launcher_cmd, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            start_new_session=True, close_fds=True,
            pass_fds=tuple(pass_fds) + (status_w,),
        )
    except BaseException:
        os.close(status_r)
        os.close(status_w)
        raise
    os.close(status_w)
    # The status byte is written by the launcher before exec, so it is
    # already available (or the launcher died and we see EOF).
    netns_isolated = False
    try:
        ready, _, _ = select.select([status_r], [], [], max(10, timeout_seconds))
        if ready:
            netns_isolated = os.read(status_r, 1) == b"1"
    except OSError:
        pass
    os.close(status_r)
    out_reader = _BoundedReader(proc.stdout)
    err_reader = _BoundedReader(proc.stderr)
    out_reader.start()
    err_reader.start()
    return proc, out_reader, err_reader, netns_isolated


def _kill_group(proc) -> None:
    if proc.poll() is None:
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            try:
                proc.kill()
            except ProcessLookupError:
                pass
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        pass


def _write_protected_copy(src_path: str, dest: str, mode: int) -> None:
    with open(src_path, "rb") as src:
        data = src.read()
    fd = os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)
    with os.fdopen(fd, "wb") as dst:
        dst.write(data)
    os.chmod(dest, mode)  # explicit: umask must not narrow it


def _write_text_protected(dest: str, content: str, mode: int) -> None:
    fd = os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)
    with os.fdopen(fd, "w", encoding="utf-8") as dst:
        dst.write(content)
    os.chmod(dest, mode)


def run_job(mode: str, files: list[dict], test_files: list[dict],
            entrypoint: str | None, timeout_seconds: int,
            expected_test_count: int | None = None,
            expected_test_names: list[str] | None = None,
            candidate_agent: dict | None = None) -> dict:
    """Execute one job. Returns the worker response dict. Always cleans up.

    Test mode REQUIRES a candidate_agent ({kind: rpc|http-uds, content}):
    there is deliberately no code path that imports candidate modules
    into the trusted harness process.
    """
    timeout_seconds = max(1, min(30, int(timeout_seconds)))
    started = time.monotonic()

    def elapsed() -> int:
        return int((time.monotonic() - started) * 1000)

    if mode == "test" and not candidate_agent:
        return {"status": "error", "stdout": "",
                "stderr": "candidate agent required for process-separated "
                          "test execution",
                "exit_code": None, "duration_ms": elapsed(),
                "test_results": None, "netns_isolated": False}

    candidate_uid = _allocate_uid(_CANDIDATE_UID_BASE)
    harness_uid = _allocate_uid(_HARNESS_UID_BASE) if mode == "test" else None
    if uid_separation_available() and (
            candidate_uid is None or (mode == "test" and harness_uid is None)):
        _release_uid(candidate_uid)
        _release_uid(harness_uid)
        return {"status": "error", "stdout": "",
                "stderr": "Execution worker busy (UID pool exhausted)",
                "exit_code": None, "duration_ms": elapsed(),
                "test_results": None, "netns_isolated": False}

    workdir = tempfile.mkdtemp(prefix="codelab-exec-")
    workspace = os.path.join(workdir, "workspace")
    scratch = os.path.join(workspace, ".scratch")
    trusted = os.path.join(workdir, "trusted-tests")
    results_dir = os.path.join(workdir, "results")
    harness_home = os.path.join(workdir, "harness-home")
    agent_dir = os.path.join(workdir, "agent")
    shared_dir = os.path.join(workdir, "shared")
    junit_path = os.path.join(results_dir, f"junit-{secrets.token_hex(16)}.xml")
    trusted_hash = None
    procs = []
    rpc_sockets = []
    try:
        os.chmod(workdir, 0o711)  # traverse-only for job UIDs
        os.makedirs(workspace)
        os.makedirs(scratch)
        _write_files(workspace, files, exclude_reserved=True)
        if candidate_uid is not None:
            _chown_tree(workspace, candidate_uid)
            os.chmod(workspace, 0o700)

        if mode == "run":
            entry = validate_relative_path(entrypoint or "main.py")
            entry_abs = os.path.join(workspace, entry)
            if not os.path.isfile(entry_abs) or os.path.islink(entry_abs):
                return {"status": "error", "stdout": "",
                        "stderr": f"Entrypoint not found: {entry}",
                        "exit_code": None, "duration_ms": elapsed(),
                        "test_results": None, "netns_isolated": False}
            env = _base_env(workspace, scratch)
            env["PYTHONPATH"] = workspace
            proc, out_r, err_r, netns_isolated = _spawn(
                [sys.executable, entry_abs], cwd=workspace, env=env,
                timeout_seconds=timeout_seconds, uid=candidate_uid)
            procs.append(proc)
            if netns_mode() != "off" and not netns_isolated:
                _kill_group(proc)
                return {"status": "error", "stdout": "",
                        "stderr": "network namespace isolation required "
                                  "but unavailable; refusing to run "
                                  "candidate code networked",
                        "exit_code": None, "duration_ms": elapsed(),
                        "test_results": None, "netns_isolated": False}
            timed_out = False
            try:
                proc.wait(timeout=timeout_seconds)
            except subprocess.TimeoutExpired:
                timed_out = True
                _kill_group(proc)
            _sweep_uid_processes(candidate_uid)
            out_r.join(timeout=2)
            err_r.join(timeout=2)
            return {"status": "timeout" if timed_out else
                    ("completed" if proc.returncode == 0 else "failed"),
                    "stdout": out_r.text(), "stderr": err_r.text(),
                    "exit_code": None if timed_out else proc.returncode,
                    "duration_ms": elapsed(), "test_results": None,
                    "netns_isolated": netns_isolated}

        # ---- test mode: trusted harness + candidate runtime --------------
        kind = candidate_agent.get("kind")
        if kind not in ("rpc", "http-uds"):
            return {"status": "error", "stdout": "",
                    "stderr": f"Unknown candidate agent kind: {kind!r}",
                    "exit_code": None, "duration_ms": elapsed(),
                    "test_results": None, "netns_isolated": False}

        os.makedirs(trusted)
        os.makedirs(results_dir)
        os.makedirs(harness_home)
        os.makedirs(agent_dir)
        os.makedirs(shared_dir)
        _write_files(trusted, test_files, exclude_reserved=False)
        if harness_uid is not None:
            _chown_tree(trusted, harness_uid)
            _chown_tree(harness_home, harness_uid)
            os.chown(results_dir, harness_uid, harness_uid)
        # Trusted tests: harness-owned, read-only, candidate cannot read.
        _make_read_only_tree(trusted, dir_mode=0o500, file_mode=0o400)
        trusted_hash = _hash_tree(trusted)
        os.chmod(results_dir, 0o700)
        os.chmod(harness_home, 0o700)
        fd = os.open(junit_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        os.close(fd)
        os.chmod(junit_path, 0o600)
        if harness_uid is not None:
            os.chown(junit_path, harness_uid, harness_uid)

        # Agent + runners: supervisor-owned, read-only for job UIDs.
        os.chmod(agent_dir, 0o711)
        adapter_path = os.path.join(agent_dir, "adapter.py")
        _write_text_protected(adapter_path, candidate_agent.get("content", ""),
                              0o444)
        agent_runner_copy = os.path.join(agent_dir, "candidate_agent_runner.py")
        _write_protected_copy(AGENT_RUNNER, agent_runner_copy, 0o555)
        harness_runner_copy = os.path.join(agent_dir, "trusted_runner.py")
        _write_protected_copy(TRUSTED_RUNNER, harness_runner_copy, 0o555)

        # Shared dir only for the HTTP Unix socket (task 3).
        if candidate_uid is not None:
            os.chown(shared_dir, candidate_uid, candidate_uid)
        os.chmod(shared_dir, 0o711)
        uds_path = os.path.join(shared_dir, "candidate.sock")

        candidate_env = _base_env(workspace, scratch)
        candidate_env["PYTHONPATH"] = workspace
        harness_env = _base_env(harness_home, harness_home)
        harness_env["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
        # Deliberately NO PYTHONPATH / workspace path for the harness.

        pass_fds_candidate: tuple = ()
        pass_fds_harness: tuple = ()
        if kind == "rpc":
            harness_sock, candidate_sock = socket.socketpair()
            rpc_sockets = [harness_sock, candidate_sock]
            for sock in rpc_sockets:
                sock.set_inheritable(True)
            candidate_env["CODELAB_RPC_FD"] = str(candidate_sock.fileno())
            harness_env["CODELAB_RPC_FD"] = str(harness_sock.fileno())
            pass_fds_candidate = (candidate_sock.fileno(),)
            pass_fds_harness = (harness_sock.fileno(),)
            candidate_cmd = [sys.executable, "-I", agent_runner_copy,
                             "--adapter", adapter_path,
                             "--workspace", workspace]
        else:  # http-uds
            candidate_env["CODELAB_CANDIDATE_UDS"] = uds_path
            candidate_env["CODELAB_WORKSPACE"] = workspace
            candidate_env["NOTES_DATABASE_URL"] = \
                "sqlite:///" + os.path.join(scratch, "notes.db")
            harness_env["CODELAB_CANDIDATE_UDS"] = uds_path
            candidate_cmd = [sys.executable, "-I", adapter_path]

        try:
            cand_proc, cand_out, cand_err, cand_netns = _spawn(
                candidate_cmd, cwd=workspace, env=candidate_env,
                timeout_seconds=timeout_seconds, uid=candidate_uid,
                pass_fds=pass_fds_candidate)
            procs.append(cand_proc)
            if kind == "rpc":
                candidate_sock.close()  # only the candidate child holds it
            harness_proc, har_out, har_err, harness_netns = _spawn(
                [sys.executable, "-I", harness_runner_copy,
                 "--trusted", trusted, "--junit", junit_path],
                cwd=harness_home, env=harness_env,
                timeout_seconds=timeout_seconds, uid=harness_uid,
                pass_fds=pass_fds_harness)
            procs.append(harness_proc)
            if kind == "rpc":
                harness_sock.close()
            netns_isolated = cand_netns and harness_netns
            if netns_mode() != "off" and not netns_isolated:
                _kill_group(cand_proc)
                _kill_group(harness_proc)
                _sweep_uid_processes(candidate_uid)
                _sweep_uid_processes(harness_uid)
                return {"status": "error", "stdout": "",
                        "stderr": "network namespace isolation required "
                                  "but unavailable for "
                                  + ("candidate runtime"
                                     if not cand_netns else "trusted harness")
                                  + "; refusing to run networked",
                        "exit_code": None, "duration_ms": elapsed(),
                        "test_results": None, "netns_isolated": False}
        except OSError as exc:
            return {"status": "error", "stdout": "",
                    "stderr": f"Failed to start execution processes: {exc}",
                    "exit_code": None, "duration_ms": elapsed(),
                    "test_results": None, "netns_isolated": False}

        timed_out = False
        try:
            harness_proc.wait(timeout=timeout_seconds)
        except subprocess.TimeoutExpired:
            timed_out = True
            _kill_group(harness_proc)
        # Harness done (or timed out): stop the candidate runtime, then
        # sweep detached processes of BOTH job UIDs before reading results.
        _kill_group(cand_proc)
        _sweep_uid_processes(candidate_uid)
        _sweep_uid_processes(harness_uid)
        for reader in (har_out, har_err, cand_out, cand_err):
            reader.join(timeout=2)
        duration_ms = elapsed()
        stdout, stderr = har_out.text(), har_err.text()
        cand_output = (cand_out.text() + cand_err.text()).strip()
        if cand_output:
            stderr += f"\n[candidate runtime output]\n{cand_output}"

        parsed = _parse_junit(junit_path, duration_ms)
        if trusted_hash is not None and _hash_tree(trusted) != trusted_hash:
            validation_error = "trusted test files were modified during the run"
            test_results = parsed or _empty_results(duration_ms, validation_error)
        else:
            validation_error = validate_test_results(
                parsed, None if timed_out else harness_proc.returncode, stdout,
                expected_test_count, expected_test_names)
            test_results = parsed or _empty_results(
                duration_ms, validation_error or "no results")
        test_results["valid"] = validation_error is None
        test_results["validation_error"] = validation_error
        if validation_error:
            stderr += f"\n[result validation failed: {validation_error}]"

        if timed_out:
            status = "timeout"
        elif validation_error:
            status = "error"
        elif harness_proc.returncode == 0:
            status = "completed"
        else:
            status = "failed"
        return {"status": status, "stdout": stdout, "stderr": stderr,
                "exit_code": None if timed_out else harness_proc.returncode,
                "duration_ms": duration_ms, "test_results": test_results,
                "netns_isolated": netns_isolated}
    except PathValidationError as exc:
        return {"status": "error", "stdout": "", "stderr": str(exc),
                "exit_code": None, "duration_ms": elapsed(),
                "test_results": None, "netns_isolated": False}
    finally:
        for proc in procs:
            _kill_group(proc)
        for sock in rpc_sockets:
            try:
                sock.close()
            except OSError:
                pass
        _release_uid(candidate_uid)
        _release_uid(harness_uid)
        for dirpath, dirnames, filenames in os.walk(workdir):
            try:
                os.chmod(dirpath, 0o755)
            except OSError:
                pass
        shutil.rmtree(workdir, ignore_errors=True)
