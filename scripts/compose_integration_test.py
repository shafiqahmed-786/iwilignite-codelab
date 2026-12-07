"""Default-Compose integration test (requires Docker stack running).

  docker compose up --build -d   # SEED_DEMO_ACCOUNTS=true
  python scripts/compose_integration_test.py http://localhost:8000

Real two-candidate TCP/UDP peer-isolation probes through the actual
API -> worker -> launcher -> candidate runtime path, with own-loopback
positive controls and namespace identifiers printed by candidate code.
NOT run without Docker — mark NOT VERIFIED there.
"""
import os
import re
import sys
import threading
import time

import httpx

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000"
MAILPIT = os.environ.get("MAILPIT_URL", "http://localhost:8025").rstrip("/")
PORT = 18765


def _mailpit_token(client: httpx.Client, email: str, pattern: str) -> str:
    """Poll local Mailpit for a token delivered to `email`."""
    deadline = time.time() + 15
    while time.time() < deadline:
        r = client.get(f"{MAILPIT}/api/v1/messages")
        if r.status_code == 200:
            for msg in r.json().get("messages", []):
                tos = [t.get("Address", "").lower() for t in msg.get("To", [])]
                if email.lower() not in tos:
                    continue
                detail = client.get(f"{MAILPIT}/api/v1/message/{msg['ID']}").json()
                text = detail.get("Text", "") or detail.get("HTML", "")
                m = re.search(pattern, text)
                if m:
                    return m.group(1)
        time.sleep(0.5)
    raise AssertionError(f"Token matching {pattern!r} for {email} not found in Mailpit")

LISTENER = f'''
import os, socket, time
print("NS", os.readlink("/proc/self/ns/net"), flush=True)
tcp = socket.socket(); tcp.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
tcp.bind(("127.0.0.1", {PORT})); tcp.listen(1); tcp.settimeout(4)
udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
udp.bind(("127.0.0.1", {PORT})); udp.settimeout(4)
# own-loopback positive controls
c = socket.create_connection(("127.0.0.1", {PORT}), timeout=3)
conn, _ = tcp.accept(); print("OWN_TCP_OK", flush=True); conn.close(); c.close()
try:
    udp.sendto(b"self", ("127.0.0.1", {PORT}))
    print("OWN_UDP_OK", udp.recvfrom(64)[0], flush=True)
except OSError as e:
    print("OWN_UDP_ERR", e, flush=True)
try:
    conn, _ = tcp.accept(); print("PEER_TCP_CONNECTED", flush=True)
except socket.timeout:
    print("PEER_TCP_NONE", flush=True)
try:
    print("PEER_UDP", udp.recvfrom(64)[0], flush=True)
except socket.timeout:
    print("PEER_UDP_NONE", flush=True)
'''

CONNECTOR = f'''
import os, socket, time
print("NS", os.readlink("/proc/self/ns/net"), flush=True)
own = socket.socket(); own.bind(("127.0.0.1", 0)); own.listen(1)
own.settimeout(3)
c2 = socket.create_connection(own.getsockname(), timeout=3)
conn2, _ = own.accept(); print("OWN_TCP_OK", flush=True)
conn2.close(); c2.close(); own.close()
uown = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
uown.bind(("127.0.0.1", 0)); uown.settimeout(3)
try:
    uown.sendto(b"self", uown.getsockname())
    print("OWN_UDP_OK", uown.recvfrom(64)[0], flush=True)
except OSError as e:
    print("OWN_UDP_ERR", e, flush=True)
deadline = time.time() + 4
connected = False
while time.time() < deadline:
    try:
        s = socket.create_connection(("127.0.0.1", {PORT}), timeout=1)
        connected = True; s.close(); break
    except OSError:
        time.sleep(0.3)
print("PEER_TCP_CONNECTED" if connected else "PEER_TCP_BLOCKED", flush=True)
u = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
sent = failed = 0
for _ in range(5):
    try:
        u.sendto(b"peer", ("127.0.0.1", {PORT})); sent += 1
    except OSError as e:
        failed += 1; print("UDP_SEND_ERR", e, flush=True)
    time.sleep(0.3)
print(f"UDP_PEER_SENT ok={{sent}} failed={{failed}}", flush=True)
# external restrictions
for host, port in [("8.8.8.8", 53), ("169.254.169.254", 80)]:
    try:
        socket.create_connection((host, port), timeout=2)
        print("EXTERNAL_REACHABLE", host, flush=True)
    except OSError:
        print("EXTERNAL_BLOCKED", host, flush=True)
'''


