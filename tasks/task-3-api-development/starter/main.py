"""Smoke script using FastAPI TestClient. Run Code executes this file."""
import os
import tempfile

os.environ.setdefault(
    "NOTES_DATABASE_URL",
    "sqlite:///" + os.path.join(tempfile.mkdtemp(), "notes.db"),
)

from fastapi.testclient import TestClient  # noqa: E402
from app.main import app  # noqa: E402


def main():
    client = TestClient(app)
    print("GET / ->", client.get("/").json())
    r = client.post("/api/notes", json={"title": "Hello", "content": "First note"})
    print("POST /api/notes ->", r.status_code, r.json())
    r = client.get("/api/notes")
    print("GET /api/notes ->", r.status_code, r.json())


if __name__ == "__main__":
    main()
