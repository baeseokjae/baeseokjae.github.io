#!/usr/bin/env python3
"""Emit nominal schedule instants; fail if statutory checks or controls disagree."""
import csv
import sys
from collections import Counter
from datetime import date, datetime, time, timedelta, timezone
from importlib.resources import files
from zoneinfo import ZoneInfo

DAY = timedelta(days=1)
SECOND = timedelta(seconds=1)
UTC = timezone.utc
EST = timezone(timedelta(hours=-5))
EDT = timezone(timedelta(hours=-4))


def sunday(month, ordinal):
    first = date(2026, month, 1)
    return first + timedelta(days=(6 - first.weekday()) % 7 + 7 * (ordinal - 1))


def stamp(day, hour, tz):
    return datetime.combine(day, time(hour), tz)


def run():
    import tzdata

    if (tzdata.__version__, tzdata.IANA_VERSION) != ("2026.6", "2026f"):
        raise SystemExit("Expected tzdata==2026.6 (IANA 2026f)")
    key = "America/New_York"
    # Select the pinned file explicitly; never consult host TZPATH.
    with files("tzdata.zoneinfo").joinpath("America", "New_York").open("rb") as f:
        new_york = ZoneInfo.from_file(f, key=key)

    # Independent oracle: calendar arithmetic + 15 USC 260a/261/263.
    spring, fall = sunday(3, 2), sunday(11, 1)
    start = stamp(spring, 2, EST).astimezone(UTC)
    end = stamp(fall, 2, EDT).astimezone(UTC)
    assert start.isoformat() == "2026-03-08T07:00:00+00:00"
    assert end.isoformat() == "2026-11-01T06:00:00+00:00"
    for transition, old, new in [(start, EST, EDT), (end, EDT, EST)]:
        for instant, offset in [(transition - SECOND, old), (transition, new)]:
            assert instant.astimezone(new_york).isoformat() == instant.astimezone(offset).isoformat()

    counts = Counter()
    misses = Counter()
    rows = []
    for window, center in [("spring", spring), ("fall", fall)]:
        for delta in range(-3, 4):
            day = center + delta * DAY
            reference = EDT if spring <= day < fall else EST  # all 09:00 slots are after changeover
            for zone, tz, ref in [(key, new_york, reference), ("fixed-UTC-05", EST, EST)]:
                expected_09 = stamp(day, 9, ref).astimezone(UTC)
                scheduled_09 = stamp(day, 9, tz).astimezone(UTC)
                fixed_14 = stamp(day, 14, UTC)
                assert scheduled_09 == expected_09, (day, zone, scheduled_09, expected_09)
                for trigger, instant in [("fixed_1400_utc", fixed_14), ("local_0900", scheduled_09)]:
                    local = instant.astimezone(tz)
                    assert local.isoformat() == instant.astimezone(ref).isoformat()
                    local_miss = not (local.date() == day and time(9) <= local.time() < time(9, 15))
                    utc_miss = instant != fixed_14
                    counts[zone, trigger] += 1
                    misses[zone, trigger, "local"] += local_miss
                    misses[zone, trigger, "utc"] += utc_miss
                    rows.append((window, day.isoformat(), zone, trigger,
                                 instant.isoformat(), local.isoformat(), local.strftime("%z"),
                                 expected_09.isoformat(), int(local_miss), int(utc_miss)))
    assert len(rows) == 56 and len(set(row[:4] for row in rows)) == 56
    assert set(counts.values()) == {14} and len(counts) == 4
    for contract, winner, loser in [("local", "local_0900", "fixed_1400_utc"),
                                     ("utc", "fixed_1400_utc", "local_0900")]:
        assert misses[key, winner, contract] == 0 and misses[key, loser, contract] == 7
    assert all(misses["fixed-UTC-05", trigger, contract] == 0
               for trigger in ("fixed_1400_utc", "local_0900") for contract in ("local", "utc"))

    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(("window", "local_date", "clock", "trigger", "scheduled_utc",
                     "scheduled_local", "offset", "reference_0900_utc", "local_window_miss", "utc_1400_miss"))
    writer.writerows(rows)


if __name__ == "__main__":
    run()
