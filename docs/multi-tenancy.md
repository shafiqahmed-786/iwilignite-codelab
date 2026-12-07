# Multi-Tenancy

## Model
Tenant → Assessment → Assignment → Candidate Workspace (files, jobs,
submissions). Users join tenants via TenantMembership with per-tenant
roles; a user may belong to many tenants. Tenant states:
active/suspended/disabled (suspended denies all member access; super
admin can inspect/reactivate).

## Isolation enforcement
1. **API layer**: every protected endpoint resolves authenticated user +
   `X-Tenant-Id` + active membership + role (deny-by-default).
   Cross-tenant IDs return 403/404 without confirming existence.
2. **Service layer**: all tenant-owned queries filter by tenant_id;
   workspace/job/submission access checks tenant + candidate ownership.
3. **Database structure**: tenant_id on every tenant-owned row,
   composite foreign keys (a workspace cannot reference another
   tenant's assignment/assessment), tenant-scoped uniques.
4. **PostgreSQL RLS** (migration 0002): `ENABLE`+`FORCE` row security
   with policies keyed on transaction-local `app.tenant_id` /
   `app.bypass_rls` settings set by the authorization dependency via
   `set_config(..., true)` — transaction-scoped, so pooled connections
   cannot leak context. Background work must set explicit context.
5. **SQLite dev mode**: application-level enforcement only. SQLite has
   no RLS and does **not** provide equivalent database-level isolation.

## Verified
Backend tests: two tenants/admins/candidates — cross-tenant workspace,
assessment, submission, analytics, audit access denied; candidate vs
candidate denied; role escalation denied; suspended tenant denied;
multi-tenant user with different roles. RLS policies are in the
migration but **not executed against live PostgreSQL in this
environment** (no Docker/Postgres) — verify on first Compose run.

## R1 repair: RLS identity model
Transaction-local settings `app.user_id`, `app.tenant_id`, `app.system`
(super-admin only, server-verified) are stored per SQLAlchemy session
and re-applied by an `after_begin` event at every transaction start, so
commits/rollbacks/pool reuse cannot leak or lose context. Ordering:
authenticate -> user context -> own-membership discovery policy ->
verify membership -> tenant context -> tenant queries. Membership
discovery policy exposes only own rows (or rows in the active tenant).
Bootstrap/audit/pre-auth lookups use narrow SECURITY DEFINER functions
(`app_create_tenant`, `app_accept_invitation`, `app_append_audit`,
`app_find_user_by_email`, `app_consume_auth_token`,
`app_find_refresh_session`) that validate the caller identity setting;
runtime role `codelab_app` has no superuser/BYPASSRLS/ownership and no
INSERT/UPDATE/DELETE on audit_logs. Migration role `codelab_migrator`
owns tables and runs only in the one-shot migrate job. Composite
tenant FKs installed by migration 0003; obsolete UNIQUE(task_id)
removed. Global `tasks` templates intentionally have no tenant RLS
(read-only reference data, no tenant data).
