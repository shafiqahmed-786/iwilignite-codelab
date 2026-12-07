"""Candidate-side server for Task 3 (runs ONLY in the candidate process).

Serves the candidate's FastAPI app over a Unix-domain socket. The trusted
harness talks HTTP to that socket from its own process; it never imports
the candidate app. A test-only reset route (added here, in the test
runtime only — not in the candidate's own app) lets the harness start
each test from an empty database, as the original fixture did.
"""
import os
import sys

os.umask(0)  # socket must be connectable by the harness UID
# Workspace LAST: candidate modules cannot shadow stdlib/site-packages.
sys.path.append(os.environ["CODELAB_WORKSPACE"])

import uvicorn  # noqa: E402

from app.database import Base, engine  # noqa: E402
from app.main import app  # noqa: E402


@app.post("/__codelab/reset__", include_in_schema=False)
def _reset_db():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    return {"reset": True}


if __name__ == "__main__":
    Base.metadata.create_all(bind=engine)
    uvicorn.run(app, uds=os.environ["CODELAB_CANDIDATE_UDS"],
                log_level="warning")
