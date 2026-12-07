"""R2 P1: two concurrent candidate runtimes, independent netns.

No skip decorators: if namespace creation fails the job must fail
closed, which these tests would surface as failures, not skips.
"""
import os
import socket
import subprocess
import sys
import time

LAUNCHER = os.path.join(os.path.dirname(__file__), "..", "app", "launcher.py")
PORT = 18765

LISTENER = f"""
import os, socket, time
print("NS", os.readlink("/proc/self/ns/net"), flush=True)
tcp = socket.socket(); tcp.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
tcp.bind(("127.0.0.1", {PORT})); tcp.listen(1); tcp.settimeout(6)
udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
udp.bind(("127.0.0.1", {PORT})); udp.settimeout(6)
print("READY", flush=True)
try:
    conn, _ = tcp.accept(); conn.sendall(b"TCP-REACHED")
except Exception:
    print("TCP-NO-CONNECTION", flush=True)
try:
    data, addr = udp.recvfrom(64); udp.sendto(b"UDP-REACHED", addr)
except Exception:
    print("UDP-NO-DATAGRAM", flush=True)
"""

CONNECTOR = f"""
import os, socket
print("NS", os.readlink("/proc/self/ns/net"), flush=True)
# own loopback works independently
own = socket.socket(); own.bind(("127.0.0.1", {PORT})); own.listen(1)
own.settimeout(2)
c = socket.create_connection(("127.0.0.1", {PORT}), timeout=2)
conn, _ = own.accept(); print("OWN-LOOPBACK-OK", flush=True)
# Now close own listener and try to reach candidate A: must fail
# (in A's namespace the port is A's; here nothing should answer
# with A's payload).
own.close(); c.close(); conn.close()
try:
    s = socket.create_connection(("127.0.0.1", {PORT}), timeout=2)
    print("TCP-RESULT", s.recv(64), flush=True)
except Exception as e:
    print("TCP-BLOCKED", type(e).__name__, flush=True)
u = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); u.settimeout(2)
try:
    u.sendto(b"ping", ("127.0.0.1", {PORT}))
    print("UDP-RESULT", u.recvfrom(64)[0], flush=True)
except Exception as e:
    print("UDP-BLOCKED", type(e).__name__, flush=True)
for name, addr in [("EXTERNAL", ("8.8.8.8", 53)),
                   ("METADATA", ("169.254.169.254", 80)),
                   ("BACKEND", ("127.0.0.1", 8000))]:
    try:
        socket.create_connection(addr, timeout=2)
        print(name, "REACHED", flush=True)
    except Exception:
        print(name, "BLOCKED", flush=True)
try:
    socket.getaddrinfo("example.com", 80)
    print("DNS RESOLVED", flush=True)
except Exception:
    print("DNS BLOCKED", flush=True)
print("WORKER-SOCK", os.path.exists("/run/worker/worker.sock"), flush=True)
print("DOCKER-SOCK", os.path.exists("/var/run/docker.sock"), flush=True)
"""


def _spawn(script, uid):
    return subprocess.Popen(
        [sys.executable, LAUNCHER, "--netns", "required",
         "--uid", str(uid), "--gid", str(uid),
         "--", sys.executable, "-c", script],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)


def test_two_candidates_cannot_communicate():
    listener = _spawn(LISTENER, 10002)
    try:
        # wait for READY
        lines = []
        deadline = time.time() + 10
        while time.time() < deadline:
            line = listener.stdout.readline()
            if not line:
                break
            lines.append(line)
            if "READY" in line:
                break
        assert any("READY" in l for l in lines), lines
        connector = _spawn(CONNECTOR, 10003)
        out, err = connector.communicate(timeout=30)
        print('CONNECTOR STDERR:', err)
        lout, _ = listener.communicate(timeout=30)
        lout = "".join(lines) + lout
        print("LISTENER:\n", lout)
        print("CONNECTOR:\n", out)
        ns_a = [l for l in lout.splitlines() if l.startswith("NS ")][0]
        ns_b = [l for l in out.splitlines() if l.startswith("NS ")][0]
        assert ns_a != ns_b, (ns_a, ns_b)
        assert "OWN-LOOPBACK-OK" in out
        assert "TCP-BLOCKED" in out and "TCP-REACHED" not in out
        assert "UDP-BLOCKED" in out and "UDP-REACHED" not in out
        assert "TCP-NO-CONNECTION" in lout
        assert "UDP-NO-DATAGRAM" in lout
        assert "EXTERNAL BLOCKED" in out
        assert "METADATA BLOCKED" in out
        assert "DNS BLOCKED" in out
        assert "WORKER-SOCK False" in out
        assert "DOCKER-SOCK False" in out
    finally:
        if listener.poll() is None:
            listener.kill()


def test_netns_failure_never_runs_candidate(tmp_path):
    marker = tmp_path / "ran.txt"
    result = subprocess.run(
        [sys.executable, LAUNCHER, "--netns", "required",
         "--simulate-failure", "netns", "--uid", "10002",
         "--", sys.executable, "-c",
         f"open({str(marker)!r},'w').write('ran'); print('CANDIDATE RAN')"],
        capture_output=True, text=True, timeout=30)
    assert result.returncode != 0
    assert "CANDIDATE RAN" not in result.stdout
    assert not marker.exists()
