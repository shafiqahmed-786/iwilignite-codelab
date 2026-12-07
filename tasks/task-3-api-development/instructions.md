# Build a Notes REST API

**Difficulty:** Intermediate to Advanced · **Language:** Python / FastAPI

## Overview
A partially implemented FastAPI project. `app/database.py`, `app/models.py`
and `app/schemas.py` are complete. In `app/main.py`, `GET /` and
`POST /api/notes` work; the remaining endpoints return `501`. Implement them.

## API specification
Note object: `{"id", "title", "content", "tags", "created_at", "updated_at"}`
(`tags` is a string, default `""`).

- `POST /api/notes` — body `{"title", "content", "tags"?}`. Title 1–200 chars
  (non-blank), content required non-blank. → `201` with the note.
  Invalid payload → `422`.
- `GET /api/notes?page=1&page_size=10` → `200`
  `{"items": [...], "total": int, "page": int, "page_size": int}`,
  ordered by `id` ascending. `page >= 1`, `1 <= page_size <= 100`
  (invalid → `422`).
- `GET /api/notes/search?q=&page=1&page_size=10` → same list shape.
  Case-insensitive substring match on title **or** content. Empty `q`
  returns all notes. (Define this route before `/api/notes/{note_id}`.)
- `GET /api/notes/{note_id}` → `200` note, or `404` if missing.
- `PUT /api/notes/{note_id}` — full update with the create payload shape →
  `200` updated note; `404` if missing; `422` if invalid.
- `DELETE /api/notes/{note_id}` → `200 {"deleted": true, "id": note_id}`;
  `404` if missing.

Use the provided `get_db` dependency and SQLAlchemy session; data must
persist in the database (not in a Python list).

## How to run
- **Run Code** executes `main.py`, a TestClient smoke script.
- **Run Tests** runs the trusted API test suite against a fresh temp database.

## Acceptance criteria
All predefined API tests pass, including persistence and validation cases.
