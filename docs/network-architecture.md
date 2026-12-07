# Network Architecture

```
Browser ──3000── Frontend (Next.js) ── frontend-net ──┐
Browser ──8000── Backend (FastAPI) ─── backend-net ── PostgreSQL (no published port)
                     │
                     └── Unix socket volume ── Execution worker
                                                  network_mode: none
                                                  ├─ trusted harness (netns, harness UID)
                                                  └─ candidate runtime (netns, candidate UID)
                                                       IPC only: RPC socketpair / HTTP-UDS
```

## Boundaries
- **Worker container has no network at all** (`network_mode: none`):
  no internet, no backend, no database, no metadata endpoint, no other
  containers. Backend reaches it only via a Unix socket on a shared
  volume (dir 0770/socket 0660, job UIDs cannot traverse to it), still
  authenticated by `X-Worker-Token`.
- **Per-job network namespaces**: candidate runtime and trusted harness
  each `unshare(CLONE_NEWNET)` before UID drop — separate empty netns
  per process per job. No routes, DNS fails, TCP/UDP unreachable,
  loopback of other jobs unreachable, abstract Unix sockets are
  per-netns. IPC uses inherited socketpair fds / pathname UDS, which
  cross netns by design and are the only channels.
  `CANDIDATE_NETNS=required` in default Compose (fail closed).
  Default worker: cap_drop ALL + SYS_ADMIN/NET_ADMIN/SETPCAP/SETUID/SETGID/
  CHOWN/KILL/DAC_OVERRIDE/FOWNER (supervisor/launcher only),
  network_mode: none. Hardened override adds seccomp (AppArmor/gVisor optional, commented)
  options on top.
- **PostgreSQL** only on backend-net, unpublished (loopback debug via
  `docker-compose.local.yml` only).
- Candidate env is whitelist-built: no proxy vars, no secrets, no
  worker token. Non-essential fds closed.

## Verified (from inside candidate runtime)
Public HTTP/HTTPS, DNS, UDP DNS, backend/worker/DB/Redis ports,
169.254.169.254 metadata, host gateway, Docker socket, abstract-socket
and candidate-to-candidate TCP — all blocked; IPC + trusted suites
still pass under netns. Docker itself not build-tested here.

## R2: mandatory per-candidate namespaces
Default Compose: worker `network_mode: none`, `CANDIDATE_NETNS=required`,
supervisor-only `SYS_ADMIN` for `unshare(CLONE_NEWNET)` in the launcher
before UID drop; launcher then sets no_new_privs, drops capability
bounding set, drops UID/GID/groups, closes fds, execs. Candidate never
inherits SYS_ADMIN. No auto fallback: namespace failure = job error
before candidate code runs. Each job has its own loopback; candidate
TCP/UDP listeners are unreachable from other candidates (tested).
