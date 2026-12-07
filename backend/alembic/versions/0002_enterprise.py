"""Enterprise upgrade: auth, tenants, RBAC, assessments, audit, RLS.

Upgrade path from FINAL_V2 (0001): existing tasks/workspaces/files/jobs/
submissions are preserved; legacy workspaces are backfilled into a
'legacy' tenant owned by a disabled legacy user so no data is lost and
no unauthenticated access remains. Fresh installs run 0001 then 0002.
PostgreSQL gets Row-Level Security; SQLite uses app-level scoping.
"""
import uuid

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

TENANT_TABLES = ["tenant_memberships", "assessments", "assignments",
                 "workspaces", "workspace_files", "execution_jobs",
                 "submissions", "audit_logs"]


def _new_tables(metadata):
    for name in ("users", "tenants", "tenant_memberships", "refresh_sessions",
                 "auth_tokens", "assessments", "assignments", "audit_logs"):
        metadata.tables[name].create(op.get_bind(), checkfirst=True)


def upgrade() -> None:
    from app.database.base import Base
    from app import models  # noqa: F401  (register metadata)

    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing = set(inspector.get_table_names())

    # New enterprise tables (skip any already created by create_all).
    _new_tables(Base.metadata)

    def add_column(table, column):
        cols = {c["name"] for c in inspector.get_columns(table)}
        if column.name not in cols:
            with op.batch_alter_table(table) as batch:
                batch.add_column(column)

    # Ownership columns on existing tables.
    add_column("workspaces", sa.Column("tenant_id", sa.String(36), nullable=True))
    add_column("workspaces", sa.Column("candidate_user_id", sa.String(36), nullable=True))
    add_column("workspaces", sa.Column("assignment_id", sa.String(36), nullable=True))
    add_column("workspaces", sa.Column("assessment_id", sa.String(36), nullable=True))
    add_column("workspace_files", sa.Column("tenant_id", sa.String(36), nullable=True))
    for table in ("execution_jobs", "submissions"):
        add_column(table, sa.Column("tenant_id", sa.String(36), nullable=True))
        add_column(table, sa.Column("candidate_user_id", sa.String(36), nullable=True))
        add_column(table, sa.Column("assessment_id", sa.String(36), nullable=True))
    add_column("submissions", sa.Column("evaluation_notes", sa.Text(),
                                        nullable=False, server_default=""))
    add_column("submissions", sa.Column("reviewed_by", sa.String(36), nullable=True))

    # Workspaces are per-assignment now, not one-per-task globally.
    if bind.dialect.name == "postgresql":
        op.execute("ALTER TABLE workspaces DROP CONSTRAINT IF EXISTS "
                   "workspaces_task_id_key")

    # Backfill legacy rows into a disabled legacy tenant/user.
    legacy_tenant = str(uuid.uuid4())
    legacy_user = str(uuid.uuid4())
    now = "CURRENT_TIMESTAMP"
    bind.execute(sa.text(
        "INSERT INTO tenants (id, name, slug, status, plan, config_json, "
        f"created_at, updated_at) VALUES (:id, 'Legacy (pre-enterprise)', "
        f"'legacy', 'disabled', 'legacy', '{{}}', {now}, {now})"),
        {"id": legacy_tenant})
    bind.execute(sa.text(
        "INSERT INTO users (id, name, email, password_hash, email_verified, "
        "status, is_super_admin, failed_login_count, created_at, updated_at) "
        f"VALUES (:id, 'Legacy Workspace Owner', 'legacy@invalid.local', NULL, "
        f"false, 'deactivated', false, 0, {now}, {now})"),
        {"id": legacy_user})
    for table in ("workspaces", "workspace_files", "execution_jobs", "submissions"):
        bind.execute(sa.text(
            f"UPDATE {table} SET tenant_id = :tid WHERE tenant_id IS NULL"),
            {"tid": legacy_tenant})
    for table in ("workspaces", "execution_jobs", "submissions"):
        bind.execute(sa.text(
            f"UPDATE {table} SET candidate_user_id = :uid "
            "WHERE candidate_user_id IS NULL"), {"uid": legacy_user})

    # PostgreSQL Row-Level Security: tenant context via transaction-local
    # settings set by the authorization dependency (app.tenant_id /
    # app.bypass_rls). FORCE so table owners are also constrained.
    if bind.dialect.name == "postgresql":
        for table in TENANT_TABLES:
            op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
            op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
            op.execute(
                f"CREATE POLICY tenant_isolation ON {table} USING ("
                "current_setting('app.bypass_rls', true) = 'on' OR "
                "tenant_id = current_setting('app.tenant_id', true)) "
                "WITH CHECK ("
                "current_setting('app.bypass_rls', true) = 'on' OR "
                "tenant_id = current_setting('app.tenant_id', true))")


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        for table in TENANT_TABLES:
            op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {table}")
            op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
    for table in ("audit_logs", "assignments", "assessments", "auth_tokens",
                  "refresh_sessions", "tenant_memberships", "tenants", "users"):
        op.drop_table(table)
    # Ownership columns are left in place on downgrade (data preservation).
