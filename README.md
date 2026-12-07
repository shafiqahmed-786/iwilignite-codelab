# iWilignite CodeLab — Multi-Tenant SDE Assessment Platform

A browser-based, VS Code-inspired development environment for SDE assessment
tasks. Candidates explore a project file system, edit code in a real Monaco
editor, run programs, execute predefined trusted test suites, inspect
terminal/output/problems, save progress, and submit — with completion decided
by actual test results, never by clicking Submit.

Enterprise edition: authentication (Argon2id, JWT + rotating refresh
cookies, lockout, sessions), RBAC (super admin / tenant admin / assessment
manager / evaluator / candidate), genuine multi-tenancy (tenant-scoped
data, composite FKs, PostgreSQL RLS), tenant-owned assessments/assignments
with per-candidate isolated workspaces, audit logging, and network
isolation (worker container `network_mode: none` + per-job network
namespaces). Candidate code never runs in the frontend/backend and is
never imported into the trusted test harness process.
Docs: [authentication](docs/authentication.md) ·
[multi-tenancy](docs/multi-tenancy.md) ·
[network architecture](docs/network-architecture.md) ·
[threat model](docs/threat-model.md) · [deployment](docs/deployment.md)

## 1. Project overview

Three fully functional assessment tasks, each with its own isolated,
persistent workspace:

| Task | Title | Difficulty | Trusted tests |
|---|---|---|---|
| 1. Debugging | Debug the Task Management Service | Intermediate | 18 |
| 2. Feature | Build a Smart Task Search and Filtering Feature | Intermediate | 16 |
| 3. API development | Build a Notes REST API (FastAPI + SQLAlchemy) | Intermediate–Advanced | 16 |

## 2. Features

- **IDE**: top toolbar (Save / Run Code / Run Tests / Submit), activity bar,
  file explorer, Monaco editor with multi-file tabs, resizable panels,
  terminal/output/problems bottom panel, collapsible task instructions,
  status bar with cursor position and backend/worker health.
- **File explorer**: nested folders, expand/collapse, create/rename/delete
  files and folders (context menu + hover actions + inline editing),
  extension-based icons (Python, JS, TS, JSON, Markdown, HTML, CSS, YAML),
  active highlighting, unsaved-change indicators. All changes persist
  through the backend; path traversal and harness-tampering filenames
  (`conftest.py`, `sitecustomize.py`, `usercustomize.py`) are rejected.
- **Editor**: syntax highlighting, line numbers, code folding, bracket
  matching/colorization, auto-indentation, suggestions, find & replace
  (Ctrl+F / Ctrl+H), themes (vs-dark / light / high-contrast), configurable
  font size, word wrap, minimap and tab size (persisted in localStorage).
  Monaco is bundled locally — no CDN, works offline.
- **Shortcuts**: Ctrl+S save active file, Ctrl+Enter run code,
  Ctrl+Shift+Enter run tests, Ctrl+` toggle bottom panel.
- **Execution**: run the active Python file (or `main.py`), structured
  stdout/stderr/exit code/duration, execution job IDs and history,
  timeouts, output truncation, concurrency limits.
- **Testing**: predefined trusted suites run against the candidate's actual
  files; per-test pass/fail/skip with failure messages, summary counts,
  progress bar, problems list with file/line where available.
- **Save & submit**: save one file or all dirty files; submit saves
  everything, runs the trusted suite, snapshots the submitted files, and
  marks the task completed **only if every test passes**.
- **Polish**: dark developer theme, toasts, confirmation dialogs for
  destructive actions, loading/empty/error states, backend-unreachable
  screen with retry, responsive down to tablet widths.

## 3. Screenshots

Screenshots are not bundled (they must come from a live browser session).
To add them: run the stack (below), open http://localhost:3000, capture the
IDE for each task, and save images as `docs/screenshots/task-1.png` etc.,
then reference them here:

```markdown
![Task 1 — Debugging](docs/screenshots/task-1.png)
```

## 4. Technology stack

- **Frontend**: Next.js 15 (App Router), React 19, TypeScript, Tailwind CSS 3,
  Monaco Editor (`@monaco-editor/react` + local `monaco-editor` bundle),
  Zustand, Lucide React icons, React Resizable Panels, Fetch API.
- **Backend**: Python 3.11+ (developed on 3.12), FastAPI, Pydantic v2,
  SQLAlchemy 2.0, Alembic, PostgreSQL by default in Compose (RLS), SQLite optional dev/test,
  REST + OpenAPI (`/docs`).
- **Execution worker**: Python + FastAPI service running candidate code in
  restricted subprocesses; pytest for trusted suites with JUnit-XML result
  parsing.
- **Infrastructure**: Docker + Docker Compose (frontend, backend,
  execution-worker network_mode: none + UDS), health checks, persistent volume.

## 5. System architecture

```
Browser ──HTTPS──> Next.js frontend + BFF (same origin, :3000)
                        │  server-only BACKEND_INTERNAL_URL
                        └──> FastAPI backend (:8000)
                               ├──> PostgreSQL (RLS; codelab_app runtime,
                               │    codelab_migrator for Alembic migrate job)
                               └──> Execution worker via Unix socket
                                    (network_mode: none, no published ports)
                                      └──> per-job candidate netns + UID,
                                           trusted harness separate process
