# First-run checklist — iWilignite CodeLab Enterprise

```powershell
Expand-Archive .\iWilignite_SDE_Coding_Sandbox_FINAL_READY_TO_RUN_V5.zip -DestinationPath .
cd .\iWilignite_SDE_Coding_Sandbox
Copy-Item .env.example .env
Get-FileHash .\..\iWilignite_SDE_Coding_Sandbox_FINAL_READY_TO_RUN_V5.zip -Algorithm SHA256
```

Set strong values in `.env`: `JWT_SECRET`, `WORKER_TOKEN`,
`POSTGRES_PASSWORD`, `MIGRATOR_PASSWORD`, `APP_DB_PASSWORD`.
`SEED_DEMO_ACCOUNTS` / `EXPOSE_DEV_TOKENS`: local evaluation only.

```powershell
python scripts/validate_compose.py docker-compose.yml docker-compose.hardened.yml
python scripts/validate_worker_profile.py
docker compose config
docker compose --profile local up --build -d  # local profile = Mailpit email
```

Startup: PostgreSQL healthy -> migrate job exits 0; worker starts
independently -> healthy; backend waits for BOTH migrate success AND
healthy worker -> frontend after backend health. Mailpit (local
profile) for dev email.

Worker profile: `network_mode: none`, `CANDIDATE_NETNS=required`,
`cap_drop: ALL`, cap_add SYS_ADMIN/NET_ADMIN/SETPCAP/SETUID/SETGID/CHOWN/
KILL/DAC_OVERRIDE/FOWNER, no-new-privileges, read-only FS, resource
limits, no Docker socket. SYS_ADMIN is supervisor/launcher-only;
candidates drop capabilities/UID before execution. Namespace failure
fails jobs closed — never shared-network fallback. Hardened override
adds seccomp; AppArmor/gVisor are optional commented options requiring host setup.

Smoke tests:
```powershell
python scripts/e2e_check.py http://localhost:8000
python scripts/compose_integration_test.py http://localhost:8000
docker compose logs execution-worker   # troubleshooting
docker compose logs migrate backend
```
PASS = verified; FAIL = defect; NOT VERIFIED = environment cannot
prove it (e.g. UDP blocked) — never report NOT VERIFIED as PASS.
