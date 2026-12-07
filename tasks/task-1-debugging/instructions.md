# Debug the Task Management Service

**Difficulty:** Intermediate · **Language:** Python

## Overview
`task_service.py` implements an in-memory task management service, but it was
shipped with several bugs. Your job is to find and fix them. Do **not** change
the public API (class name, method names, or signatures).

## Expected behaviour (the specification)
- `TaskService.create_task(task_id, title, description="", priority="medium", status="pending")`
  - `task_id` must be a positive `int`; otherwise raise `ValueError`.
  - `title` must be non-empty after stripping whitespace; otherwise `ValueError`.
  - `priority` must be one of `{"low", "medium", "high"}`; otherwise `ValueError`.
  - `status` must be one of `{"pending", "in_progress", "completed"}`; otherwise `ValueError`.
  - Creating a task whose `task_id` already exists must raise `ValueError`
    and must **not** overwrite the existing task.
  - On success, returns the created `Task`.
- `get_task(task_id)` returns the `Task`, or raises `KeyError` if missing.
- `list_tasks(status=None, priority=None)` returns tasks matching **all**
  supplied filters (no filter = all tasks), in creation order. An invalid
  filter value raises `ValueError`.
- `update_status(task_id, new_status)` validates `new_status` against the
  valid statuses (`ValueError` if invalid), raises `KeyError` if the task is
  missing, persists the change, and returns the updated `Task`.
- `delete_task(task_id)` removes the task and returns `True`; raises
  `KeyError` if the task does not exist.

## How to run
- **Run Code** executes `main.py`, a small demo.
- **Run Tests** executes the predefined trusted test suite against your code.

## Acceptance criteria
All predefined tests pass. The task is complete only when every test passes.
