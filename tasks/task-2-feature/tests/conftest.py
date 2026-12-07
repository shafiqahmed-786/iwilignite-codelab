"""Trusted harness client for Task 2.

Runs in the trusted pytest process. Candidate code is NEVER imported
here: operations are sent over a Unix socketpair to the candidate
runtime process, and assertions run on the serialized responses.
"""
import json
import os
import socket
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

BASE = datetime(2026, 1, 1, tzinfo=timezone.utc)
_ERROR_TYPES = {"ValueError": ValueError, "KeyError": KeyError,
                "TypeError": TypeError, "AttributeError": AttributeError,
                "NotImplementedError": NotImplementedError,
                "RuntimeError": RuntimeError}


class CandidateError(RuntimeError):
    pass


class RpcClient:
    def __init__(self):
        fd = int(os.environ["CODELAB_RPC_FD"])
        self._sock = socket.fromfd(fd, socket.AF_UNIX, socket.SOCK_STREAM)
        self._sock.settimeout(10)
        self._stream = self._sock.makefile("rwb", buffering=0)
        self._next_id = 0

    def call(self, op, **args):
        self._next_id += 1
        req_id = self._next_id
        self._stream.write(json.dumps(
            {"id": req_id, "op": op, "args": args}).encode() + b"\n")
        line = self._stream.readline(1024 * 1024 + 1)
        if not line:
            raise CandidateError("candidate runtime closed the RPC channel")
        response = json.loads(line)
        if response.get("id") != req_id:
            raise CandidateError("candidate RPC response id mismatch")
        if response.get("ok"):
            return response.get("result")
        error = response.get("error") or {}
        exc_type = _ERROR_TYPES.get(error.get("type"), CandidateError)
        raise exc_type(error.get("message", "candidate error"))


def _ns(value):
    if isinstance(value, dict):
        return SimpleNamespace(**{k: _ns(v) for k, v in value.items()})
    if isinstance(value, list):
        return [_ns(v) for v in value]
    return value


class TaskServiceProxy:
    """Same public API as the candidate TaskService, over RPC."""

    def __init__(self, client):
        self._client = client

    def reset(self):
        return self._client.call("reset")

    def create_task(self, task_id, title, description="", priority="medium",
                    status="pending", created_at=None):
        return _ns(self._client.call(
            "create_task", task_id=task_id, title=title,
            description=description, priority=priority, status=status,
            created_at=created_at.isoformat() if created_at else None))

    def search_tasks(self, query="", status=None, priority=None,
                     sort_by="created_at", descending=False,
                     page=1, page_size=10):
        result = self._client.call(
            "search_tasks", query=query, status=status, priority=priority,
            sort_by=sort_by, descending=descending, page=page,
            page_size=page_size)
        if isinstance(result, dict) and "items" in result:
            result = {**result, "items": _ns(result["items"])}
        return result


@pytest.fixture(scope="session")
def _rpc():
    return RpcClient()


@pytest.fixture()
def svc(_rpc):
    proxy = TaskServiceProxy(_rpc)
    proxy.reset()
    proxy.create_task(1, "Fix login bug", "Auth token expires",
                      priority="high", status="pending", created_at=BASE)
    proxy.create_task(2, "Write docs", "Document the LOGIN flow",
                      priority="low", status="in_progress",
                      created_at=BASE + timedelta(hours=1))
    proxy.create_task(3, "Deploy API", "Ship release", priority="medium",
                      status="completed",
                      created_at=BASE + timedelta(hours=2))
    proxy.create_task(4, "Login page redesign", "New UI", priority="high",
                      status="pending",
                      created_at=BASE + timedelta(hours=3))
    proxy.create_task(5, "Refactor billing", "Cleanup", priority="low",
                      status="pending",
                      created_at=BASE + timedelta(hours=4))
    return proxy
