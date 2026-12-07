"""Orchestrates execution via the isolated worker over HTTP.

Candidate code is NEVER executed in this process.
"""
import json
import logging
import threading

import httpx
from fastapi import HTTPException
from sqlalchemy.orm import Session

from ..core.config import (execution_enabled, execution_timeout_seconds,
                           worker_token, worker_uds_path, worker_url)
from ..models import ExecutionJob, Task
from ..repositories import WorkspaceRepository
from . import assessment_service, audit_service, task_service
from .workspace_service import get_authorized_workspace

logger = logging.getLogger(__name__)
_semaphore = threading.BoundedSemaphore(4)
_lock = threading.Lock()
_running_by_candidate: dict[str, int] = {}
_running_by_tenant: dict[str, int] = {}
_recent_by_candidate: dict[str, list[float]] = {}
MAX_PER_CANDIDATE = 1
MAX_PER_TENANT = 4
RATE_LIMIT_PER_MINUTE = 30


def _acquire_slot(ctx) -> None:
    import time as _time
    now = _time.monotonic()
    with _lock:
        recent = [t for t in _recent_by_candidate.get(ctx.user.id, [])
                  if now - t < 60]
        if len(recent) >= RATE_LIMIT_PER_MINUTE:
            raise HTTPException(status_code=429,
                                detail="Execution rate limit exceeded")
        if _running_by_candidate.get(ctx.user.id, 0) >= MAX_PER_CANDIDATE:
            raise HTTPException(
                status_code=429,
                detail="Candidate already has an execution running")
        if _running_by_tenant.get(ctx.tenant.id, 0) >= MAX_PER_TENANT:
            raise HTTPException(
                status_code=429,
                detail="Tenant execution concurrency limit reached")
        recent.append(now)
        _recent_by_candidate[ctx.user.id] = recent
        _running_by_candidate[ctx.user.id] = \
            _running_by_candidate.get(ctx.user.id, 0) + 1
        _running_by_tenant[ctx.tenant.id] = \
            _running_by_tenant.get(ctx.tenant.id, 0) + 1


def _release_slot(ctx) -> None:
    with _lock:
        _running_by_candidate[ctx.user.id] = max(
            0, _running_by_candidate.get(ctx.user.id, 1) - 1)
        _running_by_tenant[ctx.tenant.id] = max(
            0, _running_by_tenant.get(ctx.tenant.id, 1) - 1)


class WorkerUnreachable(Exception):
    pass


def _require_execution_enabled() -> None:
    if not execution_enabled():
        raise HTTPException(
            status_code=503,
            detail="Code execution is disabled in this API-only deployment "
                   "(EXECUTION_ENABLED=false).",
        )


def call_worker(payload: dict) -> dict:
    """POST to the worker. Reads env at call time (monkeypatch-friendly)."""
    _require_execution_enabled()
    timeout = execution_timeout_seconds()
    uds = worker_uds_path()
    try:
        transport = httpx.HTTPTransport(uds=uds) if uds else None
        base = "http://worker" if uds else worker_url()
        with httpx.Client(trust_env=False, timeout=timeout + 5,
                          transport=transport) as client:
            resp = client.post(f"{base}/execute", json=payload,
                               headers={"X-Worker-Token": worker_token()})
    except Exception as exc:  # connection errors, invalid URL, timeouts
        raise WorkerUnreachable(str(exc)) from exc
    if resp.status_code == 429:
        raise HTTPException(status_code=429, detail="Execution worker busy, retry shortly")
    if resp.status_code != 200:
        raise WorkerUnreachable(f"Worker returned HTTP {resp.status_code}")
    return resp.json()


def worker_health() -> str:
    if not execution_enabled():
        return "disabled"
    try:
        uds = worker_uds_path()
        transport = httpx.HTTPTransport(uds=uds) if uds else None
        base = "http://worker" if uds else worker_url()
        with httpx.Client(trust_env=False, timeout=2,
                          transport=transport) as client:
            resp = client.get(f"{base}/health")
        if resp.status_code != 200:
            return "degraded"
        body = resp.json()
        if body.get("ready") is False or (
                body.get("netns_mode") == "required"
                and not body.get("netns_isolated")):
            return "degraded"
        return "ok"
    except Exception:
        return "unreachable"


def _bare_test_name(name: str) -> str:
    return name.rsplit("::", 1)[-1].split("[", 1)[0]


