# Architecture — iWilignite CodeLab

## Overview
Three services. The browser only talks to the frontend and backend; candidate
code executes only inside the isolated execution worker, in a restricted
child process — never in the backend or frontend process.

```mermaid
flowchart LR
    Browser["Browser<br/>(candidate)"] --> FE["Frontend<br/>Next.js + Monaco<br/>:3000"]
    FE -->|"REST /api/*"| BE["Backend<br/>FastAPI<br/>:8000"]
    BE --> DB[("SQLite (default)<br/>or PostgreSQL")]
    BE -->|"POST /execute<br/>X-Worker-Token"| WK["Execution Worker<br/>FastAPI<br/>:8001 (internal)"]
    WK --> CHILD["Restricted child process<br/>temp dir · rlimits · timeout<br/>scrubbed env · no network*"]
    BE -.->|"reads at seed / test time"| TASKS["tasks/<br/>task.json · starter/ · tests/ (trusted)"]
```

\* Network isolation for the worker container is enforced by Docker Compose
(internal network, no published port). See `docs/security.md`.

## Service responsibilities
| Service | Responsibility |
|---|---|
| Frontend | VS Code-inspired IDE: file explorer, Monaco editor, terminal/output/problems, task panel. Holds no execution capability. |
| Backend | Tasks, workspaces/files, execution orchestration, submissions, persistence (SQLAlchemy). Validates paths, owns trusted tests, forwards jobs to the worker. Never executes candidate code. |
| Execution worker | Writes candidate files to a fresh temp dir owned by a dedicated candidate UID, trusted tests to a read-only dir outside the workspace, spawns separate trusted-harness and candidate-runtime processes (distinct UIDs, IPC only), validates and parses JUnit XML, sweeps detached processes, cleans up. |

## Request flows
**Run Code:** frontend → `POST /api/execution/run` → backend loads workspace
files from DB → `POST worker/execute {mode:"run", files, entrypoint}` →
worker subprocess → structured result → backend records an `ExecutionJob` →
frontend renders stdout/stderr/duration.

**Run Tests / Submit:** same, with `mode:"test"`; the backend additionally
sends the trusted test files (never exposed via the API), the expected
trusted test count/names, and the task's candidate-runtime agent. The
worker spawns a trusted harness process (harness UID, trusted pytest via
`python -I`, candidate code never imported, workspace absent from
`sys.path`) and a candidate runtime process (candidate UID) that alone
executes candidate code; they communicate over JSON-lines RPC (Tasks 1–2)
or HTTP over a Unix socket (Task 3). The harness asserts on responses,
validates JUnit against the expected suite, and the backend re-validates.
Submit snapshots files, records a `Submission`, and marks the workspace
`completed` **only if validated results show the full suite passing**.

## Data model
`tasks` (seeded from `tasks/*/task.json`), `workspaces` (one per task),
`workspace_files` (path/content/is_directory), `execution_jobs`,
`submissions` (status, passed/total, test results, file snapshot).
Alembic migration `0001_initial` creates the schema; the app also runs
`create_all` + idempotent seeding on startup so first run needs no manual step.

## Configuration
Environment-driven (see root `.env.example`): `DATABASE_URL`, `CORS_ORIGINS`,
`EXECUTION_WORKER_URL`, `WORKER_TOKEN`, `EXECUTION_TIMEOUT_SECONDS`,
`TASKS_DIR`. Backend Docker image build context is the project root; it
copies `backend/app` to `/app/app` and `tasks/` to `/app/tasks` and sets
`TASKS_DIR=/app/tasks`. Locally, `TASKS_DIR` resolution searches `./tasks`,
`../tasks`, and the project-root `tasks/` relative to the backend package.
