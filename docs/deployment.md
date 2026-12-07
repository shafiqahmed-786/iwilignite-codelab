# Deployment

## Local (Docker Compose)
```bash
cp .env.example .env   # set JWT_SECRET, WORKER_TOKEN, POSTGRES_PASSWORD
# Mode 1 (local development via Mailpit at http://localhost:8025):
docker compose --profile local up --build -d
# Mode 2 (production / real SMTP): set EMAIL_MODE=smtp and SMTP_* in .env, then:
# docker compose up --build -d
# Frontend http://localhost:3000  Backend http://localhost:8000/docs
python scripts/e2e_check.py http://localhost:8000
```
Demo accounts seed only with `SEED_DEMO_ACCOUNTS=true`
(admin@demo.local / candidate@demo.local, passwords via env).

## Profiles
- `docker-compose.yml` — frontend, backend, PostgreSQL, networkless
  worker (UDS control channel).
- `docker-compose.local.yml` — loopback Postgres port for debugging.
- `docker-compose.hardened.yml` — seccomp profile, commented gVisor
  `runtime: runsc` and AppArmor options (base profile already has
  mandatory netns + capability whitelist).

## Email delivery modes (`EMAIL_MODE`)
`EMAIL_MODE=local` and `EMAIL_MODE=smtp` are mutually exclusive:
- **Mode 1 (`EMAIL_MODE=local`)**: Local development via Mailpit (`SMTP_HOST=mailpit`, `SMTP_PORT=1025`, `SMTP_TLS=false`). Rejects external `SMTP_HOST` or `SMTP_USER`/`SMTP_PASSWORD` if set. Never permitted when `APP_ENV=production`.
- **Mode 2 (`EMAIL_MODE=smtp`)**: Real SMTP delivery (e.g. Gmail `smtp.gmail.com:587` with `SMTP_TLS=true`, or port `465` with `SMTP_SSL=true`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`, `FRONTEND_URL`). Rejects `SMTP_HOST=mailpit` and never falls back to Mailpit. Failed SMTP deliveries return HTTP `502` and roll back uncommitted registration/token DB changes.

## Production deployment checklist (real SMTP & HTTPS domain)
1. **Environment template**: Start from [.env.production.example](../.env.production.example) -> `.env` on the production server (never commit `.env` or real credentials).
2. **Domain & TLS**:
   - Terminate HTTPS at your reverse proxy / load balancer in front of Next.js (`3000`) and FastAPI (`8000`).
   - Set `FRONTEND_URL=https://<your-domain>` and `CORS_ORIGINS=https://<your-domain>` (must match exact HTTPS origin; no `localhost`, no trailing slash).
   - Set `COOKIE_SECURE=true`, `APP_ENV=production`, `EXPOSE_DEV_TOKENS=false`, `REQUIRE_EMAIL_VERIFICATION=true`, `SEED_DEMO_ACCOUNTS=false`.
3. **Real SMTP provider**:
   - Set `EMAIL_MODE=smtp`.
   - Set `SMTP_HOST` (e.g. `smtp.gmail.com`, `email-smtp.<region>.amazonaws.com`, `smtp.sendgrid.net`, `smtp.postmarkapp.com`), `SMTP_PORT` (`587` for STARTTLS with `SMTP_TLS=true`, `SMTP_SSL=false`; or `465` for implicit SSL with `SMTP_TLS=false`, `SMTP_SSL=true`).
   - Set `SMTP_USER`, `SMTP_PASSWORD` (Gmail requires a 16-char App Password on an account with 2FA; SES/SendGrid/Postmark use SMTP credentials), and a verified sender `SMTP_FROM`.
   - Ensure outbound TCP (`587` or `465`) is allowed from the `backend` container/host.
4. **Startup fail-fast validation**:
   - On startup with `APP_ENV=production`, the backend refuses to start if `EMAIL_MODE != smtp`, `SMTP_HOST` is missing/`mailpit`, `SMTP_FROM` is missing, `FRONTEND_URL` is non-HTTPS or `localhost`, `JWT_SECRET` is missing, or `EXPOSE_DEV_TOKENS=true`.
5. **Start without Mailpit**:
   - Run `docker compose up --build -d` (omit `--profile local` so Mailpit is not started).
6. **Live production smoke verification**:
   - Register a real email address -> verify clickable `https://<your-domain>/verify-email?token=...` arrives in the real inbox -> click to activate -> sign in.
   - Trigger password reset -> verify clickable `https://<your-domain>/reset-password?token=...` arrives -> reset password -> confirm old session revoked and new password signs in.
   - Invite an organization member -> verify clickable `https://<your-domain>/accept-invitation?token=...` arrives -> sign in/register and accept invitation.
- Run Alembic migrations (`alembic upgrade head`) before backend start;
  backend DB role must not bypass RLS (no BYPASSRLS/superuser).
- Worker host: Linux with netns support; gVisor/Firecracker for hostile
  multi-tenancy. Backups for Postgres; log/audit shipping.
- Frontend on Vercel + backend/worker on a VM/Render: worker must stay
  private (UDS or private network), never public.

## Not verified here
Docker builds/Compose startup, live Postgres RLS, gVisor runtime —
no Docker in the build environment. First-run checks are in the README.

## R1 startup order
PostgreSQL healthy -> migrate job exits 0; worker starts
independently -> healthy; backend waits for BOTH migrate success AND
healthy worker -> frontend after backend health. Mailpit (local
profile) for dev email. Backend never runs
DDL on PostgreSQL. Env: MIGRATOR_PASSWORD, APP_DB_PASSWORD (secrets),
BACKEND_INTERNAL_URL (server-only), CORS_ORIGINS exact frontend origin,
COOKIE_SECURE=true in production. Rollback: restore DB backup, deploy
previous image; migration 0003 downgrade drops policies/CSRF column
(does not restore UNIQUE(task_id)).

## R2
Exactly one migrate service; validate with
`python scripts/validate_compose.py docker-compose.yml
docker-compose.hardened.yml` (duplicate keys rejected) and
`docker compose config` where Docker exists. SQLite FK enforcement is
per-connection via SQLAlchemy connect event.
