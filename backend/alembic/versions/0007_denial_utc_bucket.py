"""R3.2: explicit UTC hourly bucket for denial counter."""
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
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
      -- Explicit UTC bucket: independent of session TimeZone.
      v_window timestamptz :=
        pg_catalog.date_trunc('hour',
          pg_catalog.now() AT TIME ZONE 'UTC') AT TIME ZONE 'UTC';
      v_count integer;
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
        RETURN false;
      END IF;
      IF EXISTS (SELECT 1 FROM public.tenant_memberships
                 WHERE tenant_id = p_target_tenant AND user_id = v_uid
                   AND status = 'active') THEN
        RETURN false;
      END IF;
      INSERT INTO public.denial_rate_counters
          (actor_user_id, window_start, event_count)
      VALUES (v_uid, v_window, 1)
      ON CONFLICT (actor_user_id, window_start)
      DO UPDATE SET event_count =
          public.denial_rate_counters.event_count + 1
      RETURNING event_count INTO v_count;
      IF v_count > 60 THEN
        RETURN false;
      END IF;
      DELETE FROM public.denial_rate_counters
      WHERE window_start < v_window - interval '2 hours';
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
    pass
