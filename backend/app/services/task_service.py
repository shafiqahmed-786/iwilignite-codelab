"""Task definitions are read from tasks/<slug>/ on disk at seed time.

Trusted test source is read ONLY here (to forward to the worker and to count
/ name tests). It is never returned by any API endpoint.
"""
import ast
import json
import logging
from pathlib import Path

from sqlalchemy.orm import Session

from ..core.config import tasks_dir
from ..models import Task, Workspace, WorkspaceFile
from ..repositories import WorkspaceRepository

logger = logging.getLogger(__name__)


def _task_dirs() -> list[Path]:
    base = tasks_dir()
    if not base.is_dir():
        logger.warning("Tasks directory not found: %s", base)
        return []
    return sorted(p for p in base.iterdir() if (p / "task.json").is_file())


def _starter_files(task_dir: Path) -> list[dict]:
    starter = task_dir / "starter"
    files = []
    if not starter.is_dir():
        return files
    for p in sorted(starter.rglob("*")):
        rel = p.relative_to(starter).as_posix()
        if p.is_dir():
            files.append({"path": rel, "content": "", "is_directory": True})
        else:
            files.append({"path": rel,
                          "content": p.read_text(encoding="utf-8", errors="replace"),
                          "is_directory": False})
    return files


def trusted_test_files(slug: str) -> list[dict]:
    """Read trusted tests from disk. Backend-internal only."""
    tests_dir = tasks_dir() / slug / "tests"
    out = []
    if tests_dir.is_dir():
        for p in sorted(tests_dir.rglob("*.py")):
            out.append({"path": p.relative_to(tests_dir).as_posix(),
                        "content": p.read_text(encoding="utf-8", errors="replace")})
    return out


def harness_info(slug: str) -> dict | None:
    """Candidate-runtime agent for the process-separated test harness.

    The agent runs ONLY in the candidate process; the trusted harness
    communicates with it over IPC and never imports candidate code.
    """
    task_dir = tasks_dir() / slug
    meta_file = task_dir / "task.json"
    if not meta_file.is_file():
        return None
    meta = json.loads(meta_file.read_text(encoding="utf-8"))
    harness = meta.get("harness") or {}
    agent_file = task_dir / harness.get("agent", "agent.py")
    if harness.get("kind") not in ("rpc", "http-uds") or not agent_file.is_file():
        return None
    return {"kind": harness["kind"],
            "content": agent_file.read_text(encoding="utf-8")}


def test_infos(slug: str) -> list[dict]:
    """Test names + first docstring line only — never source code."""
    infos = []
    for f in trusted_test_files(slug):
        if not Path(f["path"]).name.startswith("test_"):
            continue
        try:
            tree = ast.parse(f["content"])
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) \
                    and node.name.startswith("test_"):
                doc = ast.get_docstring(node) or ""
                infos.append({"name": node.name,
                              "description": doc.splitlines()[0] if doc else
                              node.name.replace("test_", "").replace("_", " ").capitalize()})
    return infos


def seed_tasks(db: Session) -> None:
    """Idempotently seed task templates. Workspaces are created per
    candidate assignment, never globally."""
    for task_dir in _task_dirs():
        meta = json.loads((task_dir / "task.json").read_text(encoding="utf-8"))
        instructions = ""
        instr_file = task_dir / meta.get("instructions_file", "instructions.md")
        if instr_file.is_file():
            instructions = instr_file.read_text(encoding="utf-8")
        infos = test_infos(meta["slug"])
        task = db.get(Task, meta["id"])
        if task is None:
            task = Task(id=meta["id"])
            db.add(task)
        task.slug = meta["slug"]
        task.title = meta["title"]
        task.difficulty = meta["difficulty"]
        task.language = meta["language"]
        task.description = meta.get("description", "")
        task.requirements_json = json.dumps(meta.get("requirements", []))
        task.acceptance_json = json.dumps(meta.get("acceptance_criteria", []))
        task.instructions = instructions
        task.entrypoint = meta.get("entrypoint", "main.py")
        task.test_count = len(infos)
        db.flush()
    db.commit()


def task_summary(db: Session, task: Task, workspace=None) -> dict:
    return {
        "id": task.id, "slug": task.slug, "title": task.title,
        "difficulty": task.difficulty, "language": task.language,
        "description": task.description,
        "requirements": json.loads(task.requirements_json or "[]"),
        "acceptance_criteria": json.loads(task.acceptance_json or "[]"),
        "test_count": task.test_count,
        "workspace_id": workspace.id if workspace else 0,
        "completion_status": workspace.completion_status if workspace else "not_started",
    }
