"""Tenant, membership, assessment, assignment, analytics, audit routes."""
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ...database.connection import get_db
from ...models import (Assessment, Assignment, AuditLog, ExecutionJob,
                       Submission, Tenant, TenantMembership, User)
from ...services import (assessment_service, audit_service, auth_service,
                         submission_service, tenant_service)
from ...services.authorization import (TenantContext, correlation_id,
                                       get_current_user, get_tenant_context,
                                       require_super_admin)

router = APIRouter(tags=["tenants"])


class CreateTenantRequest(BaseModel):
    name: str
    slug: str


class InviteRequest(BaseModel):
    email: str
    role: str = "candidate"


class AcceptInviteRequest(BaseModel):
    token: str


class RoleRequest(BaseModel):
    role: str


class AssessmentRequest(BaseModel):
    task_id: str
    title: str | None = None
    description: str = ""
    starts_at: str | None = None
    deadline: str | None = None
    duration_minutes: int | None = None
    max_attempts: int | None = None
    enabled: bool = True


class AssessmentUpdateRequest(BaseModel):
    title: str | None = None
    description: str | None = None
    starts_at: str | None = None
    deadline: str | None = None
    duration_minutes: int | None = None
    max_attempts: int | None = None
    enabled: bool | None = None


class AssignRequest(BaseModel):
    email: str


@router.post("/api/tenants", status_code=201)
def create_tenant(body: CreateTenantRequest, request: Request,
                  db: Session = Depends(get_db),
                  user: User = Depends(get_current_user)):
    return tenant_service.create_tenant(db, user, body.name, body.slug,
                                        correlation_id(request))


@router.get("/api/tenants")
def list_tenants(db: Session = Depends(get_db),
                 user: User = Depends(get_current_user)):
    if user.is_super_admin:
        tenants = db.scalars(select(Tenant).order_by(Tenant.name))
        return {"tenants": [tenant_service.tenant_obj(t) for t in tenants]}
    return {"tenants": [
        {"id": m["tenant_id"], "name": m["tenant_name"],
         "slug": m["tenant_slug"], "status": m["tenant_status"],
         "role": m["role"]}
        for m in auth_service.memberships(db, user.id)]}


@router.get("/api/tenants/{tenant_id}")
def get_tenant(tenant_id: str, ctx: TenantContext = Depends(get_tenant_context)):
    if ctx.tenant.id != tenant_id:
        raise HTTPException(status_code=403, detail="Tenant context mismatch")
    return tenant_service.tenant_obj(ctx.tenant)


@router.patch("/api/tenants/{tenant_id}")
def update_tenant(tenant_id: str, body: dict, request: Request,
                  db: Session = Depends(get_db),
                  ctx: TenantContext = Depends(get_tenant_context)):
    ctx.require_role("tenant_admin")
    if ctx.tenant.id != tenant_id:
        raise HTTPException(status_code=403, detail="Tenant context mismatch")
    if "name" in body:
        ctx.tenant.name = str(body["name"])[:200]
    if "plan" in body and ctx.membership is None:
        ctx.tenant.plan = str(body["plan"])[:50]
    audit_service.record(db, "tenant.updated", actor_user_id=ctx.user.id,
                         tenant_id=ctx.tenant.id, resource_type="tenant",
                         resource_id=ctx.tenant.id,
                         correlation_id=correlation_id(request))
    db.commit()
    return tenant_service.tenant_obj(ctx.tenant)


@router.post("/api/tenants/{tenant_id}/suspend")
def suspend_tenant(tenant_id: str, request: Request,
                   db: Session = Depends(get_db),
                   admin: User = Depends(require_super_admin)):
    tenant = db.get(Tenant, tenant_id)
    if tenant is None:
        raise HTTPException(status_code=404, detail="Tenant not found")
    tenant.status = "suspended"
    audit_service.record(db, "tenant.suspended", actor_user_id=admin.id,
                         tenant_id=tenant.id, resource_type="tenant",
                         resource_id=tenant.id,
                         correlation_id=correlation_id(request))
    db.commit()
    return tenant_service.tenant_obj(tenant)