```

The backend owns tasks, workspaces, files, execution history and
submissions. Trusted test source lives only in `tasks/*/tests/` on the
backend side; it is sent to the worker per test run and written outside the
candidate workspace, so candidates cannot view or overwrite the harness.
See [docs/architecture.md](docs/architecture.md),
[docs/api.md](docs/api.md) and [docs/security.md](docs/security.md).

## 6. Project folder structure

```
iWilignite_SDE_Coding_Sandbox/
├── frontend/            Next.js IDE (app/, components/, lib/, tests/)
├── backend/             FastAPI API (app/, alembic/, tests/)
├── execution-worker/    Isolated code-execution service (app/, tests/)
├── tasks/
│   ├── task-1-debugging/       task.json, instructions.md, starter/, tests/ (trusted)
│   ├── task-2-feature/         task.json, instructions.md, starter/, tests/ (trusted)
│   └── task-3-api-development/ task.json, instructions.md, starter/, tests/ (trusted)
├── docs/                architecture.md, api.md, security.md
├── scripts/e2e_check.py End-to-end workflow check (stdlib only)
├── docker-compose.yml
├── .env.example
├── TEST_REPORT.md
└── README.md
```

## 7. Prerequisites

- Docker + Docker Compose (recommended path), **or**
- Node.js 20+ and Python 3.11+ for running services directly.

## 8. Local installation

```bash
git clone <your-repo-url> iWilignite_SDE_Coding_Sandbox
cd iWilignite_SDE_Coding_Sandbox
cp .env.example .env        # optional; defaults work for local dev
```

## 9. Environment configuration

See [.env.example](.env.example). Key variables:

| Variable | Used by | Default | Notes |
|---|---|---|---|
| `NEXT_PUBLIC_API_URL` | frontend (browser) | empty = same-origin BFF | Leave empty for Compose |
| `DATABASE_URL` | backend | `sqlite:///./data/codelab.db` | PostgreSQL: `postgresql+psycopg://…` |
| `CORS_ORIGINS` | backend | `http://localhost:3000` | Comma-separated |
| `EXECUTION_WORKER_URL` | backend | `http://localhost:8001` | Compose overrides internally |
| `WORKER_TOKEN` | backend + worker | `dev-worker-token-change-me` | Must match; change outside local dev |
| `EXECUTION_TIMEOUT_SECONDS` | backend | `10` (clamped 1–30) | Per execution job |
| `CANDIDATE_UID_BASE` | worker | `10002` | First candidate UID (one per concurrent job) |
| `HARNESS_UID_BASE` | worker | `10102` | First trusted-harness UID |
| `TASKS_DIR` | backend | auto-detected | Set in Docker to `/app/tasks` |
| `EMAIL_MODE` | backend | `local` (Compose) | Mutually exclusive: `local` (Mailpit) or `smtp` (real SMTP) |
| `SMTP_HOST` / `SMTP_PORT` | backend | `mailpit` / `1025` | Mailpit in `local`; e.g. `smtp.gmail.com` / `587` in `smtp` |
| `SMTP_USER` / `SMTP_PASSWORD` | backend | empty | Real SMTP credentials only (rejected in `EMAIL_MODE=local`) |
| `SMTP_TLS` / `SMTP_SSL` | backend | `false` / `false` | Set `SMTP_TLS=true` (587) or `SMTP_SSL=true` (465) in `smtp` mode |
| `FRONTEND_URL` | backend | `http://localhost:3000` | Base URL used for verification and password-reset email links |

## 10–12. Running services without Docker

Three terminals, from the project root:

```bash
# 1) Execution worker  (http://localhost:8001)
cd execution-worker
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
WORKER_TOKEN=dev-worker-token-change-me uvicorn app.main:app --port 8001

# 2) Backend API  (http://localhost:8000, docs at /docs)
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
WORKER_TOKEN=dev-worker-token-change-me uvicorn app.main:app --port 8000

# 3) Frontend IDE  (http://localhost:3000)
cd frontend
npm install
npm run dev
```

On first start the backend creates the database, seeds the three tasks, and
creates one workspace per task pre-filled with starter files. Saved progress
survives restarts (PostgreSQL Docker volume; SQLite file in dev mode).

> Local (non-Docker) execution keeps the trusted runner, result
> validation, permissions, timeouts, rlimits and bounded output, but
> candidate UID separation requires the worker supervisor to run as root
> (the Compose setup); otherwise jobs share your OS user and there is no
> network-namespace isolation. Worker `/health` reports `uid_separation`.
> Use Docker Compose for the hardened setup. See docs/security.md.

## 13. Docker Compose setup

```bash
# Mode 1: Local development (Mailpit UI at http://localhost:8025, EMAIL_MODE=local)
docker compose --profile local up --build -d
# Mode 2: Real SMTP delivery (copy .env.production.example -> .env; omit --profile local)
# docker compose up --build -d
# Frontend: http://localhost:3000
# Backend:  http://localhost:8000/docs
docker compose down          # stop (data volume is kept)
docker compose down -v       # stop and delete saved workspaces
```

Compose starts frontend, backend and execution-worker with health checks,
service dependencies, a persistent `backend-data` volume, resource limits
(CPU/memory/PIDs), `no-new-privileges`, read-only root filesystems for
backend/worker. The worker uses `network_mode: none` (no network, no
published ports; backend reaches it via Unix socket) and drops all
capabilities except `SYS_ADMIN/NET_ADMIN/SETPCAP/SETUID/SETGID/CHOWN/KILL/
DAC_OVERRIDE/FOWNER` for its supervisor/launcher (per-job netns + UID
drop; candidate CapBnd=0).
No Docker socket is mounted; no container is privileged.

## 14. Running automated tests

```bash
# Backend (see docs/TEST_REPORT.md for current counts)
cd backend && pip install -r requirements.txt -r requirements-dev.txt
python -m pytest tests/ -q

# Execution worker (incl. security + network isolation)
cd execution-worker && pip install -r requirements.txt -r requirements-dev.txt
python -m pytest tests/ -q

# Frontend + typecheck + lint + production build
cd frontend && npm install
npm run typecheck && npm run lint && npm test && npm run build

# End-to-end workflow against running backend+worker (20 checks,
# incl. auth denial + both audited exploit checks)
python scripts/e2e_check.py http://localhost:8000
```

See [TEST_REPORT.md](TEST_REPORT.md) for the exact results recorded at
packaging time.

## 15. Code execution architecture

1. Candidate clicks Run/Tests/Submit; frontend saves dirty files first.
2. Backend loads workspace files from the database and (for tests/submit)
   the trusted test files from `tasks/<task>/tests/`.
3. Backend POSTs the job to the worker with the shared `X-Worker-Token`,
   the expected trusted test count/names, and the task's candidate-runtime
   agent (`tasks/<slug>/agent.py`).
4. Worker spawns **two separate processes**: a trusted harness (dedicated
   harness UID) running trusted pytest via `python -I` — candidate code
   is never imported into it and the workspace is not on its `sys.path` —
   and a candidate runtime (dedicated candidate UID), the only place
   candidate code executes. They communicate only over controlled IPC:
   JSON-lines RPC (Tasks 1–2) or HTTP over a Unix socket (Task 3).
   The harness asserts on serialized/HTTP responses.
5. Worker enforces timeouts (process-group kill + detached sweep for both
   UIDs), rlimits, scrubbed environments, bounded output (64KB retained
   per stream/process), max 2 concurrent jobs, temp cleanup.
6. Worker and backend independently validate results; backend records
   the job/submission and returns structured results.

Execution is synchronous per request (bounded by the timeout) with
persisted job records retrievable via `GET /api/execution/{job_id}`.

## 16. Security and isolation model

Defense in depth: **genuine process boundary** — trusted pytest and
candidate code run in separate processes under separate UIDs and meet
only over IPC, so candidate code cannot reach the harness plugin
manager, hooks, memory, or result files; separate worker container with
network_mode: none; all capabilities dropped except the minimal
privilege-dropping set; `no-new-privileges`, read-only FS + tmpfs;
shared-secret auth; trusted tests harness-owned read-only and
hash-checked (candidate cannot read test source); protected JUnit;
independent result validation in worker and backend; bounded output;
rlimits/timeouts; path-traversal, symlink, reserved-filename rejection.

Honest limits: container isolation is **not** a hard security boundary
against a determined attacker (kernel/container escape). Candidate
code is never imported into the trusted harness process. For hostile multi-tenant
production use, run each job under gVisor or Firecracker microVMs and
re-run grading in a fresh environment. Full discussion:
[docs/security.md](docs/security.md).

## 17. Database configuration

PostgreSQL by default in Compose; SQLite only if explicitly set (`DATABASE_URL=sqlite:///./data/codelab.db`, Docker volume
at `/app/data`). For PostgreSQL set e.g.
`DATABASE_URL=postgresql+psycopg://codelab:secret@db:5432/codelab`.
Schema is created on startup for zero-config local use; Alembic migrations
are provided for managed deployments:

```bash
cd backend
DATABASE_URL=postgresql+psycopg://… alembic upgrade head
```

## 18. API documentation

Interactive OpenAPI: http://localhost:8000/docs. Endpoint reference with
examples: [docs/api.md](docs/api.md). Summary:

- `GET /api/health`, `GET /api/tasks`, `GET /api/tasks/{id}`,
  `GET /api/tasks/{id}/files`, `GET /api/tasks/{id}/tests` (names only)
- `GET/PUT/POST/PATCH/DELETE /api/workspaces/{id}/files`,
  `GET /api/workspaces/{id}/files/content`, `POST /api/workspaces/{id}/reset`
- `POST /api/execution/run`, `POST /api/execution/test`,
  `GET /api/execution/{job_id}`
- `POST /api/submissions`, `GET /api/submissions/{id}`

## 19. Vercel deployment (frontend only)

The frontend is independently deployable; Vercel **cannot** run the Docker
execution worker or the long-lived FastAPI services.

1. Import the repo in Vercel, set Root Directory to `frontend`.
2. Set server-only `BACKEND_INTERNAL_URL` to your backend URL (HTTPS); leave `NEXT_PUBLIC_API_URL` empty so the browser uses the same-origin BFF and refresh cookies stay first-party.
3. Deploy. Host backend + worker as in §20 and set the backend's
   `CORS_ORIGINS` to your Vercel domain.

## 20. Render deployment (backend + worker)

Create two **private/web services** from this repo:

- **execution-worker**: Docker, Dockerfile `execution-worker/Dockerfile`,
  build context = repo root. Set `WORKER_TOKEN` (strong random value).
  Keep it private (no public route) if your plan allows; otherwise rely on
  the token and treat the URL as sensitive.
- **backend**: Docker, Dockerfile `backend/Dockerfile`, build context =
  repo root. Env: `EXECUTION_WORKER_URL` = worker's internal URL,
  `WORKER_TOKEN` = same value, `CORS_ORIGINS` = frontend origin,
  `DATABASE_URL` = a Render PostgreSQL instance (SQLite on ephemeral disk
  will lose candidate progress on redeploy; a persistent disk mounted at
  `/app/data` also works).
- Frontend: Vercel (§19) or a third Render static/web service from
  `frontend/` with server-only `BACKEND_INTERNAL_URL` set; `NEXT_PUBLIC_API_URL` empty (BFF). Note: separate services cannot share the Compose Unix socket; worker namespace/capability requirements may not be supported on managed platforms — see docs/deployment.md.

Platform caveat: managed platforms may not allow all Compose hardening
options (capability drops, internal networks, read-only FS). The worker's
process-level limits and token auth still apply; see docs/security.md.

## 21. Known limitations

- Multi-tenant platform with authentication, RBAC, per-candidate
  workspaces and admin/evaluator review implemented.
- Python execution only (editor supports JS/TS/etc. for editing).
- Synchronous execution requests (bounded by timeout); no job queue/streaming
  terminal (no interactive stdin).
- Container-based isolation limits as described in §16.
- Docker images were not build-tested in the packaging environment (no
  Docker available there); Dockerfiles/Compose are validated by inspection
  and the services were verified running directly. See TEST_REPORT.md.

## 22. Future improvements

- gVisor/Firecracker execution backend; queued async jobs with streaming output.
- More languages/runtimes in the worker; LSP-backed IntelliSense.
- Plagiarism/AI-use signals, timed assessments, interviewer live view.
- Git integration per workspace and submission diffs.
