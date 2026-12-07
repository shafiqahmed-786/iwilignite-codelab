"""Task service with working CRUD. Implement search_tasks().

See the task instructions for the exact specification.
"""
from dataclasses import dataclass, field
from datetime import datetime, timezone

VALID_STATUSES = {"pending", "in_progress", "completed"}
VALID_PRIORITIES = {"low", "medium", "high"}
PRIORITY_ORDER = {"low": 0, "medium": 1, "high": 2}


@dataclass
class Task:
    id: int
    title: str
    description: str = ""
    priority: str = "medium"
    status: str = "pending"
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


class TaskService:
    def __init__(self):
        self._tasks = {}
        self._order = []

    def create_task(self, task_id, title, description="", priority="medium",
                    status="pending", created_at=None):
        if not isinstance(task_id, int) or task_id <= 0:
            raise ValueError("task_id must be a positive int")
        if not title or not title.strip():
            raise ValueError("title must be non-empty")
        if priority not in VALID_PRIORITIES:
            raise ValueError(f"Invalid priority: {priority!r}")
        if status not in VALID_STATUSES:
            raise ValueError(f"Invalid status: {status!r}")
        if task_id in self._tasks:
            raise ValueError(f"Duplicate task id: {task_id}")
        task = Task(id=task_id, title=title, description=description,
                    priority=priority, status=status,
                    created_at=created_at or datetime.now(timezone.utc))
        self._tasks[task_id] = task
        self._order.append(task_id)
        return task

    def get_task(self, task_id):
        if task_id not in self._tasks:
            raise KeyError(task_id)
        return self._tasks[task_id]

    def list_tasks(self):
        return [self._tasks[i] for i in self._order]

    def delete_task(self, task_id):
        if task_id not in self._tasks:
            raise KeyError(task_id)
        del self._tasks[task_id]
        self._order.remove(task_id)
        return True

    def search_tasks(self, query="", status=None, priority=None,
                     sort_by="created_at", descending=False,
                     page=1, page_size=10):
        """Search, filter, sort and paginate tasks.

        Returns {"items", "total", "page", "page_size", "total_pages"}.
        Candidate task: implement per the instructions.
        """
        raise NotImplementedError("search_tasks is not implemented yet")