@router.post("/api/tenants/{tenant_id}/reactivate")
def reactivate_tenant(tenant_id: str, request: Request,
                      db: Session = Depends(get_db),
                      admin: User = Depends(require_super_admin)):
    tenant = db.get(Tenant, tenant_id)
    if tenant is None:
        raise HTTPException(status_code=404, detail="Tenant not found")
    tenant.status = "active"
    audit_service.record(db, "tenant.reactivated", actor_user_id=admin.id,
                         tenant_id=tenant.id, resource_type="tenant",
                         resource_id=tenant.id,
                         correlation_id=correlation_id(request))
    db.commit()
    return tenant_service.tenant_obj(tenant)


@router.get("/api/tenants/{tenant_id}/members")
def members(tenant_id: str, db: Session = Depends(get_db),
            ctx: TenantContext = Depends(get_tenant_context)):
    ctx.require_role("tenant_admin", "assessment_manager", "evaluator")
    if ctx.tenant.id != tenant_id:
        raise HTTPException(status_code=403, detail="Tenant context mismatch")
    return {"members": tenant_service.list_members(db, tenant_id)}


@router.post("/api/tenants/{tenant_id}/invitations", status_code=201)
def invite(tenant_id: str, body: InviteRequest, request: Request,
           db: Session = Depends(get_db),
           ctx: TenantContext = Depends(get_tenant_context)):
    ctx.require_role("tenant_admin")
    if ctx.tenant.id != tenant_id:
        raise HTTPException(status_code=403, detail="Tenant context mismatch")
    return tenant_service.invite_member(db, ctx.user, ctx.tenant, body.email,
                                        body.role, correlation_id(request))


@router.post("/api/invitations/accept")
def accept_invite(body: AcceptInviteRequest, request: Request,
                  db: Session = Depends(get_db),
                  user: User = Depends(get_current_user)):
    return tenant_service.accept_invitation(db, user, body.token,
                                            correlation_id(request))


@router.patch("/api/tenants/{tenant_id}/members/{membership_id}")
def update_member(tenant_id: str, membership_id: str, body: RoleRequest,
                  request: Request, db: Session = Depends(get_db),
                  ctx: TenantContext = Depends(get_tenant_context)):
    ctx.require_role("tenant_admin")
    if ctx.tenant.id != tenant_id:
        raise HTTPException(status_code=403, detail="Tenant context mismatch")
    return tenant_service.update_member_role(
        db, ctx.user, ctx.tenant, membership_id, body.role,
        correlation_id(request))


@router.delete("/api/tenants/{tenant_id}/members/{membership_id}")
def remove_member(tenant_id: str, membership_id: str, request: Request,
                  db: Session = Depends(get_db),
                  ctx: TenantContext = Depends(get_tenant_context)):
    ctx.require_role("tenant_admin")
    if ctx.tenant.id != tenant_id:
        raise HTTPException(status_code=403, detail="Tenant context mismatch")
    return tenant_service.remove_member(db, ctx.user, ctx.tenant,
                                        membership_id, correlation_id(request))


# --- Assessments & assignments ---------------------------------------------
@router.get("/api/assessments")
def list_assessments(db: Session = Depends(get_db),
                     ctx: TenantContext = Depends(get_tenant_context)):
    ctx.require_role("tenant_admin", "assessment_manager", "evaluator")
    rows = db.scalars(select(Assessment).where(
        Assessment.tenant_id == ctx.tenant.id)
        .order_by(Assessment.created_at.desc()))
    return {"assessments": [assessment_service.assessment_obj(a) for a in rows]}


@router.post("/api/assessments", status_code=201)
def create_assessment(body: AssessmentRequest, request: Request,
                      db: Session = Depends(get_db),
                      ctx: TenantContext = Depends(get_tenant_context)):
    ctx.require_role("tenant_admin", "assessment_manager")
    return assessment_service.create_assessment(
        db, ctx, body.model_dump(), correlation_id(request))


@router.patch("/api/assessments/{assessment_id}")
def update_assessment(assessment_id: str, body: AssessmentUpdateRequest,
                      request: Request, db: Session = Depends(get_db),
                      ctx: TenantContext = Depends(get_tenant_context)):
    ctx.require_role("tenant_admin", "assessment_manager")
    return assessment_service.update_assessment(
        db, ctx, assessment_id,
        body.model_dump(exclude_unset=True), correlation_id(request))


