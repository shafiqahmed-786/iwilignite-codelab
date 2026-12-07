"""In-memory task management service.

NOTE FOR CANDIDATE: this module contains several bugs. Fix them so the
behaviour matches the specification in the task instructions. Do not change
the public API.
"""
from dataclasses import dataclass, field
from datetime import datetime, timezone

VALID_STATUSES = {"pending", "in_progress", "completed"}
VALID_PRIORITIES = {"low", "medium", "high"}


@dataclass
class Task:
    id: int
    title: str
    description: str = ""
    priority: str = "medium"
    status: str = "pending"
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


class TaskService:
    """A tiny in-memory task store."""

    def __init__(self):
        self._tasks = {}

    def create_task(self, task_id, title, description="", priority="medium", status="pending"):
        # BUG HUNT: validation below is incomplete / wrong in places.
        if status not in VALID_STATUSES:
            raise ValueError(f"Invalid status: {status!r}")
        # (priority, title, id and duplicate checks are missing/broken)
        task = Task(id=task_id, title=title, description=description,
                    priority=priority, status=status)
        self._tasks[task_id] = task
        return task

    def get_task(self, task_id):
        return self._tasks.get(task_id, {})

    def list_tasks(self, status=None, priority=None):
        tasks = list(self._tasks.values())
        if status is not None:
            tasks = [t for t in tasks if t.status != status]
        if priority is not None:
            tasks = [t for t in tasks if t.priority == priority]
        return tasks

    def update_status(self, task_id, new_status):
        if task_id not in self._tasks:
            raise KeyError(task_id)
        if new_status not in VALID_STATUSES:
            raise ValueError(f"Invalid status: {new_status!r}")
        task = self._tasks[task_id]
        updated = Task(id=task.id, title=task.title, description=task.description,
                       priority=task.priority, status=new_status,
                       created_at=task.created_at)
        return updated

    def delete_task(self, task_id):
        self._tasks.pop(task_id, None)
        return True
