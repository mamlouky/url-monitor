import sqlite3

import pytest

from monitor.models import CheckResult
from monitor.storage import SQLiteStorage


def result(url, code):
    return CheckResult(url, code, 12.5, "2026-12-02T12:00:00.000Z")


def test_persistent_history_limit_order_and_empty_target(tmp_path):
    path = tmp_path / "checks.db"
    storage = SQLiteStorage(path)
    storage.initialize()
    storage.save_batch([result("a", 200), result("b", 503)])
    storage.save_batch([result("a", 404)])
    reopened = SQLiteStorage(path)
    reopened.initialize()
    targets = reopened.recent(["a", "b", "c"], 1)
    assert [[r.status_code for r in t.checks] for t in targets] == [[404], [503], []]
    assert [r.status_code for r in reopened.recent(["a"], 2)[0].checks] == [404, 200]


def test_batch_is_atomic(tmp_path):
    storage = SQLiteStorage(tmp_path / "checks.db")
    storage.initialize()
    invalid = CheckResult("b", None, 1, "2026-12-02T12:00:00.000Z")
    with pytest.raises(sqlite3.IntegrityError):
        storage.save_batch([result("a", 200), invalid])
    assert storage.recent(["a"], 5)[0].checks == []
