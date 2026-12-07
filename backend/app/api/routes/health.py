from fastapi import APIRouter, Response

from ...core.config import APP_VERSION
from ...services import execution_service

router = APIRouter(tags=["health"])


@router.get("/api/health")
def health(response: Response):
    worker = execution_service.worker_health()
    if worker != "ok":
        response.status_code = 503
    return {"status": "ok" if worker == "ok" else "degraded",
            "service": "backend", "version": APP_VERSION,
            "worker": worker}
