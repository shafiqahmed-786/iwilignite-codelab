# Security & Isolation Model

## Principles
Candidate code is untrusted. It is **never** executed in the backend or
frontend process, **never imported into the trusted test (pytest)
process**, never via `eval`/`exec` in application code, and the host
Docker socket is never mounted.

## The two audited bypasses and the architectural fix

**Audit 1 — pytest.py shadowing.** The first delivery ran
`python -m pytest` with the candidate workspace as cwd; a candidate
`pytest.py` shadowed real pytest and fabricated 18/18 JUnit results.

**Audit 2 — in-process hook manipulation.** Even with real pytest, the
trusted tests imported candidate modules into the pytest process.
Candidate code could use introspection to reach pytest's plugin
manager, register report hooks, and rewrite failing reports as passed —
again producing a completed submission for broken code. Result
validation (counts/names/exit codes/summaries) cannot stop an attacker
who controls the process generating all of them.

**The fix is a genuine process boundary.** Test execution involves
three processes/identities:

| Process | Identity | Role |
|---|---|---|
| Worker supervisor | root in Compose, only to drop privileges | Orchestrates; executes no candidate or test code |
| Trusted harness | dedicated harness UID (`HARNESS_UID_BASE`, default 10102) | Runs trusted pytest + assertions (`trusted_runner.py`, `python -I`) |
| Candidate runtime | dedicated candidate UID per job (`CANDIDATE_UID_BASE`, default 10002) | The **only** place candidate code is imported/executed during tests |

- The candidate workspace is **not on the harness `sys.path` at all**
  (no PYTHONPATH, isolated interpreter, scratch cwd). Trusted tests
  contain no candidate imports.
- Communication is controlled IPC only:
  - Library tasks (1, 2): JSON-lines RPC over an inherited Unix
    socketpair. The harness sends operations; the candidate runtime
    (task adapter in `tasks/<slug>/agent.py`, executed candidate-side)
    returns serialized responses or serialized errors. The harness
    asserts independently. Candidate-supplied data is behaviour
    evidence, never a test result.
  - API task (3): the candidate FastAPI app serves real HTTP over a
    Unix-domain socket from the candidate process; the harness is an
    HTTP client in its own process.
- Candidate code therefore cannot inspect the harness stack, plugin
  manager, hooks, globals, memory, or environment; cannot modify test
  reports or JUnit output; cannot signal the harness (different UID,
  verified by regression tests scanning `/proc`).
- Test mode **requires** a candidate agent: there is no legacy
  in-process code path to fall back to.
- The agent runner itself runs `python -I` with the workspace appended
  last to `sys.path`, so candidate `json.py`/`fastapi.py` cannot shadow
  the agent's own imports either.

Regression coverage (`execution-worker/tests/test_security_regression.py`,
22 tests): both exploits against the actual 18/16/16 trusted suites,
process-separation identity, harness environ/kill protection, fake-JUnit
write attempts, zero-test/count-mismatch rejection, trusted/result/agent
directory inaccessibility, worker environ/kill, symlink traversal,
output exhaustion (run + test mode), timeout/detached cleanup,
concurrency with distinct UIDs. Backend integration tests drive the
broken harness-probe implementation through the real submission API and
verify **incomplete, 0/18**. `scripts/e2e_check.py` repeats both exploit
checks live (18 checks).

## Enterprise layers (auth, RBAC, tenancy, audit)
Argon2id + short JWT access tokens (memory-only frontend) + rotating
HttpOnly refresh cookies with reuse detection + CSRF double-submit +
lockout + sessions (docs/authentication.md). Deny-by-default RBAC and
tenant membership checks on every protected endpoint; tenant_id scoping,
composite FKs, PostgreSQL RLS (docs/multi-tenancy.md). Append-only audit
log for auth/tenant/assessment/execution/submission events, never
logging secrets or code.

## Preserved layers
1. **Service separation** — backend orchestrates; only the worker
   executes. Shared `X-Worker-Token` (constant-time compared); Compose
   internal network, no published worker port, no internet egress.