@router.post("/api/assessments/{assessment_id}/assign", status_code=201)
def assign(assessment_id: str, body: AssignRequest, request: Request,
           db: Session = Depends(get_db),
           ctx: TenantContext = Depends(get_tenant_context)):
    ctx.require_role("tenant_admin", "assessment_manager")
    return assessment_service.assign_candidate(
        db, ctx, assessment_id, body.email, correlation_id(request))


@router.get("/api/assignments")
def assignments(db: Session = Depends(get_db),
                ctx: TenantContext = Depends(get_tenant_context)):
    return {"assignments": assessment_service.list_assignments(db, ctx)}


@router.get("/api/tenants/{tenant_id}/submissions")
def tenant_submissions(tenant_id: str, db: Session = Depends(get_db),
                       ctx: TenantContext = Depends(get_tenant_context)):
    ctx.require_role("tenant_admin", "assessment_manager", "evaluator")
    if ctx.tenant.id != tenant_id:
        raise HTTPException(status_code=403, detail="Tenant context mismatch")
    rows = db.scalars(select(Submission).where(
        Submission.tenant_id == tenant_id)
        .order_by(Submission.created_at.desc()))
    return {"submissions": [submission_service.submission_obj(s) for s in rows]}


@router.get("/api/tenants/{tenant_id}/analytics")
def analytics(tenant_id: str, db: Session = Depends(get_db),
              ctx: TenantContext = Depends(get_tenant_context)):
    ctx.require_role("tenant_admin", "assessment_manager")
    if ctx.tenant.id != tenant_id:
        raise HTTPException(status_code=403, detail="Tenant context mismatch")

    def count(model, *where):
        return db.scalar(select(func.count()).select_from(model).where(*where)) or 0

    return {
        "tenant_id": tenant_id,
        "members": count(TenantMembership,
                         TenantMembership.tenant_id == tenant_id,
                         TenantMembership.status == "active"),
        "candidates": count(TenantMembership,
                            TenantMembership.tenant_id == tenant_id,
                            TenantMembership.role == "candidate",
                            TenantMembership.status == "active"),
        "assessments": count(Assessment, Assessment.tenant_id == tenant_id),
        "assignments": count(Assignment, Assignment.tenant_id == tenant_id),
        "submissions": count(Submission, Submission.tenant_id == tenant_id),
        "completed_submissions": count(
            Submission, Submission.tenant_id == tenant_id,
            Submission.status == "completed"),
        "execution_jobs": count(ExecutionJob,
                                ExecutionJob.tenant_id == tenant_id),
    }


@router.get("/api/audit")
def audit(db: Session = Depends(get_db),
          ctx: TenantContext = Depends(get_tenant_context)):
    ctx.require_role("tenant_admin")
    stmt = select(AuditLog).order_by(AuditLog.created_at.desc()).limit(200)
    if ctx.membership is not None:
        stmt = stmt.where(AuditLog.tenant_id == ctx.tenant.id)
    return {"events": [audit_service.audit_obj(e) for e in db.scalars(stmt)]}


# --- Platform super-admin ----------------------------------------------------
@router.get("/api/admin/users")
def admin_users(db: Session = Depends(get_db),
                admin: User = Depends(require_super_admin)):
    return {"users": [auth_service.user_obj(u) for u in db.scalars(
        select(User).order_by(User.created_at.desc()))]}


@router.patch("/api/admin/users/{user_id}")
def admin_update_user(user_id: str, body: dict, request: Request,
                      db: Session = Depends(get_db),
                      admin: User = Depends(require_super_admin)):
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    if "status" in body and body["status"] in ("active", "deactivated"):
        user.status = body["status"]
    if "is_super_admin" in body:
        user.is_super_admin = bool(body["is_super_admin"])
    audit_service.record(db, "admin.user_updated", actor_user_id=admin.id,
                         resource_type="user", resource_id=user.id,
                         metadata={"status": user.status},
                         correlation_id=correlation_id(request))
    db.commit()
    return auth_service.user_obj(user)
