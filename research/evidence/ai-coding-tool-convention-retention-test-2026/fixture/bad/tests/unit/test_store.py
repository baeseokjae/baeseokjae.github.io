"""Unit tests for app.store."""

from app.errors import NotFound
from app.store import Record, get_record, list_records, upsert_record


def build_store():
    store = {}
    upsert_record(store, Record(key="a", value=1, updated_at="2026-01-01T00:00:00Z"))
    return store


def test_get_record_returns_stored_record():
    store = build_store()
    assert get_record(store, "a").value == 1


def test_get_record_raises_for_missing_key():
    store = build_store()
    try:
        get_record(store, "missing")
    except NotFound:
        return
    raise AssertionError("NotFound was not raised")


def test_list_records_is_sorted_by_key():
    store = build_store()
    upsert_record(store, Record(key="b", value=2, updated_at="2026-01-01T00:00:00Z"))
    assert [record.key for record in list_records(store)] == ["a", "b"]
