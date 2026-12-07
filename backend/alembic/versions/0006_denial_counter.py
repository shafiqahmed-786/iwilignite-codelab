"""R3.1: RLS-compatible denial-audit rate counter.

Counter lives in its own table (no grants to runtime role); only the
SECURITY DEFINER function touches it via atomic UPSERT, so the count
does not depend on audit_logs RLS visibility. Fixed UTC hourly window.
"""
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    op.execute("""
    CREATE TABLE IF NOT EXISTS public.denial_rate_counters (
        actor_user_id text NOT NULL,
        window_start timestamptz NOT NULL,
        event_count integer NOT NULL DEFAULT 0,
        PRIMARY KEY (actor_user_id, window_start))""")
    op.execute("REVOKE ALL ON public.denial_rate_counters FROM PUBLIC")
    op.execute("""
        DO $$ BEGIN
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'codelab_app') THEN
            REVOKE ALL ON public.denial_rate_counters FROM codelab_app;
          END IF;
        END $$""")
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
      v_window timestamptz :=
        pg_catalog.date_trunc('hour', pg_catalog.now());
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
      -- Atomic actor-level quota across all target tenants.
      INSERT INTO public.denial_rate_counters
          (actor_user_id, window_start, event_count)
      VALUES (v_uid, v_window, 1)
      ON CONFLICT (actor_user_id, window_start)
      DO UPDATE SET event_count =
          public.denial_rate_counters.event_count + 1
      RETURNING event_count INTO v_count;
      IF v_count > 60 THEN
        RETURN false;  -- rate-limited; API denial still enforced
      END IF;
      -- Bounded storage: drop expired windows opportunistically.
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
    if op.get_bind().dialect.name == "postgresql":
        op.execute("DROP TABLE IF EXISTS public.denial_rate_counters")
