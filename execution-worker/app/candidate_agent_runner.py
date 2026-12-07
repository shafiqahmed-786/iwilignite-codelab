#!/usr/bin/env python3
"""Candidate-side RPC agent runner.

This process runs as the dedicated candidate UID and is the ONLY place
candidate modules are imported during test execution. It loads a
task adapter (supplied by the backend, written read-only by the worker)
and serves JSON-lines RPC over an inherited Unix socketpair fd.

Protocol: one JSON object per line.
  request:  {"id": int, "op": str, "args": {...}}
  response: {"id": int, "ok": true, "result": <json>}
         or {"id": int, "ok": false,
             "error": {"type": str, "message": str}}

The trusted harness performs all assertions on these serialized
responses. Nothing this process returns is trusted as a test result;
it can only describe candidate behaviour, exactly like a real service
answering requests. It has no access to the harness process, its
memory, environment, hooks, or result files.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import socket
import sys

MAX_LINE_BYTES = 1024 * 1024


def load_adapter(path: str):
    spec = importlib.util.spec_from_file_location("codelab_task_adapter", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--adapter", required=True)
    parser.add_argument("--workspace", required=True)
    args = parser.parse_args()

    # Candidate code is importable here — this is the candidate process.
    # Workspace goes LAST so candidate modules cannot shadow the agent's
    # own stdlib/site-packages imports (json.py, socket.py, ...).
    if args.workspace not in sys.path:
        sys.path.append(args.workspace)
    os.chdir(args.workspace)

    fd = int(os.environ["CODELAB_RPC_FD"])
    conn = socket.fromfd(fd, socket.AF_UNIX, socket.SOCK_STREAM)
    stream = conn.makefile("rwb", buffering=0)

    try:
        adapter = load_adapter(args.adapter)
        load_error = None
    except BaseException as exc:  # adapter itself is ours; report, don't die
        adapter = None
        load_error = exc

    while True:
        line = stream.readline(MAX_LINE_BYTES + 1)
        if not line:
            return 0  # harness closed the channel; job over
        if len(line) > MAX_LINE_BYTES:
            return 2
        try:
            request = json.loads(line)
            req_id = request["id"]
            op = request["op"]
            op_args = request.get("args") or {}
        except Exception:
            return 2  # malformed request from harness; nothing sensible to do
        try:
            if adapter is None:
                raise RuntimeError(f"adapter failed to load: {load_error}")
            result = adapter.handle(op, op_args)
            response = {"id": req_id, "ok": True, "result": result}
        except BaseException as exc:
            # Candidate errors (including SystemExit from candidate code)
            # are data for the harness, never control flow here.
            response = {"id": req_id, "ok": False,
                        "error": {"type": type(exc).__name__,
                                  "message": str(exc)[:2000]}}
        try:
            payload = json.dumps(response).encode() + b"\n"
        except (TypeError, ValueError) as exc:
            payload = json.dumps(
                {"id": req_id, "ok": False,
                 "error": {"type": "SerializationError",
                           "message": str(exc)[:500]}}).encode() + b"\n"
        if len(payload) > MAX_LINE_BYTES:
            payload = json.dumps(
                {"id": req_id, "ok": False,
                 "error": {"type": "ResponseTooLarge",
                           "message": "candidate response exceeded 1MB"}}).encode() + b"\n"
        stream.write(payload)


if __name__ == "__main__":
    sys.exit(main())
