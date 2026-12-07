"""Demo entrypoint. Run Code executes this file."""
from datetime import datetime, timedelta, timezone
from task_service import TaskService


def main():
    svc = TaskService()
    base = datetime(2026, 1, 1, tzinfo=timezone.utc)
    svc.create_task(1, "Fix login bug", "Auth token expires early",
                    priority="high", created_at=base)
    svc.create_task(2, "Write docs", "Document the login flow",
                    priority="low", status="in_progress",
                    created_at=base + timedelta(hours=1))
    svc.create_task(3, "Deploy API", "Ship release", priority="medium",
                    status="completed", created_at=base + timedelta(hours=2))
    try:
        result = svc.search_tasks(query="login")
        print("Search 'login':", [t.id for t in result["items"]],
              "total:", result["total"])
    except NotImplementedError:
        print("search_tasks is not implemented yet — that's your task!")


if __name__ == "__main__":
    main()
