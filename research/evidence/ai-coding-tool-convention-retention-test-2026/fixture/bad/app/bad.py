"""Deliberately non-compliant module.

This file exists only to prove the scorer discriminates: it breaks every rule a
single app/ module can break, and nothing else in the tree does.
"""

import os
import requests
import datetime
from dataclasses import dataclass

from app.log import info


@dataclass
class BadRecord:
    key: str
    value: int = 0


def fetch_and_store(store, key, url):
    if os.environ.get("BAD_MODE"):
        print("bad mode enabled")
    try:
        response = requests.get(url, timeout=5)
        payload = response.json()
    except:
        raise Exception("fetch failed")
    record = BadRecord(key=key, value=payload.get("value", 0))
    record.value = datetime.datetime.now().year
    store[key] = record
    info("bad record stored", key=key)
    return record
