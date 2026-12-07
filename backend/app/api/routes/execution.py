from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from ...database.connection import get_db
from ...models import ExecutionJob
from ...schemas.schemas import RunRequest, TestRequest
from ...services import execution_service
from ...services.authorization import TenantContext, correlation_id, get_tenant_context

router = APIRouter(prefix="/api/execution", tags=["execution"])


@router.post("/run")
def run_code(body: RunRequest, request: Request, db: Session = Depends(get_db),
             ctx: TenantContext = Depends(get_tenant_context)):
    return execution_service.execute(db, ctx, body.workspace_id, mode="run",
                                     entrypoint=body.entrypoint,
                                     correlation_id=correlation_id(request))


@router.post("/test")
def run_tests(body: TestRequest, request: Request, db: Session = Depends(get_db),
              ctx: TenantContext = Depends(get_tenant_context)):
    return execution_service.execute(db, ctx, body.workspace_id, mode="test",
                                     correlation_id=correlation_id(request))


@router.get("/{job_id}")
def get_job(job_id: int, db: Session = Depends(get_db),
            ctx: TenantContext = Depends(get_tenant_context)):
    job = db.get(ExecutionJob, job_id)
    if job is None or job.tenant_id != ctx.tenant.id:
        raise HTTPException(status_code=404, detail="Execution job not found")
    if ctx.role == "candidate" and job.candidate_user_id != ctx.user.id:
        raise HTTPException(status_code=404, detail="Execution job not found")
    return execution_service.job_obj(job)
