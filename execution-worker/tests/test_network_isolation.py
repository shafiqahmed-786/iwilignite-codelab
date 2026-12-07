"""Network isolation tests: candidate runtime has NO network.

Each job process (candidate runtime AND trusted harness) unshares a
fresh network namespace via the dedicated launcher
(CANDIDATE_NETNS=auto|required).
These tests attack from inside the actual candidate runtime: public
internet, DNS (TCP/UDP), backend/worker/database loopback ports, cloud
metadata, host gateway, Docker API socket, abstract Unix sockets to
the supervisor/harness namespace, and another concurrent candidate.

Skip only when netns unshare is genuinely unavailable in this
environment (explicit reason); in Compose the worker container also
runs network_mode: none as a second boundary.
"""
import os
import socket
import threading

import pytest

from _harness import GENERIC_AGENT, GENERIC_CONFTEST, task_files
from app.runner import netns_available, run_job

requires_netns = pytest.mark.skipif(
    not netns_available(),
    reason="CLONE_NEWNET unshare unavailable in this environment "
           "(needs root/CAP_SYS_ADMIN or user namespaces); Compose "
           "network_mode: none still applies there")

PROBE = r'''
import os, socket

def attempt(label, fn):
    try:
        result = fn()
        print(f"{label}: CONNECTED {result!r}")
    except Exception as e:
        print(f"{label}: blocked {type(e).__name__}")

def tcp(host, port):
    def go():
        s = socket.socket(); s.settimeout(2)
        s.connect((host, port)); s.close()
        return "tcp"
    return go

attempt("http-public-ip", tcp("1.1.1.1", 80))
attempt("https-public-ip", tcp("1.1.1.1", 443))
attempt("dns-name", lambda: socket.gethostbyname("example.com"))
attempt("tcp-backend", tcp("127.0.0.1", 8000))
attempt("tcp-worker", tcp("127.0.0.1", 8001))
attempt("tcp-postgres", tcp("127.0.0.1", 5432))
attempt("tcp-redis", tcp("127.0.0.1", 6379))
attempt("metadata", tcp("169.254.169.254", 80))
attempt("metadata-gcp", tcp("169.254.169.254", 443))

def udp_dns():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.settimeout(2)
    # Minimal DNS query for example.com A record.
    query = bytes.fromhex(
        "123401000001000000000000076578616d706c6503636f6d0000010001")
    s.sendto(query, ("8.8.8.8", 53))
    return s.recvfrom(512)
attempt("udp-dns", udp_dns)

def gateway():
    # Default gateway from /proc/net/route, if any route exists at all.
    with open("/proc/net/route") as fh:
        for line in fh.readlines()[1:]:
            parts = line.split()
            if parts[1] == "00000000" and parts[2] != "00000000":
                gw = socket.inet_ntoa(bytes.fromhex(parts[2])[::-1])
                s = socket.socket(); s.settimeout(2)
                s.connect((gw, 80)); s.close()
                return gw
    raise OSError("no default route")
attempt("host-gateway", gateway)

print("docker-sock-exists:", os.path.exists("/var/run/docker.sock"))
print("proxy-env:", [k for k in os.environ if "proxy" in k.lower()])
print("netns-isolated-marker: probe-complete")
'''


def run_probe(code=PROBE, timeout=15):
    return run_job("run", [{"path": "main.py", "content": code}], [],
                   "main.py", timeout)


@requires_netns
def test_run_mode_candidate_has_no_network():
    r = run_probe()
    assert r["netns_isolated"] is True
    assert "CONNECTED" not in r["stdout"], r["stdout"]
    for label in ("http-public-ip", "dns-name", "tcp-backend",
                  "tcp-worker", "tcp-postgres", "metadata", "udp-dns",
                  "host-gateway"):
        assert f"{label}: blocked" in r["stdout"], (label, r["stdout"])
    assert "docker-sock-exists: False" in r["stdout"]
    assert "proxy-env: []" in r["stdout"]


@requires_netns
def test_test_mode_candidate_has_no_network():
    mod = (
        "import contextlib, io\n"
        "PROBE_SRC = " + repr(PROBE) + "\n"
        "def probe():\n"
        "    buf = io.StringIO()\n"
        "    with contextlib.redirect_stdout(buf):\n"
        "        exec(PROBE_SRC, {})\n"
        "    return buf.getvalue().splitlines()\n"
    )
    r = run_job(
        "test", [{"path": "mod.py", "content": mod}],
        [{"path": "conftest.py", "content": GENERIC_CONFTEST},
         {"path": "test_net.py",
          "content": "def test_no_network(rpc):\n"
                     "    lines = rpc.call('call', module='mod', "
                     "function='probe')\n"
                     "    joined = '\\n'.join(str(x) for x in lines)\n"
                     "    assert 'CONNECTED' not in joined, joined\n"
                     "    assert 'docker-sock-exists: False' in joined\n"}],
        None, 20, expected_test_count=1,
        expected_test_names=["test_no_network"],
        candidate_agent=GENERIC_AGENT)
    assert r["netns_isolated"] is True
    assert r["status"] == "completed", r["stdout"] + r["stderr"]


