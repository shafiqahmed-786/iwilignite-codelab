"""R3: restore model indexes; denial-audit tenant validation + abuse cap."""
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

INDEXES = [
    ("ix_workspace_files_tenant_id", "workspace_files", "tenant_id"),
    ("ix_execution_jobs_tenant_id", "execution_jobs", "tenant_id"),
    ("ix_execution_jobs_candidate_user_id", "execution_jobs",
     "candidate_user_id"),
    ("ix_submissions_tenant_id", "submissions", "tenant_id"),
    ("ix_submissions_candidate_user_id", "submissions", "candidate_user_id"),
    ("ix_workspaces_tenant_id", "workspaces", "tenant_id"),
    ("ix_workspaces_candidate_user_id", "workspaces", "candidate_user_id"),
    ("ix_audit_logs_tenant_id", "audit_logs", "tenant_id"),
    ("ix_audit_logs_actor_user_id", "audit_logs", "actor_user_id"),
    ("ix_audit_logs_action", "audit_logs", "action"),
]


def upgrade() -> None:
    for name, table, col in INDEXES:
        op.execute(f"CREATE INDEX IF NOT EXISTS {name} ON {table} ({col})")
    if op.get_bind().dialect.name != "postgresql":
        return
    # Denial audit: validate target tenant exists, actor is authenticated
    # and NOT an active member (genuine denial), bounded inputs, atomic
    # per-actor hourly cap (advisory xact lock serializes counters).
    op.execute("DROP FUNCTION IF EXISTS "
               "public.app_append_denial_audit(text,text,text,text)")
    op.execute("""
    CREATE FUNCTION public.app_append_denial_audit(
        p_target_tenant text, p_rtype text, p_rid text, p_corr text)
    RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER
    SET search_path = pg_catalog, public, pg_temp AS $$
    DECLARE
      v_uid text := nullif(
        pg_catalog.current_setting('app.user_id', true), '');
      v_recent integer;
    BEGIN
      IF v_uid IS NULL THEN
        RAISE EXCEPTION 'denial audit requires authenticated actor';
      END IF;
      IF p_target_tenant IS NULL
         OR pg_catalog.length(p_target_tenant) > 64
         OR pg_catalog.length(coalesce(p_rid, '')) > 200
         OR pg_catalog.length(coalesce(p_corr, '')) > 200
         OR pg_catalog.length(coalesce(p_rtype, '')) > 100 THEN
        RAISE EXCEPTION 'denial audit input rejected';
      END IF;
      IF NOT EXISTS (SELECT 1 FROM public.tenants
                     WHERE id = p_target_tenant) THEN
        RETURN false;  -- unknown tenant: no event, no disclosure
      END IF;
      IF EXISTS (SELECT 1 FROM public.tenant_memberships
                 WHERE tenant_id = p_target_tenant AND user_id = v_uid
                   AND status = 'active') THEN
        RETURN false;  -- not a denial
      END IF;
      PERFORM pg_catalog.pg_advisory_xact_lock(
        pg_catalog.hashtext('denial-audit:' || v_uid));
      SELECT pg_catalog.count(*) INTO v_recent FROM public.audit_logs
      WHERE actor_user_id = v_uid
        AND action = 'authz.tenant_access_denied'
        AND created_at > pg_catalog.now() - interval '1 hour';
      IF v_recent >= 60 THEN
        RETURN false;  -- abuse cap; denial itself still enforced by API
      END IF;
      INSERT INTO public.audit_logs
        (id, tenant_id, actor_user_id, action, resource_type,
         resource_id, result, correlation_id, metadata_json, created_at)
      VALUES (pg_catalog.gen_random_uuid()::text, p_target_tenant, v_uid,
              'authz.tenant_access_denied', p_rtype, p_rid, 'denied',
              p_corr, '{}', pg_catalog.now());
      RETURN true;
    END $$""")
    op.execute("REVOKE ALL ON FUNCTION "
               "public.app_append_denial_audit(text,text,text,text) FROM PUBLIC")
    op.execute("""
        DO $$ BEGIN
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'codelab_app') THEN
            GRANT EXECUTE ON FUNCTION
              public.app_append_denial_audit(text,text,text,text) TO codelab_app;
          ELSE
            GRANT EXECUTE ON FUNCTION
              public.app_append_denial_audit(text,text,text,text) TO CURRENT_USER;
          END IF;
        END $$""")


def downgrade() -> None:
    for name, _table, _col in INDEXES:
        op.execute(f"DROP INDEX IF EXISTS {name}")
