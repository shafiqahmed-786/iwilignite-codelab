import json

from fastapi import HTTPException
from sqlalchemy.orm import Session

from sqlalchemy import func, select

from ..core.config import execution_enabled
from ..models import Assessment, Submission, Task
from ..repositories import WorkspaceRepository
from . import audit_service, execution_service
from .workspace_service import get_authorized_workspace


def submit(db: Session, ctx, workspace_id: int, correlation_id="") -> dict:
    ws = get_authorized_workspace(db, ctx, workspace_id, write=True)
    task = db.get(Task, ws.task_id)
    if ws.assessment_id:
        assessment = db.get(Assessment, ws.assessment_id)
        if assessment is not None and assessment.max_attempts:
            attempts = db.scalar(select(func.count()).select_from(Submission)
                                 .where(Submission.workspace_id == workspace_id)) or 0
            if attempts >= assessment.max_attempts:
                raise HTTPException(status_code=403,
                                    detail="Maximum submission attempts reached")
    if not execution_enabled():
        raise HTTPException(
            status_code=503,
            detail="Task submissions require the isolated execution worker, "
                   "which is disabled in this API-only deployment "
                   "(EXECUTION_ENABLED=false).",
        )
    job = execution_service.execute(db, ctx, workspace_id, mode="test",
                                    correlation_id=correlation_id)
    results = job["test_results"] or {"total": 0, "passed": 0, "failed": 0,
                                      "skipped": 0, "duration_ms": job["duration_ms"],
                                      "tests": []}
    total, passed = results["total"], results["passed"]
    # Completion requires validated results for the FULL trusted suite:
    # zero-test, fabricated, or count/name-mismatched results never pass.
    validation_error = execution_service.validate_test_results(task, results)
    completed = (validation_error is None and job["status"] == "completed"
                 and total > 0 and passed == total
                 and results.get("failed", 0) == 0)
    snapshot = [{"path": f.path, "content": f.content or "",
                 "is_directory": bool(f.is_directory)}
                for f in WorkspaceRepository(db).files(workspace_id)]
    submission = Submission(
        tenant_id=ws.tenant_id, candidate_user_id=ws.candidate_user_id,
        assessment_id=ws.assessment_id,
        workspace_id=workspace_id, task_id=task.id,
        status="completed" if completed else "incomplete",
        passed=passed, total=total,
        test_results_json=json.dumps(results),
        files_snapshot_json=json.dumps(snapshot),
    )
    db.add(submission)
    db.flush()
    audit_service.record(db, "submission.created", actor_user_id=ctx.user.id,
                         tenant_id=ctx.tenant.id, resource_type="submission",
                         resource_id=submission.id,
                         metadata={"status": submission.status,
                                   "passed": passed, "total": total},
                         correlation_id=correlation_id)
    ws.completion_status = "completed" if completed else "in_progress"
    db.commit()
    db.refresh(submission)
    return submission_obj(submission)


def submission_obj(s: Submission) -> dict:
    return {
        "id": s.id, "workspace_id": s.workspace_id, "task_id": s.task_id,
        "tenant_id": s.tenant_id, "candidate_user_id": s.candidate_user_id,
        "assessment_id": s.assessment_id,
        "evaluation_notes": s.evaluation_notes or "",
        "review_notes": s.evaluation_notes or "",
        "reviewed_by": s.reviewed_by,
        "status": s.status, "passed": s.passed, "total": s.total,
        "created_at": s.created_at.isoformat() if s.created_at else "",
        "test_results": json.loads(s.test_results_json or "{}"),
    }


def get_submission(db: Session, ctx, submission_id: int) -> dict:
    s = db.get(Submission, submission_id)
    if s is None or s.tenant_id != ctx.tenant.id:
        raise HTTPException(status_code=404, detail="Submission not found")
    if ctx.role == "candidate" and s.candidate_user_id != ctx.user.id:
        raise HTTPException(status_code=404, detail="Submission not found")
    return submission_obj(s)


def review_submission(db: Session, ctx, submission_id: int, notes: str,
                      correlation_id="") -> dict:
    ctx.require_role("tenant_admin", "assessment_manager", "evaluator")
    s = db.get(Submission, submission_id)
    if s is None or s.tenant_id != ctx.tenant.id:
        raise HTTPException(status_code=404, detail="Submission not found")
    s.evaluation_notes = notes[:10000]
    s.reviewed_by = ctx.user.id
    audit_service.record(db, "submission.reviewed", actor_user_id=ctx.user.id,
                         tenant_id=ctx.tenant.id, resource_type="submission",
                         resource_id=s.id, correlation_id=correlation_id)
    db.commit()
    return submission_obj(s)
