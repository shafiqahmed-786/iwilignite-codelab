from fastapi import APIRouter, Depends, Response
from sqlalchemy import text
from sqlalchemy.orm import Session

from ...core.config import APP_VERSION, execution_enabled
from ...database.connection import get_db
from ...services import execution_service

router = APIRouter(tags=["health"])


@router.get("/api/health")
def health(response: Response, db: Session = Depends(get_db)):
    db_status = "ok"
    try:
        db.execute(text("SELECT 1"))
    except Exception:
        db_status = "error"

    exec_enabled = execution_enabled()
    worker = execution_service.worker_health() if exec_enabled else "disabled"

    healthy = db_status == "ok" and (worker == "ok" if exec_enabled else True)
    if not healthy:
        response.status_code = 503

    return {
        "status": "ok" if healthy else "degraded",
        "service": "backend",
        "version": APP_VERSION,
        "database": db_status,
        "execution_enabled": exec_enabled,
        "worker": worker,
    }
