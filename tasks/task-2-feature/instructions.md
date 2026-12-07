# Build a Smart Task Search and Filtering Feature

**Difficulty:** Intermediate · **Language:** Python

## Overview
`task_service.py` already provides working CRUD. Implement
`TaskService.search_tasks(...)` — currently a stub raising `NotImplementedError`.

## Specification
```python
search_tasks(query="", status=None, priority=None,
             sort_by="created_at", descending=False,
             page=1, page_size=10) -> dict
```
Returns `{"items": [Task, ...], "total": int, "page": int,
"page_size": int, "total_pages": int}` where `total` counts all matches
before pagination and `total_pages = ceil(total / page_size)` (0 when total is 0).

Behaviour:
- **Search:** `query` matches case-insensitively as a substring of the title
  **or** description. Empty/blank query matches everything. Surrounding
  whitespace in the query is ignored.
- **Filters:** `status` ∈ {pending, in_progress, completed} and
  `priority` ∈ {low, medium, high}; when given, only exact matches are kept.
  Search and both filters combine (AND).
- **Sorting:** `sort_by` ∈ {"created_at", "title", "priority"}.
  Priority order is low < medium < high. Title sort is case-insensitive.
  Sorting must be **stable**: equal keys keep creation order (also when
  `descending=True`, equal keys keep creation order).
- **Pagination:** 1-based `page`; `page_size` between 1 and 100 inclusive.
  A page beyond the results returns empty `items` with correct metadata.
- **Validation:** invalid `status`, `priority` or `sort_by`, `page < 1`, or
  `page_size` outside 1..100 must raise `ValueError`.

## How to run
- **Run Code** executes `main.py`. **Run Tests** runs the trusted suite.

## Acceptance criteria
All predefined tests pass, including combined search+filter+sort+pagination.
