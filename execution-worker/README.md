# Execution Worker

Internal FastAPI service enforcing a genuine process boundary for tests:
a trusted harness process (dedicated harness UID, trusted pytest via
`app/trusted_runner.py` with `python -I`) and a candidate runtime
process (dedicated candidate UID, `app/candidate_agent_runner.py` +
task adapter, or the candidate API server over a Unix socket).
Candidate code is never imported into the harness; they meet only over
JSON-lines RPC / HTTP-UDS. Results are validated against the expected
trusted suite; output collection is bounded; detached processes of both
job UIDs are swept before results are read.

Only the backend calls it (`X-Worker-Token`); Compose keeps it internal
with no published ports. The supervisor must run as root for UID
separation; `GET /health` reports `uid_separation`/`process_boundary`.
The interpreter and site-packages must be readable/executable by job UIDs.

```bash
pip install -r requirements.txt
WORKER_TOKEN=dev-worker-token-change-me uvicorn app.main:app --port 8001
pytest tests/ -q   # includes tests/test_security_regression.py
```

See `../docs/security.md` for the isolation model and its limits.