2. **UID separation** — supervisor drops every job to dedicated
   candidate + harness UIDs. Compose drops all capabilities except
   `SETPCAP/SETUID/SETGID/CHOWN/KILL/DAC_OVERRIDE/FOWNER`, plus
   `no-new-privileges`, read-only FS, tmpfs, resource limits.
3. **Filesystem permissions** — workspace candidate-owned 0700; trusted
   tests harness-owned read-only (0500/0400 — candidate cannot even
   read test source), hash-checked before/after; JUnit in harness-owned
   0700 directory, random name, 0600; agent/runner copies
   supervisor-owned read-only; job root traverse-only. Symlink
   components refused on write; symlinked entrypoints rejected.
4. **Independent result validation (worker AND backend)** — zero tests,
   count/name mismatch vs the expected trusted suite, exit-code or
   stdout-summary inconsistency ⇒ error; submissions complete only on
   validated full-suite passes.
5. **Process restrictions** — scrubbed environments (no secrets/token),
   rlimits (CPU, 512MB AS, file size, FDs, processes, no cores),
   bounded output collection for every process (64KB retained/stream,
   excess drained/discarded), timeouts with process-group kill,
   post-job sweep of detached processes for **both** job UIDs before
   results are read, temp cleanup, concurrency caps (429).
6. **Path/size validation** — relative paths only, traversal/reserved
   names rejected, 256KB/file, 2MB/job.

## What this does NOT guarantee
- Container + UID isolation is defense-in-depth, not a hard boundary
  against kernel/container escape. Blast radius is an empty disposable
  worker container with no secrets the candidate UID can read.
- The candidate runtime can return arbitrary RPC/HTTP responses — that
  is indistinguishable from implementing the behaviour, which is what
  the tests measure. Stateful, varied test sequences make canned
  answers impractical, but no black-box harness can prove *how* a
  correct response was produced.
- Network: worker container runs `network_mode: none` (backend reaches
  it via Unix socket) and each candidate/harness process gets its own
  network namespace — verified from inside the candidate runtime that
  internet/DNS/backend/DB/metadata/other-candidate connections fail.
  See docs/network-architecture.md.
- **Local dev caveat:** UID separation needs the supervisor as root
  (Compose). Running the worker as your OS user keeps the **process
  boundary** (the critical property), validation, rlimits, and bounded
  output, but harness/candidate share your UID. `/health` reports
  `uid_separation` and `process_boundary` so this is never silent.
  The interpreter/site-packages must be readable/executable by job UIDs.

## Production recommendation
For hostile multi-tenant workloads use **Firecracker** or **gVisor**
microVMs per job, ephemeral filesystems, no network, strict quotas.
Rotate `WORKER_TOKEN`; keep the worker off public networks.

## R1 repairs
RLS identity-context redesign with definer bootstrap/audit functions;
worker `preexec_fn` eliminated via single-threaded launcher process
(unshare/rlimits/no_new_privs/fd closure/privilege drop then execve),
verified under concurrency soak; session-bound CSRF + BFF proxy;
Origin allowlist enforcement.

## R2 repairs
SECURITY DEFINER functions: search_path=pg_catalog,public,pg_temp,
schema-qualified, owner codelab_migrator (trusted deployment role, not
superuser/BYPASSRLS), EXECUTE only codelab_app, runtime cannot create
objects in public or alter functions. Audit: actor+tenant validated
fail-closed (COALESCE system check); cross-tenant denial via narrow
app_append_denial_audit fixed-action function. Launcher fail-closed on
prctl/rlimits/uid/gid/groups/capdrop/netns/fd errors with fault
injection tests. OAuth BFF forwards only validated
https://accounts.google.com/o/oauth2/v2/auth redirects.

## R3
All rlimits incl RLIMIT_NPROC applied+read-back verified, fail closed
(no root exception); independent per-limit fault injection. Denial
audit validates tenant existence + non-membership, bounded, atomic
60/hour/actor cap. No os.fork/preexec_fn: launcher re-exec helper.
Compose integration via CI workflow; not verified without Docker.