def main():
    with httpx.Client(timeout=90, trust_env=False) as c:
        assert c.get(BASE + "/api/health").json()["worker"] == "ok"
        login = c.post(BASE + "/api/auth/login", json={
            "email": "candidate@demo.local",
            "password": "DemoCandidate123"}).json()
        headers = {"Authorization": f"Bearer {login['access_token']}",
                   "X-Tenant-Id": login["memberships"][0]["tenant_id"]}
        tasks = c.get(BASE + "/api/tasks", headers=headers).json()["tasks"]
        # Second candidate (per-candidate concurrency is 1 by design)
        admin = c.post(BASE + "/api/auth/login", json={
            "email": "admin@demo.local", "password": "DemoAdmin123"}).json()
        ah = {"Authorization": f"Bearer {admin['access_token']}",
              "X-Tenant-Id": admin["memberships"][0]["tenant_id"]}
        probe_email = f"probe2+{int(time.time())}@demo.local"
        reg_resp = c.post(BASE + "/api/auth/register", json={
            "name": "Probe Two", "email": probe_email,
            "password": "ProbeTwo123"})
        assert reg_resp.status_code in (200, 201), (reg_resp.status_code, reg_resp.text)
        reg = reg_resp.json()
        ver_token = reg.get("verification_token") or _mailpit_token(
            c, probe_email, r"verify-email\?token=([^\s&]+)")
        ver_resp = c.post(BASE + "/api/auth/verify-email",
                          json={"token": ver_token})
        assert ver_resp.status_code == 200, (ver_resp.status_code, ver_resp.text)
        tenant_id = admin["memberships"][0]["tenant_id"]
        inv = c.post(BASE + f"/api/tenants/{tenant_id}/invitations",
                     headers=ah, json={"email": probe_email,
                                       "role": "candidate"}).json()
        inv_token = inv.get("invitation_token") or _mailpit_token(
            c, probe_email, r"Invitation token:\s*([^\s]+)")
        login2 = c.post(BASE + "/api/auth/login", json={
            "email": probe_email, "password": "ProbeTwo123"}).json()
        acc_resp = c.post(BASE + "/api/invitations/accept",
                          headers={"Authorization": f"Bearer {login2['access_token']}"},
                          json={"token": inv_token})
        assert acc_resp.status_code == 200, (acc_resp.status_code, acc_resp.text)
        assessments = c.get(BASE + "/api/assessments",
                            headers=ah).json()["assessments"]
        c.post(BASE + f"/api/assessments/{assessments[0]['id']}/assign",
               headers=ah, json={"email": probe_email})
        login2 = c.post(BASE + "/api/auth/login", json={
            "email": probe_email, "password": "ProbeTwo123"}).json()
        headers2 = {"Authorization": f"Bearer {login2['access_token']}",
                    "X-Tenant-Id": login2["memberships"][0]["tenant_id"]}
        tasks2 = c.get(BASE + "/api/tasks", headers=headers2).json()["tasks"]
        workspaces = [tasks[0]["workspace_id"], tasks2[0]["workspace_id"]]
        assert all(workspaces), (tasks, tasks2)
        for ws, code, hdrs in [(workspaces[0], LISTENER, headers),
                               (workspaces[1], CONNECTOR, headers2)]:
            c.post(BASE + f"/api/workspaces/{ws}/files", headers=hdrs,
                   json={"path": "probe_r31.py", "content": code})
        results = {}
        intervals = {}

        def run(name, ws, hdrs):
            started = time.time()
            with httpx.Client(timeout=90, trust_env=False) as cc:
                job = cc.post(BASE + "/api/execution/run", headers=hdrs,
                              json={"workspace_id": ws,
                                    "entrypoint": "probe_r31.py"}).json()
            intervals[name] = (started, time.time())
            results[name] = job
            print(name, "job", job["id"], job["status"])
            print(job.get("stdout", ""))

        threads = [threading.Thread(target=run, args=("A", workspaces[0], headers)),
                   threading.Thread(target=run, args=("B", workspaces[1], headers2))]
        threads[0].start()
        time.sleep(1)  # A listener window opens; B retries boundedly
        threads[1].start()
        for t in threads:
            t.join()
        (a0, a1), (b0, b1) = intervals["A"], intervals["B"]
        print(f"intervals A=[{a0:.2f},{a1:.2f}] B=[{b0:.2f},{b1:.2f}]")
        assert max(a0, b0) < min(a1, b1), "executions did not overlap"
        assert results["A"]["id"] != results["B"]["id"]
        assert results["A"]["candidate_user_id"] != \
            results["B"]["candidate_user_id"]
        assert results["A"]["workspace_id"] != results["B"]["workspace_id"]
        a, b = results["A"].get("stdout",""), results["B"].get("stdout","")
        assert a and b, results
        assert "OWN_TCP_OK" in a and "OWN_TCP_OK" in b, (a, b)
        if "OWN_UDP_OK" not in a or "OWN_UDP_OK" not in b:
            print("UDP ISOLATION NOT VERIFIED: positive control failed")
            print(a); print(b)
            raise SystemExit(2)
        assert "PEER_TCP_NONE" in a and "PEER_UDP_NONE" in a, a
        assert "PEER_TCP_BLOCKED" in b, b
        assert "UDP_PEER_SENT ok=" in b and "ok=0" not in b, b
        assert "EXTERNAL_BLOCKED" in b and "EXTERNAL_REACHABLE" not in b, b
        ns_a = [ln for ln in a.splitlines() if ln.startswith("NS")][0]
        ns_b = [ln for ln in b.splitlines() if ln.startswith("NS")][0]
        assert ns_a != ns_b, (ns_a, ns_b)
        print("TCP/UDP peer isolation OK", ns_a, ns_b)


if __name__ == "__main__":
    main()
