#!/usr/bin/env python3
"""Trusted test harness runner — a process candidate code never enters.

Security design (process boundary):

* This process runs under a dedicated harness UID, separate from the
  candidate runtime UID and from the worker supervisor.
* Candidate-controlled modules are NEVER imported here. The candidate
  workspace is not on ``sys.path`` (not appended, not prepended — absent),
  there is no PYTHONPATH, and the interpreter runs in isolated mode
  (``python -I``). Trusted tests communicate with the candidate runtime
  only over a controlled IPC channel (JSON-lines RPC socketpair, or HTTP
  over a Unix-domain socket) and assert on serialized responses.
* Therefore candidate code cannot inspect this process's stack, plugin
  manager, hooks, globals, memory, or environment, and cannot modify
  test reports or JUnit output. There is no in-process mechanism to
  manipulate: the boundary is the operating system's.
* Real pytest is imported from site-packages and verified there before
  collection; plugin autoload is disabled by the worker environment,
  addopts are forced empty, and only the trusted directory is collected.

Usage: python -I trusted_runner.py --trusted DIR --junit FILE
Exit code is pytest's exit code (99 if the integrity check fails).
"""
from __future__ import annotations

import argparse
import os
import sys


def _fail(message: str) -> int:
    print(f"[trusted-harness] INTEGRITY FAILURE: {message}", file=sys.stderr)
    return 99


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--trusted", required=True)
    parser.add_argument("--junit", required=True)
    args = parser.parse_args()
    trusted = os.path.realpath(args.trusted)

    # Sanitize sys.path: no cwd, no script dir, nothing candidate-shaped.
    script_dir = os.path.dirname(os.path.realpath(__file__))
    sys.path = [
        p for p in sys.path
        if p not in ("", ".")
        and os.path.realpath(p) not in (script_dir, os.getcwd())
    ]

    import pytest  # noqa: E402

    pytest_file = os.path.realpath(pytest.__file__)
    if "site-packages" not in pytest_file and "dist-packages" not in pytest_file:
        return _fail(f"pytest not loaded from installed packages: {pytest_file}")
    print(f"[trusted-harness] pytest {pytest.__version__} from {pytest_file} "
          f"(pid {os.getpid()}, uid {os.getuid()}; candidate code runs in "
          f"a separate process)", flush=True)

    return int(pytest.main([
        trusted,
        "-q",
        "-p", "no:cacheprovider",
        "-o", "addopts=",
        "--rootdir", trusted,
        f"--junitxml={args.junit}",
    ]))


if __name__ == "__main__":
    sys.exit(main())
