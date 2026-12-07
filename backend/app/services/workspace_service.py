from fastapi import HTTPException
from sqlalchemy.orm import Session

from ..core.security import validate_content_size, validate_path
from ..models import Workspace, WorkspaceFile
from ..repositories import WorkspaceRepository
from . import task_service


def file_obj(f: WorkspaceFile) -> dict:
    return {"path": f.path, "content": f.content or "",
            "is_directory": bool(f.is_directory),
            "updated_at": f.updated_at.isoformat() if f.updated_at else None}


def get_workspace_or_404(db: Session, workspace_id: int) -> Workspace:
    ws = WorkspaceRepository(db).get(workspace_id)
    if ws is None:
        raise HTTPException(status_code=404, detail="Workspace not found")
    return ws


def get_authorized_workspace(db: Session, ctx, workspace_id: int,
                             write: bool = False) -> Workspace:
    """Tenant + ownership check. Cross-tenant/cross-candidate access is
    denied even with a known workspace ID; staff may read, only the
    owning candidate may write/execute/submit."""
    ws = WorkspaceRepository(db).get(workspace_id)
    if ws is None or ws.tenant_id != ctx.tenant.id:
        raise HTTPException(status_code=404, detail="Workspace not found")
    is_owner = ws.candidate_user_id == ctx.user.id
    if write:
        if not is_owner:
            raise HTTPException(
                status_code=403,
                detail="Only the owning candidate may modify this workspace")
    elif not is_owner and ctx.role == "candidate":
        raise HTTPException(status_code=404, detail="Workspace not found")
    return ws


def _tenant_of(db: Session, workspace_id: int):
    ws = WorkspaceRepository(db).get(workspace_id)
    return ws.tenant_id if ws else None


def list_files(db: Session, workspace_id: int) -> list[dict]:
    get_workspace_or_404(db, workspace_id)
    return [file_obj(f) for f in WorkspaceRepository(db).files(workspace_id)]


def _ensure_parent_dirs(db: Session, workspace_id: int, path: str) -> None:
    repo = WorkspaceRepository(db)
    parts = path.split("/")[:-1]
    for i in range(1, len(parts) + 1):
        parent = "/".join(parts[:i])
        if repo.file(workspace_id, parent) is None:
            db.add(WorkspaceFile(tenant_id=_tenant_of(db, workspace_id), workspace_id=workspace_id, path=parent,
                                 content="", is_directory=True))
    db.flush()


def save_file(db: Session, workspace_id: int, path: str, content: str) -> dict:
    get_workspace_or_404(db, workspace_id)
    path = validate_path(path)
    validate_content_size(content)
    repo = WorkspaceRepository(db)
    existing = repo.file(workspace_id, path)
    if existing is not None and existing.is_directory:
        raise HTTPException(status_code=400, detail="Path is a directory")
    _ensure_parent_dirs(db, workspace_id, path)
    if existing is None:
        existing = WorkspaceFile(tenant_id=_tenant_of(db, workspace_id), workspace_id=workspace_id, path=path,
                                 content=content, is_directory=False)
        db.add(existing)
    else:
        existing.content = content
    db.commit()
    db.refresh(existing)
    return file_obj(existing)


def create_file(db: Session, workspace_id: int, path: str, content: str,
                is_directory: bool) -> dict:
    get_workspace_or_404(db, workspace_id)
    path = validate_path(path)
    validate_content_size(content)
    repo = WorkspaceRepository(db)
    if repo.file(workspace_id, path) is not None:
        raise HTTPException(status_code=409, detail="File already exists")
    _ensure_parent_dirs(db, workspace_id, path)
    f = WorkspaceFile(tenant_id=_tenant_of(db, workspace_id), workspace_id=workspace_id, path=path,
                      content="" if is_directory else content,
                      is_directory=is_directory)
    db.add(f)
    db.commit()
    db.refresh(f)
    return file_obj(f)


def rename_file(db: Session, workspace_id: int, path: str, new_path: str) -> dict:
    get_workspace_or_404(db, workspace_id)
    path = validate_path(path)
    new_path = validate_path(new_path)
    repo = WorkspaceRepository(db)
    existing = repo.file(workspace_id, path)
    if existing is None:
        raise HTTPException(status_code=404, detail="File not found")
    if repo.file(workspace_id, new_path) is not None:
        raise HTTPException(status_code=409, detail="Destination already exists")
    _ensure_parent_dirs(db, workspace_id, new_path)
    for f in repo.files(workspace_id):
        if f.path == path or f.path.startswith(path + "/"):
            f.path = new_path + f.path[len(path):]
    db.commit()
    return {"renamed_from": path, "renamed_to": new_path}


def delete_file(db: Session, workspace_id: int, path: str) -> dict:
    get_workspace_or_404(db, workspace_id)
    path = validate_path(path)
    repo = WorkspaceRepository(db)
    if repo.file(workspace_id, path) is None:
        raise HTTPException(status_code=404, detail="File not found")
    for f in repo.files(workspace_id):
        if f.path == path or f.path.startswith(path + "/"):
            db.delete(f)
    db.commit()
    return {"deleted": path}


def reset_workspace(db: Session, workspace_id: int) -> dict:
    ws = get_workspace_or_404(db, workspace_id)
    from ..models import Task
    task = db.get(Task, ws.task_id)
    repo = WorkspaceRepository(db)
    for f in repo.files(workspace_id):
        db.delete(f)
    db.flush()
    starter = task_service._starter_files(task_service.tasks_dir() / task.slug)
    for f in starter:
        db.add(WorkspaceFile(tenant_id=ws.tenant_id, workspace_id=workspace_id, **f))
    ws.completion_status = "in_progress"
    db.commit()
    return {"workspace_id": workspace_id, "files": list_files(db, workspace_id)}
