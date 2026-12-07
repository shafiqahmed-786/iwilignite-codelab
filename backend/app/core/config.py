"""Environment-based configuration.

Values that tests need to monkeypatch (worker URL/token, timeout) are read
at call time via the helper functions, not cached at import.
"""
import os
from pathlib import Path

APP_NAME = "iWilignite CodeLab API"
APP_VERSION = "2.0.0"


def normalize_database_url(raw: str) -> str:
    """Normalize managed Postgres URLs (e.g. Render postgres://) to psycopg v3."""
    url = (raw or "").strip()
    if not url:
        return "sqlite:///./data/codelab.db"
    if url.startswith("postgres://"):
        return "postgresql+psycopg://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        return "postgresql+psycopg://" + url[len("postgresql://"):]
    return url


def database_url() -> str:
    return normalize_database_url(os.environ.get("DATABASE_URL", "sqlite:///./data/codelab.db"))


def cors_origins() -> list[str]:
    raw = os.environ.get("CORS_ORIGINS", "http://localhost:3000")
    return [o.strip().rstrip("/") for o in raw.split(",") if o.strip()]


def execution_enabled() -> bool:
    """True when an isolated execution worker is attached (local Compose)."""
    raw = os.environ.get("EXECUTION_ENABLED", "true").strip().lower()
    return raw not in ("0", "false", "no", "off")


def worker_url() -> str:
    return os.environ.get("EXECUTION_WORKER_URL", "http://localhost:8001").rstrip("/")


def worker_token() -> str:
    return os.environ.get("WORKER_TOKEN", "dev-worker-token-change-me")


def execution_timeout_seconds() -> int:
    try:
        return max(1, min(30, int(os.environ.get("EXECUTION_TIMEOUT_SECONDS", "10"))))
    except ValueError:
        return 10


def tasks_dir() -> Path:
    """Locate the tasks/ directory in local and Docker layouts.

    TASKS_DIR env wins. Otherwise search, relative to this file and the CWD:
    ./tasks, ../tasks, ../../tasks (backend/app/core -> project root).
    In Docker the image copies tasks to /app/tasks and sets TASKS_DIR=/app/tasks.
    """
    env = os.environ.get("TASKS_DIR")
    if env:
        return Path(env)
    here = Path(__file__).resolve()
    candidates = [
        Path.cwd() / "tasks",
        Path.cwd().parent / "tasks",
        here.parents[2] / "tasks",   # backend/tasks (unlikely)
        here.parents[3] / "tasks",   # project-root/tasks (local layout)
        Path("/app/tasks"),
    ]
    for c in candidates:
        if c.is_dir():
            return c
    return candidates[3]


# --- Authentication / tenancy (environment-based, read at call time) -------
def jwt_secret() -> str:
    secret = os.environ.get("JWT_SECRET", "")
    if secret:
        return secret
    if os.environ.get("APP_ENV", "development") == "production":
        raise RuntimeError("JWT_SECRET must be set in production")
    return "dev-only-jwt-secret-change-me"


def access_token_minutes() -> int:
    return int(os.environ.get("ACCESS_TOKEN_MINUTES", "15"))


def refresh_token_days() -> int:
    return int(os.environ.get("REFRESH_TOKEN_DAYS", "14"))


def cookie_secure() -> bool:
    return os.environ.get("COOKIE_SECURE", "false").lower() == "true"


def cookie_samesite() -> str:
    val = os.environ.get("COOKIE_SAMESITE", "lax").strip().lower()
    if val not in ("lax", "strict", "none"):
        raise RuntimeError(
            f"Unsupported COOKIE_SAMESITE={val!r}; expected 'lax', 'strict', or 'none'"
        )
    return val


def validate_cookie_config() -> None:
    if cookie_samesite() == "none" and not cookie_secure():
        raise RuntimeError("COOKIE_SAMESITE=none requires COOKIE_SECURE=true")


def expose_dev_tokens() -> bool:
    """Dev/test only: return verify/reset/invite tokens in API responses.

    Production must deliver tokens by email (SMTP_*) and leave this off.
    """
    return os.environ.get("EXPOSE_DEV_TOKENS", "false").lower() == "true"


def require_email_verification() -> bool:
    return os.environ.get("REQUIRE_EMAIL_VERIFICATION", "true").lower() == "true"


def max_login_failures() -> int:
    return int(os.environ.get("MAX_LOGIN_FAILURES", "5"))


def lockout_minutes() -> int:
    return int(os.environ.get("LOCKOUT_MINUTES", "15"))


def worker_uds_path() -> str:
    return os.environ.get("EXECUTION_WORKER_UDS", "")
