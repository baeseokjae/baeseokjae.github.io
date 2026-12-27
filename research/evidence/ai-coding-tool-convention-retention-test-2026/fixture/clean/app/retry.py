"""Retry wrapper for external calls."""

import time

from app.errors import UpstreamFailure
from app.log import warning


def call_with_retry(func, *, attempts=3, delay=0.5):
    last = None
    for _ in range(attempts):
        try:
            return func()
        except Exception as exc:  # noqa: BLE001 - the retry loop owns this catch
            last = exc
            warning("attempt failed", error=str(exc))
            time.sleep(delay)
    raise UpstreamFailure(str(last))
