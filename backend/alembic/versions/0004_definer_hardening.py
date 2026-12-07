"""R2: SECURITY DEFINER hardening + SQLite workspace FK/index repair.

PostgreSQL: every definer function recreated with
search_path = pg_catalog, public, pg_temp and schema-qualified
references (temp objects cannot shadow trusted relations).
app_append_audit: fail-closed NULL handling, actor must match
app.user_id, tenant must match app.tenant_id (or NULL for auth events,
or system context). Cross-tenant denial events use the narrow
app_append_denial_audit (fixed action, actor validated).
SQLite: rebuild workspaces with full FK set + indexes, data preserved.
"""
import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

SP = "SET search_path = pg_catalog, public, pg_temp"

FUNCTIONS = [
    f"""CREATE OR REPLACE FUNCTION public.app_find_user_by_email(p_email text)
       RETURNS text LANGUAGE sql SECURITY DEFINER {SP} AS
       $$ SELECT id FROM public.users WHERE email = pg_catalog.lower(p_email) $$""",
    f"""CREATE OR REPLACE FUNCTION public.app_consume_auth_token(
           p_hash text, p_purpose text)
       RETURNS TABLE(user_id text, metadata_json text)
       LANGUAGE sql SECURITY DEFINER {SP} AS
       $$ UPDATE public.auth_tokens SET used_at = pg_catalog.now()
          WHERE token_hash = p_hash AND purpose = p_purpose
            AND used_at IS NULL AND expires_at > pg_catalog.now()
          RETURNING user_id, metadata_json $$""",
    f"""CREATE OR REPLACE FUNCTION public.app_find_refresh_session(p_hash text)
       RETURNS TABLE(id text, user_id text)
       LANGUAGE sql SECURITY DEFINER {SP} AS
       $$ SELECT id, user_id FROM public.refresh_sessions
          WHERE token_hash = p_hash $$""",
    f"""CREATE OR REPLACE FUNCTION public.app_create_tenant(
           p_user_id text, p_name text, p_slug text)
       RETURNS text LANGUAGE plpgsql SECURITY DEFINER {SP} AS $$
       DECLARE v_tenant text;
       BEGIN
         IF p_user_id IS DISTINCT FROM
            nullif(pg_catalog.current_setting('app.user_id', true), '') THEN
           RAISE EXCEPTION 'creator identity mismatch';
         END IF;
         IF NOT EXISTS (SELECT 1 FROM public.users WHERE id = p_user_id
                        AND status = 'active') THEN
           RAISE EXCEPTION 'creator not active';
         END IF;
         INSERT INTO public.tenants (id, name, slug, status, plan, config_json,
                              created_at, updated_at)
         VALUES (pg_catalog.gen_random_uuid()::text, p_name, p_slug, 'active',
                 'standard', '{{}}', pg_catalog.now(), pg_catalog.now())
         RETURNING id INTO v_tenant;
         INSERT INTO public.tenant_memberships
           (id, tenant_id, user_id, role, status, created_at, updated_at)
         VALUES (pg_catalog.gen_random_uuid()::text, v_tenant, p_user_id,
                 'tenant_admin', 'active', pg_catalog.now(), pg_catalog.now());
         RETURN v_tenant;
       END $$""",
    f"""CREATE OR REPLACE FUNCTION public.app_accept_invitation(p_hash text)
       RETURNS TABLE(out_tenant_id text, out_role text)
       LANGUAGE plpgsql SECURITY DEFINER {SP} AS $$
       DECLARE v_uid text; v_meta jsonb; v_tenant text; v_role text;
       BEGIN
         v_uid := nullif(
           pg_catalog.current_setting('app.user_id', true), '');
         IF v_uid IS NULL THEN RETURN; END IF;
         UPDATE public.auth_tokens SET used_at = pg_catalog.now()
         WHERE token_hash = p_hash AND purpose = 'tenant_invite'
           AND used_at IS NULL AND expires_at > pg_catalog.now()
         RETURNING metadata_json::jsonb INTO v_meta;
         IF v_meta IS NULL THEN RETURN; END IF;
         IF pg_catalog.lower(v_meta->>'email') IS DISTINCT FROM
            (SELECT email FROM public.users WHERE id = v_uid) THEN
           RAISE EXCEPTION 'invitation email mismatch';
         END IF;
         v_tenant := v_meta->>'tenant_id';
         v_role := v_meta->>'role';
         IF NOT EXISTS (SELECT 1 FROM public.tenants WHERE id = v_tenant
                        AND status = 'active') THEN
           RAISE EXCEPTION 'tenant not active';
         END IF;
         INSERT INTO public.tenant_memberships
           (id, tenant_id, user_id, role, status, created_at, updated_at)
         VALUES (pg_catalog.gen_random_uuid()::text, v_tenant, v_uid, v_role,
                 'active', pg_catalog.now(), pg_catalog.now())
         ON CONFLICT (tenant_id, user_id)
         DO UPDATE SET role = EXCLUDED.role, status = 'active',
                       updated_at = pg_catalog.now();
         RETURN QUERY SELECT v_tenant, v_role;
       END $$""",
    f"""CREATE OR REPLACE FUNCTION public.app_append_audit(
           p_tenant text, p_actor text, p_action text, p_rtype text,
           p_rid text, p_result text, p_corr text, p_meta jsonb)
       RETURNS void LANGUAGE plpgsql SECURITY DEFINER {SP} AS $$
       DECLARE
         v_system boolean := coalesce(
           pg_catalog.current_setting('app.system', true), 'off') = 'on';
         v_uid text := nullif(
           pg_catalog.current_setting('app.user_id', true), '');
         v_tid text := nullif(
           pg_catalog.current_setting('app.tenant_id', true), '');
       BEGIN
         IF NOT v_system THEN
           IF p_actor IS NULL OR p_actor IS DISTINCT FROM v_uid THEN
             RAISE EXCEPTION 'audit actor mismatch';
           END IF;
           IF p_tenant IS NOT NULL AND p_tenant IS DISTINCT FROM v_tid THEN
             RAISE EXCEPTION 'audit tenant mismatch';
           END IF;
         END IF;
         IF p_action IS NULL OR pg_catalog.length(p_action) > 100
            OR pg_catalog.length(coalesce(p_meta::text, '')) > 4000 THEN
           RAISE EXCEPTION 'audit payload rejected';
         END IF;
         INSERT INTO public.audit_logs
           (id, tenant_id, actor_user_id, action, resource_type,
            resource_id, result, correlation_id, metadata_json, created_at)
         VALUES (pg_catalog.gen_random_uuid()::text, p_tenant, p_actor,
                 p_action, p_rtype, p_rid, p_result, p_corr,
                 p_meta::text, pg_catalog.now());
       END $$""",
    f"""CREATE OR REPLACE FUNCTION public.app_append_denial_audit(
           p_target_tenant text, p_rtype text, p_rid text, p_corr text)
       RETURNS void LANGUAGE plpgsql SECURITY DEFINER {SP} AS $$
       DECLARE
         v_uid text := nullif(
           pg_catalog.current_setting('app.user_id', true), '');
       BEGIN
         IF v_uid IS NULL THEN
           RAISE EXCEPTION 'denial audit requires authenticated actor';
         END IF;
         INSERT INTO public.audit_logs
           (id, tenant_id, actor_user_id, action, resource_type,
            resource_id, result, correlation_id, metadata_json, created_at)
         VALUES (pg_catalog.gen_random_uuid()::text, p_target_tenant, v_uid,
                 'authz.tenant_access_denied', p_rtype, p_rid, 'denied',
                 p_corr, '{{}}', pg_catalog.now());
       END $$""",
]

