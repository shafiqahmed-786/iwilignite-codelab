"""Opt-in demo seed (SEED_DEMO_ACCOUNTS=true, local development only).

Creates a demo tenant with admin + candidate and assigns all three task
templates, so the IDE is usable immediately after `docker compose up`.
Passwords come from env; defaults are documented dev-only values and
seeding is OFF unless explicitly enabled.
"""
import os

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.security import hash_password
from ..models import Assessment, Task, Tenant, TenantMembership, User
from . import assessment_service
from ..database.context import set_context
from .authorization import TenantContext


def seed_demo(db: Session) -> None:
    if os.environ.get("SEED_DEMO_ACCOUNTS", "false").lower() != "true":
        return
    set_context(db, system=True)
    if db.scalar(select(Tenant).where(Tenant.slug == "demo")):
        return
    admin = User(name="Demo Admin", email="admin@demo.local",
                 password_hash=hash_password(
                     os.environ.get("DEMO_ADMIN_PASSWORD", "DemoAdmin123")),
                 email_verified=True)
    candidate = User(name="Demo Candidate", email="candidate@demo.local",
                     password_hash=hash_password(
                         os.environ.get("DEMO_CANDIDATE_PASSWORD",
                                        "DemoCandidate123")),
                     email_verified=True)
    tenant = Tenant(name="Demo Organization", slug="demo", plan="demo")
    db.add_all([admin, candidate, tenant])
    db.flush()
    db.add_all([
        TenantMembership(tenant_id=tenant.id, user_id=admin.id,
                         role="tenant_admin"),
        TenantMembership(tenant_id=tenant.id, user_id=candidate.id,
                         role="candidate"),
    ])
    db.flush()
    membership = db.scalar(select(TenantMembership).where(
        TenantMembership.tenant_id == tenant.id,
        TenantMembership.user_id == admin.id))
    ctx = TenantContext(user=admin, tenant=tenant, membership=membership)
    for task in db.scalars(select(Task).order_by(Task.id)):
        assessment = Assessment(tenant_id=tenant.id, task_id=task.id,
                                title=task.title, created_by=admin.id)
        db.add(assessment)
        db.flush()
        assessment_service.assign_candidate(db, ctx, assessment.id,
                                            candidate.email)
    db.commit()
