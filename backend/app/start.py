"""Container startup entrypoint for local Compose and Render Web Services."""
from __future__ import annotations

import logging
import os
import subprocess
import sys

logger = logging.getLogger("codelab.start")


def should_run_migrations() -> bool:
    raw = os.environ.get("RUN_MIGRATIONS", "false").strip().lower()
    return raw in ("1", "true", "yes", "on")


def resolve_port() -> int:
    raw = (os.environ.get("PORT") or "8000").strip()
    try:
        port = int(raw)
    except ValueError as exc:
        raise RuntimeError(f"Invalid PORT value: {raw!r}") from exc
    if not (1 <= port <= 65535):
        raise RuntimeError(f"PORT out of range: {port}")
    return port


def run_migrations() -> None:
    logger.info("Running Alembic migrations (RUN_MIGRATIONS=true)")
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        check=True,
    )


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    if should_run_migrations():
        run_migrations()
    port = resolve_port()
    logger.info("Starting uvicorn on 0.0.0.0:%d", port)
    os.execvp(
        sys.executable,
        [
            sys.executable,
            "-m",
            "uvicorn",
            "app.main:app",
            "--host",
            "0.0.0.0",
            "--port",
            str(port),
        ],
    )


if __name__ == "__main__":
    main()
