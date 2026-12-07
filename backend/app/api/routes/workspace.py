from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from ...core.security import validate_path
from ...database.connection import get_db
from ...repositories import WorkspaceRepository
from ...schemas.schemas import CreateFileRequest, RenameFileRequest, SaveFileRequest
from ...services import audit_service, workspace_service
from ...services.authorization import TenantContext, correlation_id, get_tenant_context
from ...services.workspace_service import file_obj, get_authorized_workspace

router = APIRouter(prefix="/api/workspaces", tags=["workspaces"])


@router.get("/{workspace_id}")
def get_workspace(workspace_id: int, db: Session = Depends(get_db),
                  ctx: TenantContext = Depends(get_tenant_context)):
    ws = get_authorized_workspace(db, ctx, workspace_id)
    last = WorkspaceRepository(db).last_submission(workspace_id)
    return {"id": ws.id, "task_id": ws.task_id, "tenant_id": ws.tenant_id,
            "candidate_user_id": ws.candidate_user_id,
            "assignment_id": ws.assignment_id,
            "assessment_id": ws.assessment_id,
            "completion_status": ws.completion_status,
            "created_at": ws.created_at.isoformat() if ws.created_at else None,
            "updated_at": ws.updated_at.isoformat() if ws.updated_at else None,
            "last_submission_id": last.id if last else None}


@router.get("/{workspace_id}/files")
def list_files(workspace_id: int, db: Session = Depends(get_db),
               ctx: TenantContext = Depends(get_tenant_context)):
    get_authorized_workspace(db, ctx, workspace_id)
    return {"workspace_id": workspace_id,
            "files": workspace_service.list_files(db, workspace_id)}


@router.get("/{workspace_id}/files/content")
def file_content(workspace_id: int, path: str, db: Session = Depends(get_db),
                 ctx: TenantContext = Depends(get_tenant_context)):
    get_authorized_workspace(db, ctx, workspace_id)
    path = validate_path(path)
    f = WorkspaceRepository(db).file(workspace_id, path)
    if f is None:
        raise HTTPException(status_code=404, detail="File not found")
    return {"path": f.path, "content": f.content or "",
            "is_directory": bool(f.is_directory)}


@router.put("/{workspace_id}/files")
def save_file(workspace_id: int, body: SaveFileRequest,
              db: Session = Depends(get_db),
              ctx: TenantContext = Depends(get_tenant_context)):
    get_authorized_workspace(db, ctx, workspace_id, write=True)
    return workspace_service.save_file(db, workspace_id, body.path, body.content)


@router.post("/{workspace_id}/files", status_code=201)
def create_file(workspace_id: int, body: CreateFileRequest,
                db: Session = Depends(get_db),
                ctx: TenantContext = Depends(get_tenant_context)):
    get_authorized_workspace(db, ctx, workspace_id, write=True)
    return workspace_service.create_file(db, workspace_id, body.path,
                                         body.content, body.is_directory)


@router.patch("/{workspace_id}/files")
def rename_file(workspace_id: int, body: RenameFileRequest,
                db: Session = Depends(get_db),
                ctx: TenantContext = Depends(get_tenant_context)):
    get_authorized_workspace(db, ctx, workspace_id, write=True)
    return workspace_service.rename_file(db, workspace_id, body.path, body.new_path)


@router.delete("/{workspace_id}/files")
def delete_file(workspace_id: int, path: str, db: Session = Depends(get_db),
                ctx: TenantContext = Depends(get_tenant_context)):
    get_authorized_workspace(db, ctx, workspace_id, write=True)
    return workspace_service.delete_file(db, workspace_id, path)


@router.post("/{workspace_id}/reset")
def reset_workspace(workspace_id: int, request: Request,
                    db: Session = Depends(get_db),
                    ctx: TenantContext = Depends(get_tenant_context)):
    get_authorized_workspace(db, ctx, workspace_id, write=True)
    result = workspace_service.reset_workspace(db, workspace_id)
    audit_service.record(db, "workspace.reset", actor_user_id=ctx.user.id,
                         tenant_id=ctx.tenant.id, resource_type="workspace",
                         resource_id=workspace_id,
                         correlation_id=correlation_id(request), commit=True)
    return result
