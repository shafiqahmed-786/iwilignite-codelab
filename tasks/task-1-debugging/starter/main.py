"""Demo entrypoint. Run Code executes this file."""
from task_service import TaskService


def main():
    svc = TaskService()
    svc.create_task(1, "Write report", "Quarterly summary", priority="high")
    svc.create_task(2, "Review PR", "Sandbox feature", priority="medium")
    svc.create_task(3, "Water plants", priority="low", status="completed")
    print("All tasks:")
    for task in svc.list_tasks():
        print(f"  #{task.id} [{task.status}] ({task.priority}) {task.title}")
    print("Pending tasks:", [t.id for t in svc.list_tasks(status="pending")])
    svc.update_status(1, "in_progress")
    print("Task 1 status now:", svc.get_task(1).status)


if __name__ == "__main__":
    main()
