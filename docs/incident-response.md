# Incident Response

## Suspected candidate escape / worker compromise
1. Stop the worker (`docker compose stop execution-worker`); it is
   networkless and holds no secrets beyond the worker token.
2. Rotate `WORKER_TOKEN` and `JWT_SECRET` (invalidates access tokens);
   revoke all refresh sessions (DB: update refresh_sessions set
   revoked_at=now()).
3. Preserve audit_logs + backend/worker logs; identify tenant, candidate,
   workspace, job IDs from audit events (correlation IDs).
4. Re-run affected submissions in a fresh environment before trusting
   results; check TEST_REPORT exploit checks (e2e 16/17).

## Credential compromise
Lock account (status=deactivated via super admin), revoke sessions,
force password reset, review audit `auth.*` events for the user.

## Cross-tenant access report
Suspend the tenant, export audit events for both tenants, verify RLS
context settings and backend DB role privileges, add a regression test
before re-enabling.

## Data breach notification
Follow your jurisdiction's requirements; audit log provides actor,
tenant, resource, timestamp, correlation ID for scoping.
