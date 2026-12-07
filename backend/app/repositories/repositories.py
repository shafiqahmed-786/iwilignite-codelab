"""Thin repository layer over SQLAlchemy sessions."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Submission, Task, Workspace, WorkspaceFile


class TaskRepository:
    def __init__(self, db: Session):
        self.db = db

    def list_tasks(self) -> list[Task]:
        return list(self.db.scalars(select(Task).order_by(Task.id)))

    def get_task(self, task_id: str) -> Task | None:
        return self.db.get(Task, task_id)


class WorkspaceRepository:
    def __init__(self, db: Session):
        self.db = db

    def get(self, workspace_id: int) -> Workspace | None:
        return self.db.get(Workspace, workspace_id)

    def get_by_task(self, task_id: str) -> Workspace | None:
        return self.db.scalar(select(Workspace).where(Workspace.task_id == task_id))

    def files(self, workspace_id: int) -> list[WorkspaceFile]:
        return list(self.db.scalars(
            select(WorkspaceFile)
            .where(WorkspaceFile.workspace_id == workspace_id)
            .order_by(WorkspaceFile.path)))

    def file(self, workspace_id: int, path: str) -> WorkspaceFile | None:
        return self.db.scalar(select(WorkspaceFile).where(
            WorkspaceFile.workspace_id == workspace_id,
            WorkspaceFile.path == path))

    def last_submission(self, workspace_id: int) -> Submission | None:
        return self.db.scalar(select(Submission)
                              .where(Submission.workspace_id == workspace_id)
                              .order_by(Submission.id.desc()))
