from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...database.connection import get_db
from ...models import Assignment, Assessment, Task, Workspace
from ...repositories import TaskRepository, WorkspaceRepository
from ...services import task_service
from ...services.authorization import TenantContext, get_tenant_context
from ...services.workspace_service import file_obj

router = APIRouter(prefix="/api/tasks", tags=["tasks"])


def _task_or_404(db: Session, task_id: str) -> Task:
    task = TaskRepository(db).get_task(task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    return task


def _candidate_workspace(db: Session, ctx: TenantContext,
                         task_id: str) -> Workspace | None:
    return db.scalar(select(Workspace).where(
        Workspace.tenant_id == ctx.tenant.id,
        Workspace.candidate_user_id == ctx.user.id,
        Workspace.task_id == task_id))


def _require_task_access(db: Session, ctx: TenantContext, task: Task):
    """Candidates see only tasks assigned to them in this tenant."""
    if ctx.role != "candidate":
        return None
    ws = _candidate_workspace(db, ctx, task.id)
    if ws is None:
        raise HTTPException(status_code=404, detail="Task not found")
    return ws


@router.get("")
def list_tasks(db: Session = Depends(get_db),
               ctx: TenantContext = Depends(get_tenant_context)):
    out = []
    for t in TaskRepository(db).list_tasks():
        ws = _candidate_workspace(db, ctx, t.id)
        if ctx.role == "candidate" and ws is None:
            continue
        out.append(task_service.task_summary(db, t, ws))
    return {"tasks": out}


@router.get("/{task_id}")
def get_task(task_id: str, db: Session = Depends(get_db),
             ctx: TenantContext = Depends(get_tenant_context)):
    task = _task_or_404(db, task_id)
    ws = _require_task_access(db, ctx, task)
    summary = task_service.task_summary(db, task, ws)
    starter = task_service._starter_files(task_service.tasks_dir() / task.slug)
    summary["instructions"] = task.instructions
    summary["starter_files"] = [f["path"] for f in starter]
    return summary


@router.get("/{task_id}/files")
def get_task_files(task_id: str, db: Session = Depends(get_db),
                   ctx: TenantContext = Depends(get_tenant_context)):
    task = _task_or_404(db, task_id)
    ws = _require_task_access(db, ctx, task)
    files = [file_obj(f) for f in WorkspaceRepository(db).files(ws.id)] if ws else []
    return {"task_id": task.id, "files": files}


@router.get("/{task_id}/tests")
def get_task_tests(task_id: str, db: Session = Depends(get_db),
                   ctx: TenantContext = Depends(get_tenant_context)):
    task = _task_or_404(db, task_id)
    _require_task_access(db, ctx, task)
    infos = task_service.test_infos(task.slug)
    return {"task_id": task.id, "test_count": len(infos), "tests": infos}
