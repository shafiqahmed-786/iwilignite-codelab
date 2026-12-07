# Backend (FastAPI)

```bash
pip install -r requirements-dev.txt
uvicorn app.main:app --reload --port 8000   # from backend/
pytest tests/ -q
```

Env: `DATABASE_URL` (default `sqlite:///./data/codelab.db`; PostgreSQL via
`postgresql+psycopg://...`), `CORS_ORIGINS`, `EXECUTION_WORKER_URL`,
`WORKER_TOKEN`, `EXECUTION_TIMEOUT_SECONDS`, `TASKS_DIR`.
OpenAPI docs at http://localhost:8000/docs. See `docs/api.md`.
