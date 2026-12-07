"""Tenant-owned assessments + candidate assignments + isolated workspaces."""
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.security import normalize_email
from ..models import (Assessment, Assignment, Task, TenantMembership, User,
                      Workspace, WorkspaceFile)
from . import audit_service, task_service
from .authorization import TenantContext


def assessment_obj(a: Assessment) -> dict:
    return {"id": a.id, "tenant_id": a.tenant_id, "task_id": a.task_id,
            "title": a.title, "description": a.description,
            "starts_at": a.starts_at.isoformat() if a.starts_at else None,
            "deadline": a.deadline.isoformat() if a.deadline else None,
            "duration_minutes": a.duration_minutes,
            "max_attempts": a.max_attempts, "enabled": bool(a.enabled),
            "created_at": a.created_at.isoformat() if a.created_at else None}


def create_assessment(db: Session, ctx: TenantContext, body: dict,
                      correlation_id="") -> dict:
    task = db.get(Task, body.get("task_id", ""))
    if task is None:
        raise HTTPException(status_code=404, detail="Task template not found")
    a = Assessment(
        tenant_id=ctx.tenant.id, task_id=task.id,
        title=(body.get("title") or task.title).strip(),
        description=body.get("description", ""),
        starts_at=_parse_dt(body.get("starts_at")),
        deadline=_parse_dt(body.get("deadline")),
        duration_minutes=body.get("duration_minutes"),
        max_attempts=body.get("max_attempts"),
        enabled=body.get("enabled", True), created_by=ctx.user.id)
    db.add(a)
    db.flush()
    audit_service.record(db, "assessment.created", actor_user_id=ctx.user.id,
                         tenant_id=ctx.tenant.id, resource_type="assessment",
                         resource_id=a.id, correlation_id=correlation_id)
    db.commit()
    return assessment_obj(a)


def _parse_dt(value):
    if not value:
        return None
    if isinstance(value, datetime):
        return value
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))


def get_assessment(db: Session, ctx: TenantContext,
                   assessment_id: str) -> Assessment:
    a = db.scalar(select(Assessment).where(
        Assessment.id == assessment_id,
        Assessment.tenant_id == ctx.tenant.id))
    if a is None:
        raise HTTPException(status_code=404, detail="Assessment not found")
    return a


def update_assessment(db: Session, ctx: TenantContext, assessment_id: str,
                      body: dict, correlation_id="") -> dict:
    a = get_assessment(db, ctx, assessment_id)
    for field in ("title", "description", "duration_minutes",
                  "max_attempts", "enabled"):
        if field in body and body[field] is not None:
            setattr(a, field, body[field])
    for field in ("starts_at", "deadline"):
        if field in body:
            setattr(a, field, _parse_dt(body[field]))
    audit_service.record(db, "assessment.updated", actor_user_id=ctx.user.id,
                         tenant_id=ctx.tenant.id, resource_type="assessment",
                         resource_id=a.id, correlation_id=correlation_id)
    db.commit()
    return assessment_obj(a)


def assign_candidate(db: Session, ctx: TenantContext, assessment_id: str,
                     email: str, correlation_id="") -> dict:
    assessment = get_assessment(db, ctx, assessment_id)
    email = normalize_email(email)
    from . import auth_service
    from ..database.context import set_context
    candidate = auth_service.find_user_by_email(db, email)
    # Restore actor identity (lookup set candidate context on PG)
    set_context(db, user_id=ctx.user.id, tenant_id=ctx.tenant.id)
    if candidate is None:
        raise HTTPException(
            status_code=404,
            detail="Candidate account not found; invite them to the tenant first")
    membership = db.scalar(select(TenantMembership).where(
        TenantMembership.tenant_id == ctx.tenant.id,
        TenantMembership.user_id == candidate.id,
        TenantMembership.status == "active"))
    if membership is None:
        raise HTTPException(status_code=403,
                            detail="Candidate is not an active tenant member")
    existing = db.scalar(select(Assignment).where(
        Assignment.assessment_id == assessment.id,
        Assignment.candidate_user_id == candidate.id))
    if existing is not None:
        workspace = db.scalar(select(Workspace).where(
            Workspace.assignment_id == existing.id))
        return assignment_obj(db, existing, assessment, workspace)
    assignment = Assignment(tenant_id=ctx.tenant.id,
                            assessment_id=assessment.id,
                            candidate_user_id=candidate.id)
    db.add(assignment)
    db.flush()
    workspace = create_workspace_for_assignment(db, ctx.tenant.id, assignment,
                                               assessment)
    audit_service.record(db, "assessment.assigned", actor_user_id=ctx.user.id,
                         tenant_id=ctx.tenant.id, resource_type="assignment",
                         resource_id=assignment.id,
                         metadata={"candidate_user_id": candidate.id,
                                   "assessment_id": assessment.id},
                         correlation_id=correlation_id)
    db.commit()
    return assignment_obj(db, assignment, assessment, workspace)


