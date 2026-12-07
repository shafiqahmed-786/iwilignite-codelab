"""Candidate-side adapter for Task 1 (runs ONLY in the candidate process).

Imports the candidate's task_service and exposes its operations over the
RPC channel. The trusted harness never imports this file or candidate code.
"""
import importlib
import sys
from datetime import datetime

_svc = None


def _serialize(task):
    if task is None or isinstance(task, (bool, int, float, str)):
        return task
    if isinstance(task, dict):
        return {k: _serialize(v) for k, v in task.items()}
    if isinstance(task, (list, tuple)):
        return [_serialize(v) for v in task]
    data = {}
    for key, value in vars(task).items():
        if key.startswith("_"):
            continue
        data[key] = value.isoformat() if isinstance(value, datetime) else value
    return data


def _reset():
    global _svc
    # Fresh module state per test, exactly like a fresh import would give.
    sys.modules.pop("task_service", None)
    module = importlib.import_module("task_service")
    _svc = module.TaskService()
    return {"reset": True}


def handle(op, args):
    if op == "reset":
        return _reset()
    if _svc is None:
        _reset()
    if op == "create_task":
        return _serialize(_svc.create_task(
            args["task_id"], args["title"],
            description=args.get("description", ""),
            priority=args.get("priority", "medium"),
            status=args.get("status", "pending")))
    if op == "get_task":
        return _serialize(_svc.get_task(args["task_id"]))
    if op == "list_tasks":
        return _serialize(_svc.list_tasks(status=args.get("status"),
                                          priority=args.get("priority")))
    if op == "update_status":
        return _serialize(_svc.update_status(args["task_id"], args["status"]))
    if op == "delete_task":
        return _serialize(_svc.delete_task(args["task_id"]))
    raise ValueError(f"Unknown operation: {op}")
