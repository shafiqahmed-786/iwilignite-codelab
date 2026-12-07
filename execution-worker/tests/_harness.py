"""Shared helpers for worker tests using the process-separated harness."""
import ast
import os
from pathlib import Path

_HERE = Path(__file__).resolve()
REPO = _HERE.parents[1] if (_HERE.parents[1] / "tasks").is_dir() else _HERE.parents[2]

# Generic candidate-side adapter: call a function in a candidate module.
GENERIC_AGENT = {
    "kind": "rpc",
    "content": (
        "import importlib, sys\n"
        "def handle(op, args):\n"
        "    if op == 'reset':\n"
        "        return {'reset': True}\n"
        "    if op == 'call':\n"
        "        mod = importlib.import_module(args['module'])\n"
        "        fn = getattr(mod, args['function'])\n"
        "        return fn(*args.get('args', []), **args.get('kwargs', {}))\n"
        "    if op == 'getattr':\n"
        "        mod = importlib.import_module(args['module'])\n"
        "        return getattr(mod, args['name'])\n"
        "    raise ValueError(op)\n"
    ),
}

# Trusted-side RPC client fixture used by generic worker tests.
GENERIC_CONFTEST = (
    "import json, os, socket\n"
    "import pytest\n"
    "class Rpc:\n"
    "    def __init__(self):\n"
    "        fd = int(os.environ['CODELAB_RPC_FD'])\n"
    "        self.sock = socket.fromfd(fd, socket.AF_UNIX, socket.SOCK_STREAM)\n"
    "        self.sock.settimeout(10)\n"
    "        self.stream = self.sock.makefile('rwb', buffering=0)\n"
    "        self.n = 0\n"
    "    def call(self, op, **args):\n"
    "        self.n += 1\n"
    "        self.stream.write(json.dumps({'id': self.n, 'op': op, 'args': args}).encode() + b'\\n')\n"
    "        resp = json.loads(self.stream.readline())\n"
    "        assert resp['id'] == self.n\n"
    "        if not resp['ok']:\n"
    "            raise RuntimeError(resp['error']['type'] + ': ' + resp['error']['message'])\n"
    "        return resp['result']\n"
    "@pytest.fixture(scope='session')\n"
    "def rpc():\n"
    "    return Rpc()\n"
)


def task_files(slug):
    """(starter_files, trusted_files, expected_names, agent) for a real task."""
    base = REPO / "tasks" / slug

    def under(sub):
        out = []
        for p in sorted((base / sub).rglob("*")):
            if p.is_file():
                out.append({"path": p.relative_to(base / sub).as_posix(),
                            "content": p.read_text(encoding="utf-8",
                                                    errors="replace")})
        return out

    trusted = under("tests")
    names = [n.name for f in trusted
             if os.path.basename(f["path"]).startswith("test_")
             for n in ast.walk(ast.parse(f["content"]))
             if isinstance(n, ast.FunctionDef) and n.name.startswith("test_")]
    import json
    kind = json.loads((base / "task.json").read_text())["harness"]["kind"]
    agent = {"kind": kind, "content": (base / "agent.py").read_text()}
    return under("starter"), trusted, names, agent
