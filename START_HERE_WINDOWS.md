# Start here — Windows

1. Install Docker Desktop, start it with **Linux containers**.
2. Extract the ZIP.
3. Right-click `start-windows.ps1` → Run with PowerShell
   (or `powershell -ExecutionPolicy Bypass -File .\start-windows.ps1`).
4. Open http://localhost:3000 — demo: `admin@demo.local` /
   `DemoAdmin123`, `candidate@demo.local` / `DemoCandidate123`.
5. Verification/reset emails land in Mailpit: http://localhost:8025
6. Stop with `stop-windows.ps1` (database volume preserved).

Startup: PostgreSQL healthy -> migrate job exits 0; worker starts
independently -> healthy; backend waits for BOTH migrate success AND
healthy worker -> frontend after backend health. Mailpit (local
profile) for dev email. PostgreSQL is the
default database; SQLite is dev/test only. Worker runs
`network_mode: none`, `CANDIDATE_NETNS=required`, cap_drop ALL with
the explicit capability whitelist in docker-compose.yml.

Troubleshooting: `docker compose logs migrate backend execution-worker`