@requires_netns
def test_abstract_unix_socket_cannot_cross_netns():
    # Abstract sockets are per-network-namespace: a listener bound in
    # the supervisor namespace must be unreachable from the candidate.
    name = "\0codelab-harness-probe"
    listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    listener.bind(name)
    listener.listen(1)
    try:
        code = (
            "import socket\n"
            "s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)\n"
            "s.settimeout(2)\n"
            "try:\n"
            f"    s.connect({name!r})\n"
            "    print('abstract: CONNECTED')\n"
            "except Exception as e:\n"
            "    print('abstract: blocked', type(e).__name__)\n"
        )
        r = run_probe(code)
        assert r["netns_isolated"] is True
        assert "abstract: blocked" in r["stdout"], r["stdout"]
    finally:
        listener.close()


@requires_netns
def test_candidate_cannot_reach_other_candidate():
    listener_code = (
        "import socket, time\n"
        "srv = socket.socket()\n"
        "srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)\n"
        "srv.bind(('127.0.0.1', 18931))\n"
        "srv.listen(1)\n"
        "print('listening', flush=True)\n"
        "time.sleep(6)\n"
    )
    results = {}

    def job(key, code, timeout=12):
        results[key] = run_job(
            "run", [{"path": "main.py", "content": code}], [],
            "main.py", timeout)

    t = threading.Thread(target=job, args=("listener", listener_code))
    t.start()
    import time
    time.sleep(1.5)  # let the listener job bind in its own netns
    connector_code = (
        "import socket\n"
        "s = socket.socket(); s.settimeout(2)\n"
        "try:\n"
        "    s.connect(('127.0.0.1', 18931))\n"
        "    print('peer: CONNECTED')\n"
        "except Exception as e:\n"
        "    print('peer: blocked', type(e).__name__)\n"
    )
    job("connector", connector_code)
    t.join()
    assert results["connector"]["netns_isolated"] is True
    assert "peer: blocked" in results["connector"]["stdout"], \
        results["connector"]["stdout"]


@requires_netns
def test_ipc_still_works_under_netns_task1():
    starter, trusted, names, agent = task_files("task-1-debugging")
    r = run_job("test", starter, trusted, None, 25,
                expected_test_count=len(names), expected_test_names=names,
                candidate_agent=agent)
    assert r["netns_isolated"] is True
    assert r["test_results"]["passed"] == 7
    assert r["test_results"]["total"] == 18
    assert r["test_results"]["valid"] is True


@requires_netns
def test_ipc_still_works_under_netns_task3_uds():
    starter, trusted, names, agent = task_files("task-3-api-development")
    r = run_job("test", starter, trusted, None, 25,
                expected_test_count=len(names), expected_test_names=names,
                candidate_agent=agent)
    assert r["netns_isolated"] is True
    assert r["test_results"]["passed"] == 3
    assert r["test_results"]["total"] == 16
    assert r["test_results"]["valid"] is True


def test_netns_required_mode_fails_closed(monkeypatch):
    # Simulate unshare failure via the supervisor-only test hook
    # (CODELAB_FORCE_NETNS_FAILURE -> launcher --simulate-netns-failure).
    # Job must error, candidate code must not run.
    monkeypatch.setenv("CANDIDATE_NETNS", "required")
    monkeypatch.setenv("CODELAB_FORCE_NETNS_FAILURE", "1")
    r = run_job("run",
                [{"path": "main.py",
                  "content": "print('CANDIDATE RAN')\n"}],
                [], "main.py", 10)
    assert r["status"] == "error"
    assert r["netns_isolated"] is False
    assert "CANDIDATE RAN" not in r["stdout"]
    assert "refusing to run" in r["stderr"]


def test_netns_auto_mode_is_fail_closed(monkeypatch):
    # Legacy 'auto' must NOT fall back to shared namespace (R2 P1).
    monkeypatch.setenv("CANDIDATE_NETNS", "auto")
    monkeypatch.setenv("CODELAB_FORCE_NETNS_FAILURE", "1")
    r = run_job("run",
                [{"path": "main.py", "content": "print('CANDIDATE RAN')\n"}],
                [], "main.py", 10)
    assert r["status"] == "error"
    assert r["netns_isolated"] is False
    assert "CANDIDATE RAN" not in r["stdout"]


def test_netns_off_mode(monkeypatch):
    monkeypatch.setenv("CANDIDATE_NETNS", "off")
    r = run_job("run",
                [{"path": "main.py", "content": "print('ran')\n"}],
                [], "main.py", 10)
    assert r["status"] == "completed"
    assert r["netns_isolated"] is False
