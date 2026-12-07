"""Candidate-side adapter for Task 2 (runs ONLY in the candidate process).

Imports the candidate's task_service and exposes CRUD + search over the
RPC channel. The trusted harness never imports this file or candidate code.
"""
import importlib
import sys
from datetime import datetime

_svc = None


def _serialize(value):
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, dict):
        return {k: _serialize(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_serialize(v) for v in value]
    data = {}
    for key, val in vars(value).items():
        if key.startswith("_"):
            continue
        data[key] = val.isoformat() if isinstance(val, datetime) else val
    return data


def _reset():
    global _svc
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
        created_at = args.get("created_at")
        return _serialize(_svc.create_task(
            args["task_id"], args["title"],
            description=args.get("description", ""),
            priority=args.get("priority", "medium"),
            status=args.get("status", "pending"),
            created_at=datetime.fromisoformat(created_at) if created_at else None))
    if op == "search_tasks":
        return _serialize(_svc.search_tasks(
            query=args.get("query", ""),
            status=args.get("status"),
            priority=args.get("priority"),
            sort_by=args.get("sort_by", "created_at"),
            descending=args.get("descending", False),
            page=args.get("page", 1),
            page_size=args.get("page_size", 10)))
    raise ValueError(f"Unknown operation: {op}")
