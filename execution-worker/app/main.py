"""iWilignite CodeLab execution worker.

Internal service: only the backend should call it (Compose keeps it on an
internal network with no published ports). Authenticated with a shared
X-Worker-Token header. Candidate code is executed by app.runner in a
restricted child process under a dedicated unprivileged UID — never in
this process, never as this process's identity when UID separation is
available.
"""
import os
import secrets
import threading

from fastapi import FastAPI, Header, HTTPException, Response
from pydantic import BaseModel, Field

from .runner import netns_available, netns_mode, run_job, uid_separation_available

app = FastAPI(title="iWilignite CodeLab Execution Worker", version="2.1.0")

_semaphore = threading.BoundedSemaphore(2)


class FileIn(BaseModel):
    path: str
    content: str = ""


class CandidateAgent(BaseModel):
    kind: str = Field(pattern="^(rpc|http-uds)$")
    content: str


class ExecuteRequest(BaseModel):
    mode: str = Field(pattern="^(run|test)$")
    files: list[FileIn] = []
    test_files: list[FileIn] = []
    entrypoint: str | None = None
    timeout_seconds: int = Field(default=10, ge=1, le=30)
    # Independent result validation: the backend states exactly which
    # trusted tests must run; the worker rejects results that do not
    # match (fabricated/zero/mismatched JUnit can never succeed).
    expected_test_count: int | None = Field(default=None, ge=0)
    expected_test_names: list[str] | None = None
    # Process-separated harness: required for test mode. The agent runs
    # only in the candidate process; trusted pytest never imports
    # candidate code.
    candidate_agent: CandidateAgent | None = None


@app.get("/health")
def health(response: Response):
    netns_ok = netns_available()
    uid_ok = uid_separation_available()
    mode = netns_mode()
    ready = (mode == "off" or netns_ok) and uid_ok
    if not ready:
        response.status_code = 503
    return {"status": "ok" if ready else "degraded",
            "ready": ready,
            "service": "execution-worker",
            "uid_separation": uid_ok,
            "process_boundary": True,
            "netns_isolated": netns_ok,
            "netns_mode": mode,
            "detail": None if ready else (
                "mandatory isolation unavailable: "
                f"netns_mode={mode} netns_isolated={netns_ok} "
                f"uid_separation={uid_ok}; candidate execution refused")}


@app.post("/execute")
def execute(req: ExecuteRequest, x_worker_token: str | None = Header(default=None)):
    expected = os.environ.get("WORKER_TOKEN")
    if expected and not secrets.compare_digest(x_worker_token or "", expected):
        raise HTTPException(status_code=401, detail="Invalid worker token")
    if not _semaphore.acquire(blocking=False):
        raise HTTPException(status_code=429, detail="Execution worker busy, retry shortly")
    try:
        return run_job(
            mode=req.mode,
            files=[f.model_dump() for f in req.files],
            test_files=[f.model_dump() for f in req.test_files],
            entrypoint=req.entrypoint,
            timeout_seconds=req.timeout_seconds,
            expected_test_count=req.expected_test_count,
            expected_test_names=req.expected_test_names,
            candidate_agent=(req.candidate_agent.model_dump()
                             if req.candidate_agent else None),
        )
    finally:
        _semaphore.release()
