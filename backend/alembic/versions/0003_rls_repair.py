"""RLS repair: identity-context policies, definer bootstrap/audit
functions, composite tenant FKs, workspace uniqueness fix, CSRF binding.

PostgreSQL: runtime role codelab_app (no superuser/BYPASSRLS, not table
owner), migration role owns tables. Context settings (transaction
local): app.user_id, app.tenant_id, app.system.
SQLite: schema constraints only (no RLS equivalence claimed).
"""
import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

UID = "NULLIF(current_setting('app.user_id', true), '')"
TID = "NULLIF(current_setting('app.tenant_id', true), '')"
SYS = "current_setting('app.system', true) = 'on'"

TENANT_TABLES = ["assessments", "assignments", "workspaces",
                 "workspace_files", "execution_jobs", "submissions"]


def _add_csrf_column(bind):
    cols = {c["name"] for c in sa.inspect(bind).get_columns("refresh_sessions")}
    if "csrf_hash" not in cols:
        with op.batch_alter_table("refresh_sessions") as batch:
            batch.add_column(sa.Column("csrf_hash", sa.String(128),
                                       nullable=False, server_default=""))


def _sqlite_rebuild():
    """Batch-recreate tenant tables with composite FKs and without the
    obsolete UNIQUE(task_id) on workspaces. Data preserved by batch copy."""
    # Explicit rebuild: batch reflection would preserve the unnamed
    # legacy UNIQUE(task_id). New schema omits it and adds composite FKs.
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
    op.execute("PRAGMA foreign_keys=ON")
    for table in ("workspace_files", "execution_jobs", "submissions"):
        with op.batch_alter_table(table, recreate="always") as batch:
            batch.create_foreign_key(
                f"fk_{table}_workspace_tenant", "workspaces",
                ["tenant_id", "workspace_id"], ["tenant_id", "id"])
    with op.batch_alter_table("assignments", recreate="always") as batch:
        batch.create_unique_constraint("uq_assignments_tenant_id",
                                       ["tenant_id", "id"])
        batch.create_foreign_key(
            "fk_assignments_assessment_tenant", "assessments",
            ["tenant_id", "assessment_id"], ["tenant_id", "id"])
    with op.batch_alter_table("assessments", recreate="always") as batch:
        batch.create_unique_constraint("uq_assessments_tenant_id",
                                       ["tenant_id", "id"])


def _pg_constraints(bind):
    op.execute("ALTER TABLE workspaces DROP CONSTRAINT IF EXISTS "
               "workspaces_task_id_key")
    uniques = [
        ("assessments", "uq_assessments_tenant_id", "(tenant_id, id)"),
        ("assignments", "uq_assignments_tenant_id", "(tenant_id, id)"),
        ("workspaces", "uq_workspaces_tenant_id", "(tenant_id, id)"),
        ("workspaces", "uq_workspaces_assignment", "(assignment_id)"),
        ("tenant_memberships", "uq_memberships_tenant_id", "(tenant_id, id)"),
    ]
    for table, name, cols in uniques:
        op.execute(f"""
            DO $$ BEGIN
              IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname='{name}')
              THEN ALTER TABLE {table} ADD CONSTRAINT {name} UNIQUE {cols};
              END IF;
            EXCEPTION WHEN duplicate_object THEN NULL; END $$""")
    fks = [
        ("assignments", "fk_assignments_assessment_tenant",
         "(tenant_id, assessment_id) REFERENCES assessments(tenant_id, id)"),
        ("workspaces", "fk_workspaces_assignment_tenant",
         "(tenant_id, assignment_id) REFERENCES assignments(tenant_id, id)"),
        ("workspaces", "fk_workspaces_assessment_tenant",
         "(tenant_id, assessment_id) REFERENCES assessments(tenant_id, id)"),
        ("workspace_files", "fk_workspace_files_workspace_tenant",
         "(tenant_id, workspace_id) REFERENCES workspaces(tenant_id, id)"),
        ("execution_jobs", "fk_execution_jobs_workspace_tenant",
         "(tenant_id, workspace_id) REFERENCES workspaces(tenant_id, id)"),
        ("submissions", "fk_submissions_workspace_tenant",
         "(tenant_id, workspace_id) REFERENCES workspaces(tenant_id, id)"),
    ]
    for table, name, clause in fks:
        op.execute(f"""
            DO $$ BEGIN
              IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname='{name}')
              THEN ALTER TABLE {table} ADD CONSTRAINT {name}
                   FOREIGN KEY {clause};
              END IF;
            END $$""")
    for stmt in (
        "CREATE INDEX IF NOT EXISTS ix_workspaces_tenant_candidate "
        "ON workspaces(tenant_id, candidate_user_id)",
        "CREATE INDEX IF NOT EXISTS ix_jobs_tenant_candidate "
        "ON execution_jobs(tenant_id, candidate_user_id)",
        "CREATE INDEX IF NOT EXISTS ix_submissions_tenant_candidate "
        "ON submissions(tenant_id, candidate_user_id)",
        "CREATE INDEX IF NOT EXISTS ix_audit_tenant_created "
        "ON audit_logs(tenant_id, created_at)",
    ):
        op.execute(stmt)


