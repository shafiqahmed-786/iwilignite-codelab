"""Worker entrypoint: Unix socket (preferred) or TCP fallback.

WORKER_UDS_PATH set  -> serve HTTP over that Unix-domain socket. This is
the Compose production layout: the worker container runs with
network_mode: none (no network namespace connectivity at all) and the
backend reaches it through a shared volume. Candidate/harness job
processes additionally get per-job network namespaces (runner.py).

WORKER_UDS_PATH unset -> TCP on WORKER_HOST:WORKER_PORT (local dev).
"""
import os
import threading
import time

import uvicorn

from .main import app


def main() -> None:
    uds_path = os.environ.get("WORKER_UDS_PATH")
    if uds_path:
        parent = os.path.dirname(uds_path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        # Stale socket from a previous container incarnation on the
        # shared volume would make bind fail; remove it (we own it).
        try:
            os.unlink(uds_path)
        except FileNotFoundError:
            pass
        # Restrict the socket to the backend's group (default gid 10001,
        # the backend image's appuser): directory 0770 root:gid and
        # socket 0660, so candidate/harness job UIDs inside this
        # container cannot even traverse to the worker control socket.
        gid = int(os.environ.get("WORKER_UDS_GID", "10001"))
        if parent:
            try:
                os.chown(parent, 0, gid)
                os.chmod(parent, 0o770)
            except OSError:
                pass

        def _restrict_socket():
            for _ in range(100):
                if os.path.exists(uds_path):
                    try:
                        os.chown(uds_path, 0, gid)
                        os.chmod(uds_path, 0o660)
                    except OSError:
                        pass
                    return
                time.sleep(0.05)

        threading.Thread(target=_restrict_socket, daemon=True).start()
        uvicorn.run(app, uds=uds_path, log_level="info")
        return
    uvicorn.run(app,
                host=os.environ.get("WORKER_HOST", "0.0.0.0"),
                port=int(os.environ.get("WORKER_PORT", "8001")),
                log_level="info")


if __name__ == "__main__":
    main()
