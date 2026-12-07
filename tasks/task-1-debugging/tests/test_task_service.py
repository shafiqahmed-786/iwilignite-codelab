"""Trusted tests. `svc` is an RPC proxy (see conftest.py): candidate
code runs in a separate process and is never imported here."""
import pytest


def test_create_valid_task(svc):
    task = svc.create_task(4, "New task", priority="low", status="in_progress")
    assert task.id == 4 and task.title == "New task"
    assert task.priority == "low" and task.status == "in_progress"


def test_create_defaults(svc):
    task = svc.create_task(5, "Defaults")
    assert task.priority == "medium" and task.status == "pending" and task.description == ""


def test_create_empty_title_rejected(svc):
    with pytest.raises(ValueError):
        svc.create_task(6, "")
    with pytest.raises(ValueError):
        svc.create_task(6, "   ")


def test_create_invalid_status_rejected(svc):
    with pytest.raises(ValueError):
        svc.create_task(6, "X", status="done")


def test_create_invalid_priority_rejected(svc):
    with pytest.raises(ValueError):
        svc.create_task(6, "X", priority="urgent")


def test_create_nonpositive_id_rejected(svc):
    with pytest.raises(ValueError):
        svc.create_task(0, "X")
    with pytest.raises(ValueError):
        svc.create_task(-3, "X")


def test_duplicate_id_rejected_and_not_overwritten(svc):
    with pytest.raises(ValueError):
        svc.create_task(1, "Overwrite attempt")
    assert svc.get_task(1).title == "Write report"


def test_get_task(svc):
    assert svc.get_task(2).title == "Review PR"


def test_get_missing_raises_keyerror(svc):
    with pytest.raises(KeyError):
        svc.get_task(999)


def test_list_all(svc):
    assert [t.id for t in svc.list_tasks()] == [1, 2, 3]


def test_filter_by_status(svc):
    assert [t.id for t in svc.list_tasks(status="pending")] == [1, 2]
    assert [t.id for t in svc.list_tasks(status="completed")] == [3]
    assert svc.list_tasks(status="in_progress") == []


def test_filter_by_priority_and_combined(svc):
    assert [t.id for t in svc.list_tasks(priority="high")] == [1]
    assert [t.id for t in svc.list_tasks(status="pending", priority="medium")] == [2]
    assert svc.list_tasks(status="completed", priority="high") == []


def test_filter_invalid_value_rejected(svc):
    with pytest.raises(ValueError):
        svc.list_tasks(status="done")
    with pytest.raises(ValueError):
        svc.list_tasks(priority="urgent")


def test_update_status_persists(svc):
    updated = svc.update_status(1, "in_progress")
    assert updated.status == "in_progress"
    assert svc.get_task(1).status == "in_progress"


def test_update_status_invalid_rejected(svc):
    with pytest.raises(ValueError):
        svc.update_status(1, "done")
    assert svc.get_task(1).status == "pending"


def test_update_missing_raises_keyerror(svc):
    with pytest.raises(KeyError):
        svc.update_status(999, "completed")


def test_delete_task(svc):
    assert svc.delete_task(2) is True
    assert [t.id for t in svc.list_tasks()] == [1, 3]
    with pytest.raises(KeyError):
        svc.get_task(2)


def test_delete_missing_raises_keyerror(svc):
    with pytest.raises(KeyError):
        svc.delete_task(999)