def create_workspace_for_assignment(db: Session, tenant_id: str,
                                    assignment: Assignment,
                                    assessment: Assessment) -> Workspace:
    task = db.get(Task, assessment.task_id)
    workspace = Workspace(
        tenant_id=tenant_id, candidate_user_id=assignment.candidate_user_id,
        assignment_id=assignment.id, assessment_id=assessment.id,
        task_id=assessment.task_id, completion_status="not_started")
    db.add(workspace)
    db.flush()
    for f in task_service._starter_files(task_service.tasks_dir() / task.slug):
        db.add(WorkspaceFile(tenant_id=tenant_id, workspace_id=workspace.id, **f))
    from ..database.context import get_context
    audit_service.record(db, "workspace.created",
                         actor_user_id=get_context(db)["user_id"] or None,
                         tenant_id=tenant_id, resource_type="workspace",
                         resource_id=workspace.id)
    db.flush()
    return workspace


def assignment_obj(db: Session, assignment: Assignment,
                   assessment: Assessment | None = None,
                   workspace: Workspace | None = None) -> dict:
    assessment = assessment or db.get(Assessment, assignment.assessment_id)
    workspace = workspace or db.scalar(select(Workspace).where(
        Workspace.assignment_id == assignment.id))
    return {"id": assignment.id, "tenant_id": assignment.tenant_id,
            "assessment_id": assignment.assessment_id,
            "candidate_user_id": assignment.candidate_user_id,
            "title": assessment.title if assessment else "",
            "task_id": assessment.task_id if assessment else None,
            "status": assignment.status,
            "deadline": assessment.deadline.isoformat()
            if assessment and assessment.deadline else None,
            "workspace_id": workspace.id if workspace else None,
            "completion_status": workspace.completion_status
            if workspace else "not_started",
            "assigned_at": assignment.assigned_at.isoformat()
            if assignment.assigned_at else None}


def list_assignments(db: Session, ctx: TenantContext) -> list[dict]:
    stmt = select(Assignment).where(Assignment.tenant_id == ctx.tenant.id)
    if ctx.role == "candidate":
        stmt = stmt.where(Assignment.candidate_user_id == ctx.user.id)
    return [assignment_obj(db, a) for a in db.scalars(
        stmt.order_by(Assignment.assigned_at.desc()))]


def validate_assignment_active(db: Session, workspace: Workspace) -> None:
    """Assessment window/attempt checks before execution/submission."""
    if not workspace.assignment_id:
        return
    assessment = db.get(Assessment, workspace.assessment_id)
    if assessment is None:
        return
    now = datetime.now(timezone.utc)
    if not assessment.enabled:
        raise HTTPException(status_code=403, detail="Assessment is disabled")
    starts = assessment.starts_at
    if starts and starts.tzinfo is None:
        starts = starts.replace(tzinfo=timezone.utc)
    if starts and now < starts:
        raise HTTPException(status_code=403,
                            detail="Assessment has not started yet")
    deadline = assessment.deadline
    if deadline and deadline.tzinfo is None:
        deadline = deadline.replace(tzinfo=timezone.utc)
    if deadline and now > deadline:
        raise HTTPException(status_code=403, detail="Assessment deadline passed")
