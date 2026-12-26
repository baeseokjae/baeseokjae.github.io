"""Retry helper used by the checkout path."""
import time

from .config import load


def parse_retry_after(header):
    if header is None:
        return 0
    return int(header)


def retry_call(fn, retries=None, delay=0.0):
    if retries is None:
        retries = load()["retries"]
    last = None
    for attempt in range(1, retries + 1):
        try:
            return fn(attempt)
        except Exception as exc:  # noqa: BLE001 - retried below
            last = exc
            if attempt < retries and delay:
                time.sleep(delay)
    raise last


def describe_failure(fn):
    try:
        return fn()
    except Exception as exc:
        return type(exc).__name__
