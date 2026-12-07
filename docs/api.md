# API Reference — iWilignite CodeLab Backend

Base URL: `http://localhost:8000`. Interactive OpenAPI docs: `/docs`.
Errors use FastAPI's shape: `{"detail": "..."}` with 400 (bad path),
404 (missing), 409 (conflict), 413 (file too large), 422 (validation),
429 (too many concurrent executions), 502 (worker unreachable; the job is
still recorded with status `error`).

## Health
`GET /api/health` → `{"status":"ok","service":"backend","version":"1.0.0","worker":"ok"|"unreachable"}`

## Tasks
- `GET /api/tasks` → `{"tasks":[TaskSummary]}` where TaskSummary =
  `{id, slug, title, difficulty, language, description, requirements[],
  acceptance_criteria[], test_count, workspace_id, completion_status}`.
- `GET /api/tasks/{task_id}` → TaskSummary + `{instructions, starter_files[]}`.
- `GET /api/tasks/{task_id}/files` → `{"task_id", "files":[FileObj]}` —
  current workspace files. FileObj = `{path, content, is_directory, updated_at}`.
- `GET /api/tasks/{task_id}/tests` → `{"task_id","test_count","tests":[{"name","description"}]}`.
  Names/descriptions only; trusted test source is never exposed.

## Workspaces
- `GET /api/workspaces/{id}` → `{id, task_id, completion_status, created_at, updated_at, last_submission_id}`.
- `GET /api/workspaces/{id}/files` → `{"workspace_id","files":[FileObj]}`.
- `GET /api/workspaces/{id}/files/content?path=main.py` → `{path, content, is_directory}`.
- `PUT /api/workspaces/{id}/files` body `{path, content}` → FileObj.
  Creates if missing (parent folders auto-created); 400 if path is a directory.
- `POST /api/workspaces/{id}/files` body `{path, content:"", is_directory:false}`
  → 201 FileObj; 409 if it exists.
- `PATCH /api/workspaces/{id}/files` body `{path, new_path}` →
  `{"renamed_from","renamed_to"}`; folder renames move children; 409 on clash.
- `DELETE /api/workspaces/{id}/files?path=...` → `{"deleted": path}`;
  folder deletes are recursive.
- `POST /api/workspaces/{id}/reset` → `{"workspace_id","files":[FileObj]}`;
  restores starter files, completion back to `in_progress`.

Path rules (400 on violation): relative paths only; no `..`, backslashes,
absolute paths, empty segments, control chars, or >300 chars. Reserved
filenames `conftest.py`, `sitecustomize.py`, `usercustomize.py` are rejected
anywhere to protect the trusted harness. Max file content 256KB (413).

## Execution
- `POST /api/execution/run` body `{workspace_id, entrypoint?}` → JobObj.
- `POST /api/execution/test` body `{workspace_id}` → JobObj with test_results.
- `GET /api/execution/{job_id}` → JobObj.

JobObj = `{id, workspace_id, task_id, mode:"run"|"test",
status:"completed"|"failed"|"timeout"|"error", stdout, stderr,
exit_code, duration_ms, created_at, test_results}` where test_results is
`null` for runs, else `{total, passed, failed, skipped, duration_ms,
tests:[{name, status:"passed"|"failed"|"skipped"|"error", message, duration_ms}]}`.
Status: `completed` if exit code 0, `failed` if non-zero, `timeout` if the
time limit was hit. If the worker is unreachable the API returns
`502 {"detail":"Execution worker unreachable"}` and still records the job.

## Submissions
- `POST /api/submissions` body `{workspace_id}` → 201 SubmissionObj.
  Runs the trusted suite, snapshots files; `status:"completed"` only if
  every test passes, else `"incomplete"`.
- `GET /api/submissions/{id}` → SubmissionObj
  `{id, workspace_id, task_id, status, passed, total, created_at, test_results}`.

## Execution worker (internal)
`GET /health`; `POST /execute` with header `X-Worker-Token` (401 on mismatch)
body `{mode, files:[{path,content}], test_files:[{path,content}],
entrypoint, timeout_seconds (1–30), expected_test_count,
expected_test_names, candidate_agent:{kind,content}}` (agent required
for test mode; runs only in the candidate process) →
`{status, stdout, stderr, exit_code, duration_ms, test_results}` where
`test_results` includes `valid`/`validation_error`; results that are
zero-test or count/name-mismatched against the expected trusted suite
return `status:"error"` and can never complete a submission.
`GET /health` also reports `uid_separation` and `process_boundary`.
Not exposed to browsers; in Docker it has no published port.
