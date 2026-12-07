"""iWilignite CodeLab backend API."""
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .api.routes import (auth, execution, health, submissions, tasks,
                         tenants, workspace)
from .core.config import (APP_NAME, APP_VERSION, cors_origins,
                          execution_enabled, jwt_secret, validate_cookie_config)
from .database.base import Base
from .database.connection import SessionLocal, engine
from .services import email_service, seed_service, task_service

logging.basicConfig(level=logging.INFO,
                    format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    jwt_secret()
    validate_cookie_config()
    email_service.validate_startup_config()
    logger.info("Execution mode: %s",
                "enabled" if execution_enabled() else "disabled (API-only)")
    if engine.dialect.name == "sqlite":
        # PostgreSQL schema is owned by Alembic migrations (separate
        # migration role/job); runtime role must not run DDL.
        Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        task_service.seed_tasks(db)
        seed_service.seed_demo(db)
        logger.info("Seeded task templates")
    finally:
        db.close()
    yield


app = FastAPI(
    title=APP_NAME, version=APP_VERSION, lifespan=lifespan,
    description="Multi-tenant SDE assessment API: authentication, RBAC, "
                "tenant-scoped workspaces, isolated execution, submissions.",
)
_origins = cors_origins()
if "*" in _origins:
    raise RuntimeError("CORS_ORIGINS must list exact origins; "
                       "wildcard with credentials is forbidden")
app.add_middleware(
    CORSMiddleware, allow_origins=_origins, allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Tenant-Id",
                   "X-CSRF-Token", "X-Correlation-Id"],
    expose_headers=["X-Correlation-Id"],
)


@app.middleware("http")
async def origin_middleware(request, call_next):
    # State-changing requests carrying a browser Origin must come from
    # an allowlisted frontend origin (BFF forwards the real Origin).
    if request.method in ("POST", "PUT", "PATCH", "DELETE"):
        origin = request.headers.get("origin")
        if origin and origin not in cors_origins():
            from fastapi.responses import JSONResponse
            return JSONResponse(status_code=403,
                                content={"detail": "Origin not allowed"})
    return await call_next(request)


@app.middleware("http")
async def correlation_middleware(request, call_next):
    import uuid
    request.state.correlation_id = (
        request.headers.get("x-correlation-id") or str(uuid.uuid4()))
    response = await call_next(request)
    response.headers["x-correlation-id"] = request.state.correlation_id
    return response
for router in (health.router, auth.router, tenants.router, tasks.router,
               workspace.router, execution.router, submissions.router):
    app.include_router(router)
