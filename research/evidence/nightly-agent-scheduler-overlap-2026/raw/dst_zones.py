"""Enumerate the UTC instants at which a local wall-clock time occurs.

Used for the daylight-saving section of nightly-agent-scheduler-overlap-2026:
a local time that maps to two UTC instants is a cron entry that matches twice.

Run: python3 dst_zones.py > dst-zones-2026-12-07.json
Standard library only (zoneinfo). No network.
"""
from __future__ import annotations

import json
import platform
import sys
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

# local wall-clock cases, chosen to show that the repeated hour differs by zone
CASES = [
    ("America/New_York", datetime(2026, 11, 1, 1, 30)),
    ("America/New_York", datetime(2026, 11, 1, 2, 30)),
    ("America/New_York", datetime(2026, 11, 1, 3, 0)),
    ("Europe/Berlin", datetime(2026, 10, 25, 2, 30)),
    ("Europe/Berlin", datetime(2026, 10, 25, 3, 0)),
    ("Australia/Sydney", datetime(2026, 4, 5, 2, 30)),
    ("Australia/Sydney", datetime(2026, 4, 5, 3, 0)),
    ("Europe/Athens", datetime(2026, 10, 25, 3, 0)),
]


def instants(tz_name: str, local_naive: datetime, hours: int = 30, step_minutes: int = 15):
    """UTC instants whose local rendering equals local_naive (naive = wall clock)."""
    zone = ZoneInfo(tz_name)
    found = []
    steps = int(hours * 60 / step_minutes)
    for i in range(-steps, steps + 1):
        candidate = local_naive.replace(tzinfo=timezone.utc) + timedelta(minutes=i * step_minutes)
        if candidate.astimezone(zone).replace(tzinfo=None) == local_naive:
            found.append(candidate)
    return found


def main():
    rows = []
    for tz_name, local_naive in CASES:
        got = instants(tz_name, local_naive)
        rows.append(
            {
                "timezone": tz_name,
                "local": local_naive.strftime("%Y-%m-%dT%H:%M"),
                "utc_instants": [g.strftime("%Y-%m-%dT%H:%MZ") for g in got],
                "distinct_utc_instants": len(got),
                "duplicated_local_time": len(got) > 1,
            }
        )
    doc = {
        "kind": "dst-local-time-occurrences",
        "slug": "nightly-agent-scheduler-overlap-2026",
        "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "method": (
            "For each local wall-clock case, every UTC instant within +/-30 h of the naive date "
            "was converted with zoneinfo and compared to the naive local time; each match is "
            "reported. 15-minute scan step (whole-, half- and quarter-hour offsets), so an "
            "instant that exists is not missed. Local times are naive on purpose: that is what "
            "a cron expression matches."
        ),
        "python": platform.python_version(),
        "implementation": getattr(__import__("zoneinfo"), "TZPATH", None),
        "cases": rows,
        "note": (
            "Only the arithmetic is measured here. Whether cron fires twice is documented in "
            "crontab(5) and was not observed: no cron daemon was run."
        ),
    }
    json.dump(doc, sys.stdout, indent=2)
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()