def validate_test_results(task: Task, results: dict | None) -> str | None:
    """Independent backend-side validation of worker test results.

    Fabricated, zero-test, or mismatched results can never complete a
    task, even if a compromised/buggy worker returned them.
    """
    if not results:
        return "no test results returned"
    if results.get("valid") is False:
        return results.get("validation_error") or "worker rejected results"
    total, passed, failed = (results.get("total", 0), results.get("passed", 0),
                             results.get("failed", 0))
    if total == 0:
        return "zero tests executed"
    expected_names = [i["name"] for i in task_service.test_infos(task.slug)]
    if total != len(expected_names) or total != task.test_count:
        return (f"test count mismatch: expected {len(expected_names)}, "
                f"got {total}")
    got = {_bare_test_name(t.get("name", "")) for t in results.get("tests", [])}
    if got != set(expected_names):
        return "test names do not match the trusted suite"
    if passed + failed + results.get("skipped", 0) != total:
        return "inconsistent test counts"
    return None


def _candidate_files(db: Session, workspace_id: int) -> list[dict]:
    return [{"path": f.path, "content": f.content or ""}
            for f in WorkspaceRepository(db).files(workspace_id)
            if not f.is_directory]


def execute(db: Session, ctx, workspace_id: int, mode: str,
            entrypoint: str | None = None, correlation_id="") -> dict:
    ws = get_authorized_workspace(db, ctx, workspace_id, write=True)
    assessment_service.validate_assignment_active(db, ws)
    _require_execution_enabled()
    task = db.get(Task, ws.task_id)
    _acquire_slot(ctx)
    if not _semaphore.acquire(blocking=False):
        _release_slot(ctx)
        raise HTTPException(status_code=429,
                            detail="Too many concurrent executions, retry shortly")
    try:
        expected_names = ([i["name"] for i in task_service.test_infos(task.slug)]
                          if mode == "test" else None)
        payload = {
            "mode": mode,
            "files": _candidate_files(db, workspace_id),
            "test_files": task_service.trusted_test_files(task.slug) if mode == "test" else [],
            "entrypoint": entrypoint or task.entrypoint,
            "timeout_seconds": execution_timeout_seconds(),
            # The worker must prove exactly these trusted tests ran.
            "expected_test_count": len(expected_names) if expected_names else None,
            "expected_test_names": expected_names,
            # Process-separated harness: candidate runtime agent (RPC or
            # HTTP-UDS). Trusted pytest never imports candidate code.
            "candidate_agent": (task_service.harness_info(task.slug)
                                if mode == "test" else None),
        }
        try:
            result = call_worker(payload)
        except WorkerUnreachable as exc:
            job = ExecutionJob(tenant_id=ws.tenant_id,
                               candidate_user_id=ws.candidate_user_id,
                               assessment_id=ws.assessment_id,
                               workspace_id=workspace_id, task_id=task.id, mode=mode,
                               status="error", stdout="",
                               stderr=f"Execution worker unreachable: {exc}",
                               exit_code=None, duration_ms=0)
            db.add(job)
            db.commit()
            raise HTTPException(status_code=502,
                                detail="Execution worker unreachable") from exc
        if mode == "test" and result.get("status") != "timeout":
            error = validate_test_results(task, result.get("test_results"))
            if error:
                logger.warning("Rejecting invalid test results for %s: %s",
                               task.id, error)
                result = {**result, "status": "error",
                           "stderr": (result.get("stderr", "")
                                      + f"\n[result validation failed: {error}]")}
                if result.get("test_results"):
                    result["test_results"] = {
                        **result["test_results"], "valid": False,
                        "validation_error": error}
        job = ExecutionJob(
            tenant_id=ws.tenant_id, candidate_user_id=ws.candidate_user_id,
            assessment_id=ws.assessment_id,
            workspace_id=workspace_id, task_id=task.id, mode=mode,
            status=result["status"], stdout=result.get("stdout", ""),
            stderr=result.get("stderr", ""), exit_code=result.get("exit_code"),
            duration_ms=result.get("duration_ms", 0),
            test_results_json=json.dumps(result["test_results"])
            if result.get("test_results") else None,
        )
        db.add(job)
        if ws.completion_status == "not_started":
            ws.completion_status = "in_progress"
        audit_service.record(db, f"execution.{mode}", actor_user_id=ctx.user.id,
                             tenant_id=ctx.tenant.id,
                             resource_type="workspace", resource_id=workspace_id,
                             metadata={"status": result["status"]},
                             correlation_id=correlation_id)
        db.commit()
        db.refresh(job)
        return job_obj(job)
    finally:
        _semaphore.release()
        _release_slot(ctx)


def job_obj(job: ExecutionJob) -> dict:
    return {
        "id": job.id, "workspace_id": job.workspace_id, "task_id": job.task_id,
        "tenant_id": job.tenant_id, "candidate_user_id": job.candidate_user_id,
        "assessment_id": job.assessment_id,
        "mode": job.mode, "status": job.status, "stdout": job.stdout or "",
        "stderr": job.stderr or "", "exit_code": job.exit_code,
        "duration_ms": job.duration_ms,
        "created_at": job.created_at.isoformat() if job.created_at else "",
        "test_results": json.loads(job.test_results_json)
        if job.test_results_json else None,
    }
