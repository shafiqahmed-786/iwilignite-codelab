from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ...database.connection import get_db
from ...schemas.schemas import SubmissionRequest
from ...services import submission_service
from ...services.authorization import TenantContext, correlation_id, get_tenant_context

router = APIRouter(prefix="/api/submissions", tags=["submissions"])


class ReviewRequest(BaseModel):
    notes: str


@router.post("", status_code=201)
def create_submission(body: SubmissionRequest, request: Request,
                      db: Session = Depends(get_db),
                      ctx: TenantContext = Depends(get_tenant_context)):
    return submission_service.submit(db, ctx, body.workspace_id,
                                     correlation_id(request))


@router.get("/{submission_id}")
def get_submission(submission_id: int, db: Session = Depends(get_db),
                   ctx: TenantContext = Depends(get_tenant_context)):
    return submission_service.get_submission(db, ctx, submission_id)


@router.post("/{submission_id}/review")
def review_submission(submission_id: int, body: ReviewRequest,
                      request: Request, db: Session = Depends(get_db),
                      ctx: TenantContext = Depends(get_tenant_context)):
    return submission_service.review_submission(
        db, ctx, submission_id, body.notes, correlation_id(request))
