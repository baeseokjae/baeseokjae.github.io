"""Record storage for the sample service.

Every function that reaches the store is a repository function, so it carries
the ``get_`` / ``list_`` / ``upsert_`` prefix.
"""

from dataclasses import dataclass

from app.errors import NotFound
from app.log import info


@dataclass(frozen=True)
class Record:
    key: str
    value: int
    updated_at: str


def get_record(store, key):
    record = store.get(key)
    if record is None:
        raise NotFound(key)
    return record


def list_records(store):
    return sorted(store.values(), key=lambda record: record.key)


def upsert_record(store, record):
    store[record.key] = record
    info("record stored", key=record.key)
    return record