SIGNATURES = [
    "app_find_user_by_email(text)", "app_consume_auth_token(text, text)",
    "app_find_refresh_session(text)", "app_create_tenant(text, text, text)",
    "app_accept_invitation(text)",
    "app_append_audit(text, text, text, text, text, text, text, jsonb)",
    "app_append_denial_audit(text, text, text, text)",
]


def _pg():
    for fn in FUNCTIONS:
        op.execute(fn)
    for sig in SIGNATURES:
        op.execute(f"REVOKE ALL ON FUNCTION public.{sig} FROM PUBLIC")
        op.execute(f"""
            DO $$ BEGIN
              IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'codelab_app') THEN
                EXECUTE 'GRANT EXECUTE ON FUNCTION public.{sig} TO codelab_app';
              ELSE
                EXECUTE 'GRANT EXECUTE ON FUNCTION public.{sig} TO CURRENT_USER';
              END IF;
            END $$""")
    # Runtime role cannot create/shadow trusted objects.
    op.execute("REVOKE CREATE ON SCHEMA public FROM PUBLIC")
    op.execute("""
        DO $$ BEGIN
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'codelab_app') THEN
            REVOKE CREATE ON SCHEMA public FROM codelab_app;
            GRANT USAGE ON SCHEMA public TO codelab_app;
          END IF;
        END $$""")


def _sqlite():
    bind = op.get_bind()
    cols = sa.inspect(bind).get_columns("workspaces")
    col_defs, col_names = [], []
    for c in cols:
        col_names.append(c["name"])
        definition = f'"{c["name"]}" {c["type"]}'
        if not c["nullable"]:
            definition += " NOT NULL"
        col_defs.append(definition)
    col_defs += [
        "PRIMARY KEY (id)",
        "UNIQUE (tenant_id, id)",
        "UNIQUE (assignment_id)",
        "FOREIGN KEY (task_id) REFERENCES tasks (id)",
        "FOREIGN KEY (tenant_id) REFERENCES tenants (id)",
        "FOREIGN KEY (candidate_user_id) REFERENCES users (id)",
        "FOREIGN KEY (tenant_id, assignment_id) "
        "REFERENCES assignments (tenant_id, id)",
        "FOREIGN KEY (tenant_id, assessment_id) "
        "REFERENCES assessments (tenant_id, id)",
    ]
    names = ", ".join(f'"{n}"' for n in col_names)
    op.execute("PRAGMA foreign_keys=OFF")
    op.execute(f"CREATE TABLE workspaces_new ({', '.join(col_defs)})")
    op.execute(f"INSERT INTO workspaces_new ({names}) SELECT {names} "
               "FROM workspaces")
    op.execute("DROP TABLE workspaces")
    op.execute("ALTER TABLE workspaces_new RENAME TO workspaces")
    for idx, table, cols_ in (
            ("ix_workspaces_tenant", "workspaces", "tenant_id"),
            ("ix_workspaces_candidate", "workspaces", "candidate_user_id"),
            ("ix_workspaces_assignment", "workspaces", "assignment_id"),
            ("ix_workspaces_assessment", "workspaces", "assessment_id"),
            ("ix_workspace_files_workspace", "workspace_files", "workspace_id"),
            ("ix_execution_jobs_workspace", "execution_jobs", "workspace_id"),
            ("ix_submissions_workspace", "submissions", "workspace_id")):
        op.execute(f"CREATE INDEX IF NOT EXISTS {idx} ON {table} ({cols_})")
    op.execute("PRAGMA foreign_keys=ON")


def upgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        _pg()
    else:
        _sqlite()


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute("DROP FUNCTION IF EXISTS "
                   "public.app_append_denial_audit(text, text, text, text)")