def _pg_roles_functions_policies():
    # Roles: created by deployment init where possible; attempt here for
    # local/test clusters. Runtime role must never bypass RLS.
    op.execute("""
    DO $$ BEGIN
      IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='codelab_app')
      THEN CREATE ROLE codelab_app LOGIN PASSWORD 'codelab_app_dev_only'
           NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE;
      END IF;
    EXCEPTION WHEN insufficient_privilege THEN NULL; END $$""")

    functions = [
        """CREATE OR REPLACE FUNCTION app_find_user_by_email(p_email text)
           RETURNS text LANGUAGE sql SECURITY DEFINER
           SET search_path = public AS
           $$ SELECT id FROM users WHERE email = lower(p_email) $$""",
        """CREATE OR REPLACE FUNCTION app_consume_auth_token(
               p_hash text, p_purpose text)
           RETURNS TABLE(user_id text, metadata_json text)
           LANGUAGE sql SECURITY DEFINER SET search_path = public AS
           $$ UPDATE auth_tokens SET used_at = now()
              WHERE token_hash = p_hash AND purpose = p_purpose
                AND used_at IS NULL AND expires_at > now()
              RETURNING user_id, metadata_json $$""",
        """CREATE OR REPLACE FUNCTION app_find_refresh_session(p_hash text)
           RETURNS TABLE(id text, user_id text)
           LANGUAGE sql SECURITY DEFINER SET search_path = public AS
           $$ SELECT id, user_id FROM refresh_sessions
              WHERE token_hash = p_hash $$""",
        """CREATE OR REPLACE FUNCTION app_create_tenant(
               p_user_id text, p_name text, p_slug text)
           RETURNS text LANGUAGE plpgsql SECURITY DEFINER
           SET search_path = public AS $$
           DECLARE v_tenant text;
           BEGIN
             IF p_user_id IS DISTINCT FROM
                NULLIF(current_setting('app.user_id', true), '') THEN
               RAISE EXCEPTION 'creator identity mismatch';
             END IF;
             IF NOT EXISTS (SELECT 1 FROM users WHERE id = p_user_id
                            AND status = 'active') THEN
               RAISE EXCEPTION 'creator not active';
             END IF;
             INSERT INTO tenants (id, name, slug, status, plan, config_json,
                                  created_at, updated_at)
             VALUES (gen_random_uuid()::text, p_name, p_slug, 'active',
                     'standard', '{}', now(), now())
             RETURNING id INTO v_tenant;
             INSERT INTO tenant_memberships
               (id, tenant_id, user_id, role, status, created_at, updated_at)
             VALUES (gen_random_uuid()::text, v_tenant, p_user_id, 'tenant_admin',
                     'active', now(), now());
             RETURN v_tenant;
           END $$""",
        """CREATE OR REPLACE FUNCTION app_accept_invitation(p_hash text)
           RETURNS TABLE(out_tenant_id text, out_role text)
           LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
           DECLARE v_uid text; v_meta jsonb; v_tenant text; v_role text;
           BEGIN
             v_uid := NULLIF(current_setting('app.user_id', true), '');
             IF v_uid IS NULL THEN RETURN; END IF;
             UPDATE auth_tokens SET used_at = now()
             WHERE token_hash = p_hash AND purpose = 'tenant_invite'
               AND used_at IS NULL AND expires_at > now()
             RETURNING metadata_json::jsonb INTO v_meta;
             IF v_meta IS NULL THEN RETURN; END IF;
             IF lower(v_meta->>'email') IS DISTINCT FROM
                (SELECT email FROM users WHERE id = v_uid) THEN
               RAISE EXCEPTION 'invitation email mismatch';
             END IF;
             v_tenant := v_meta->>'tenant_id';
             v_role := v_meta->>'role';
             IF NOT EXISTS (SELECT 1 FROM tenants WHERE id = v_tenant
                            AND status = 'active') THEN
               RAISE EXCEPTION 'tenant not active';
             END IF;
             INSERT INTO tenant_memberships
               (id, tenant_id, user_id, role, status, created_at, updated_at)
             VALUES (gen_random_uuid()::text, v_tenant, v_uid, v_role, 'active',
                     now(), now())
             ON CONFLICT (tenant_id, user_id)
             DO UPDATE SET role = EXCLUDED.role, status = 'active',
                           updated_at = now();
             RETURN QUERY SELECT v_tenant, v_role;
           END $$""",
        """CREATE OR REPLACE FUNCTION app_append_audit(
               p_tenant text, p_actor text, p_action text, p_rtype text,
               p_rid text, p_result text, p_corr text, p_meta jsonb)
           RETURNS void LANGUAGE plpgsql SECURITY DEFINER
           SET search_path = public AS $$
           BEGIN
             IF p_actor IS NOT NULL
                AND current_setting('app.system', true) <> 'on'
                AND p_actor IS DISTINCT FROM
                    NULLIF(current_setting('app.user_id', true), '') THEN
               RAISE EXCEPTION 'audit actor mismatch';
             END IF;
             INSERT INTO audit_logs
               (id, tenant_id, actor_user_id, action, resource_type,
                resource_id, result, correlation_id, metadata_json, created_at)
             VALUES (gen_random_uuid()::text, p_tenant, p_actor, p_action, p_rtype,
                     p_rid, p_result, p_corr, p_meta::text, now());
           END $$""",
    ]
    for fn in functions:
        op.execute(fn)
    for sig in ("app_find_user_by_email(text)",
                "app_consume_auth_token(text, text)",
                "app_find_refresh_session(text)",
                "app_create_tenant(text, text, text)",
                "app_accept_invitation(text)",
                "app_append_audit(text, text, text, text, text, text, text, jsonb)"):
        op.execute(f"REVOKE ALL ON FUNCTION {sig} FROM PUBLIC")
        op.execute(f"""
            DO $$ BEGIN
              IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'codelab_app') THEN
                EXECUTE 'GRANT EXECUTE ON FUNCTION {sig} TO codelab_app';
              ELSE
                EXECUTE 'GRANT EXECUTE ON FUNCTION {sig} TO CURRENT_USER';
              END IF;
            END $$""")

    # Drop prior policies, install identity-context policies.
    tables = ["users", "tenants", "tenant_memberships", "refresh_sessions",
              "auth_tokens", "audit_logs"] + TENANT_TABLES
    for table in tables:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"""
            DO $$ DECLARE p record; BEGIN
              FOR p IN SELECT policyname FROM pg_policies
                       WHERE tablename = '{table}' LOOP
                EXECUTE format('DROP POLICY %I ON {table}', p.policyname);
              END LOOP;
            END $$""")

    def policy(table, name, cmd, using=None, check=None):
        sql = f"CREATE POLICY {name} ON {table} FOR {cmd}"
        if using:
            sql += f" USING ({using})"
        if check:
            sql += f" WITH CHECK ({check})"
        op.execute(sql)

    policy("users", "users_select", "SELECT",
           f"id::text = {UID} OR {SYS} OR EXISTS (SELECT 1 FROM "
           f"tenant_memberships m WHERE m.user_id = users.id "
           f"AND m.tenant_id::text = {TID})")
    policy("users", "users_insert", "INSERT",
           check=f"is_super_admin = false OR {SYS}")
    policy("users", "users_update", "UPDATE",
           f"id::text = {UID} OR {SYS}",
           f"(id::text = {UID} AND is_super_admin = false) OR {SYS}")
    policy("users", "users_delete", "DELETE", SYS)

    policy("tenants", "tenants_select", "SELECT",
           f"id::text = {TID} OR {SYS} OR EXISTS (SELECT 1 FROM "
           f"tenant_memberships m WHERE m.tenant_id = tenants.id "
           f"AND m.user_id::text = {UID})")
    policy("tenants", "tenants_insert", "INSERT", check=SYS)
    policy("tenants", "tenants_update", "UPDATE",
           f"id::text = {TID} OR {SYS}", f"id::text = {TID} OR {SYS}")
    policy("tenants", "tenants_delete", "DELETE", SYS)

    policy("tenant_memberships", "memberships_select", "SELECT",
           f"user_id::text = {UID} OR tenant_id::text = {TID} OR {SYS}")
    policy("tenant_memberships", "memberships_insert", "INSERT", check=SYS)
    policy("tenant_memberships", "memberships_update", "UPDATE",
           f"tenant_id::text = {TID} OR {SYS}",
           f"tenant_id::text = {TID} OR {SYS}")
    policy("tenant_memberships", "memberships_delete", "DELETE",
           f"tenant_id::text = {TID} OR {SYS}")

    policy("refresh_sessions", "sessions_all", "ALL",
           f"user_id::text = {UID} OR {SYS}",
           f"user_id::text = {UID} OR {SYS}")
    policy("auth_tokens", "tokens_select", "SELECT",
           f"user_id::text = {UID} OR {SYS}")
    policy("auth_tokens", "tokens_insert", "INSERT",
           check=f"user_id::text = {UID} OR {SYS} OR "
                 f"(user_id IS NULL AND {TID} IS NOT NULL)")
    policy("auth_tokens", "tokens_update", "UPDATE",
           f"user_id::text = {UID} OR {SYS}",
           f"user_id::text = {UID} OR {SYS}")
    policy("auth_tokens", "tokens_delete", "DELETE", SYS)

    policy("audit_logs", "audit_select", "SELECT",
           f"tenant_id::text = {TID} OR {SYS}")
    # No insert/update/delete policies: writes only via app_append_audit.

    for table in TENANT_TABLES:
        policy(table, f"{table}_tenant_all", "ALL",
               f"tenant_id::text = {TID} OR {SYS}",
               f"tenant_id::text = {TID} OR {SYS}")

    # Definer functions run as table owner (migration role, trusted
    # deployment identity). FORCE RLS would otherwise block their narrow
    # inserts; owner-scoped policies permit exactly the function paths.
    # The runtime role cannot assume this identity.
    for table, cmds in (
            ("audit_logs", ("INSERT",)),
            ("tenants", ("SELECT", "INSERT")),
            ("tenant_memberships", ("SELECT", "INSERT", "UPDATE")),
            ("users", ("SELECT",)),
            ("auth_tokens", ("SELECT", "UPDATE")),
            ("refresh_sessions", ("SELECT",))):
        for cmd in cmds:
            clause = "WITH CHECK (true)" if cmd == "INSERT" else \
                "USING (true) WITH CHECK (true)" if cmd == "UPDATE" else \
                "USING (true)"
            op.execute(f"""
                DO $$ BEGIN
                  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'codelab_migrator') THEN
                    EXECUTE 'CREATE POLICY owner_{cmd.lower()} ON {table} FOR {cmd} TO codelab_migrator {clause}';
                  ELSE
                    EXECUTE 'CREATE POLICY owner_{cmd.lower()} ON {table} FOR {cmd} TO CURRENT_USER {clause}';
                  END IF;
                END $$""")

    # Grants for runtime role (RLS still restricts every row).
    grant_sql = [
        "GRANT SELECT, INSERT, UPDATE ON users TO codelab_app",
        "GRANT SELECT, INSERT, UPDATE ON tenants TO codelab_app",
        "GRANT SELECT, INSERT, UPDATE, DELETE ON tenant_memberships TO codelab_app",
        "GRANT SELECT, INSERT, UPDATE, DELETE ON refresh_sessions TO codelab_app",
        "GRANT SELECT, INSERT, UPDATE ON auth_tokens TO codelab_app",
        "GRANT SELECT ON audit_logs TO codelab_app",
        "REVOKE INSERT, UPDATE, DELETE ON audit_logs FROM codelab_app",
        *[f"GRANT SELECT, INSERT, UPDATE, DELETE ON {table} TO codelab_app" for table in TENANT_TABLES],
        "GRANT SELECT, INSERT, UPDATE ON tasks TO codelab_app",
        "GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO codelab_app",
    ]
    joined = "; ".join(grant_sql)
    op.execute(f"""
        DO $$ BEGIN
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'codelab_app') THEN
            {joined};
          END IF;
        END $$""")


def upgrade() -> None:
    bind = op.get_bind()
    _add_csrf_column(bind)
    if bind.dialect.name == "postgresql":
        _pg_constraints(bind)
        _pg_roles_functions_policies()
    else:
        _sqlite_rebuild()


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        for table in ["users", "tenants", "tenant_memberships",
                      "refresh_sessions", "auth_tokens", "audit_logs"] + TENANT_TABLES:
            op.execute(f"""
                DO $$ DECLARE p record; BEGIN
                  FOR p IN SELECT policyname FROM pg_policies
                           WHERE tablename = '{table}' LOOP
                    EXECUTE format('DROP POLICY %I ON {table}', p.policyname);
                  END LOOP;
                END $$""")
    with op.batch_alter_table("refresh_sessions") as batch:
        batch.drop_column("csrf_hash")
