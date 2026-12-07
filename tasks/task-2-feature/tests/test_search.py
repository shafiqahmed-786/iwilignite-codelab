"""Trusted tests. `svc` is an RPC proxy (see conftest.py): candidate
code runs in a separate process and is never imported here."""
import pytest


def ids(result):
    return [t.id for t in result["items"]]


def test_search_title_case_insensitive(svc):
    assert ids(svc.search_tasks(query="LOGIN")) == [1, 2, 4]


def test_search_description(svc):
    assert ids(svc.search_tasks(query="auth token")) == [1]


def test_search_blank_query_matches_all(svc):
    assert svc.search_tasks(query="  ")["total"] == 5
    assert svc.search_tasks()["total"] == 5


def test_search_no_matches(svc):
    r = svc.search_tasks(query="nonexistent")
    assert r["items"] == [] and r["total"] == 0 and r["total_pages"] == 0


def test_filter_status(svc):
    assert ids(svc.search_tasks(status="pending")) == [1, 4, 5]


def test_filter_priority(svc):
    assert ids(svc.search_tasks(priority="high")) == [1, 4]


def test_combined_search_and_filters(svc):
    assert ids(svc.search_tasks(query="login", status="pending")) == [1, 4]
    assert ids(svc.search_tasks(query="login", status="pending", priority="high")) == [1, 4]
    assert ids(svc.search_tasks(query="login", priority="low")) == [2]


def test_sort_created_at_descending(svc):
    assert ids(svc.search_tasks(sort_by="created_at", descending=True)) == [5, 4, 3, 2, 1]


def test_sort_title_case_insensitive(svc):
    assert ids(svc.search_tasks(sort_by="title")) == [3, 1, 4, 5, 2]


def test_sort_priority_stable(svc):
    # low(2,5) < medium(3) < high(1,4); equal keys keep creation order
    assert ids(svc.search_tasks(sort_by="priority")) == [2, 5, 3, 1, 4]


def test_sort_priority_descending_stable(svc):
    assert ids(svc.search_tasks(sort_by="priority", descending=True)) == [1, 4, 3, 2, 5]


def test_pagination_pages(svc):
    r1 = svc.search_tasks(page=1, page_size=2)
    assert ids(r1) == [1, 2] and r1["total"] == 5 and r1["total_pages"] == 3
    assert r1["page"] == 1 and r1["page_size"] == 2
    assert ids(svc.search_tasks(page=2, page_size=2)) == [3, 4]
    assert ids(svc.search_tasks(page=3, page_size=2)) == [5]


def test_pagination_beyond_range(svc):
    r = svc.search_tasks(page=99, page_size=2)
    assert r["items"] == [] and r["total"] == 5 and r["total_pages"] == 3


def test_pagination_with_filter(svc):
    r = svc.search_tasks(status="pending", page=2, page_size=2)
    assert ids(r) == [5] and r["total"] == 3 and r["total_pages"] == 2


def test_validation_errors(svc):
    for kwargs in ({"status": "done"}, {"priority": "urgent"},
                   {"sort_by": "id"}, {"page": 0}, {"page": -1},
                   {"page_size": 0}, {"page_size": 101}):
        with pytest.raises(ValueError):
            svc.search_tasks(**kwargs)


def test_empty_service(svc):
    svc.reset()
    r = svc.search_tasks(query="x")
    assert r == {"items": [], "total": 0, "page": 1, "page_size": 10, "total_pages": 0}
