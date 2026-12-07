"""Trusted harness client for Task 1.

Runs in the trusted pytest process. Candidate code is NEVER imported
here: operations are sent over a Unix socketpair to the candidate
runtime process, and assertions run on the serialized responses.
"""
import json
import os
import socket
from types import SimpleNamespace

import pytest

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
                    status="pending"):
        return _ns(self._client.call(
            "create_task", task_id=task_id, title=title,
            description=description, priority=priority, status=status))

    def get_task(self, task_id):
        result = self._client.call("get_task", task_id=task_id)
        return _ns(result) if isinstance(result, dict) and result else result

    def list_tasks(self, status=None, priority=None):
        return _ns(self._client.call("list_tasks", status=status,
                                     priority=priority))

    def update_status(self, task_id, status):
        return _ns(self._client.call("update_status", task_id=task_id,
                                     status=status))

    def delete_task(self, task_id):
        return self._client.call("delete_task", task_id=task_id)


@pytest.fixture(scope="session")
def _rpc():
    return RpcClient()


@pytest.fixture()
def svc(_rpc):
    proxy = TaskServiceProxy(_rpc)
    proxy.reset()
    proxy.create_task(1, "Write report", "Quarterly summary", priority="high")
    proxy.create_task(2, "Review PR", "Sandbox feature", priority="medium")
    proxy.create_task(3, "Water plants", priority="low", status="completed")
    return proxy
