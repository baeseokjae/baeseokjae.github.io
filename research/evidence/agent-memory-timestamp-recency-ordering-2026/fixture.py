#!/usr/bin/env python3
"""Deterministic ordering fixture for agent memory timestamps.

Stdlib only. No network, no model. Writes:
  results.jsonl   one JSON object per (arm, reader)
  environment.json
and prints a compact table to stdout (captured as run.log).

Truth is an INTEGER epoch computed in Python from the fixed UTC instants.
"""
import json
import os
import platform
import sqlite3
import sys
import time
from datetime import datetime, timedelta, timezone

try:
    from zoneinfo import ZoneInfo
    LA = ZoneInfo("America/Los_Angeles")
    TZ_IMPL = "zoneinfo"
except Exception:  # pragma: no cover
    LA = None
    TZ_IMPL = "unavailable"

UTC = timezone.utc
HERE = os.path.dirname(os.path.abspath(__file__))
RESULTS = os.path.join(HERE, "results.jsonl")


def instants(start, step_minutes, count):
    return [start + timedelta(minutes=step_minutes * i) for i in range(count)]


# ---------------------------------------------------------------- encodings
def e_str_naive(ts):
    """str(datetime) -> 'YYYY-MM-DD HH:MM:SS.ffffff' (space, no offset)."""
    return str(ts.astimezone(UTC).replace(tzinfo=None))


def e_iso_aware(ts):
    """datetime.isoformat() -> 'YYYY-MM-DDTHH:MM:SS.ffffff+00:00'."""
    return ts.isoformat()


def e_zulu(ts):
    """Hand-formatted UTC with trailing Z, second precision."""
    return ts.strftime("%Y-%m-%dT%H:%M:%SZ")


def e_sql_strftime(ts):
    """A migration that used strftime('%Y-%m-%d %H:%M:%S')."""
    return ts.strftime("%Y-%m-%d %H:%M:%S")


ENCODINGS = [
    ("str_naive", e_str_naive),
    ("iso_aware", e_iso_aware),
    ("zulu", e_zulu),
    ("sql_strftime", e_sql_strftime),
]

SCHEMA = """
CREATE TABLE {t} (
  id INTEGER PRIMARY KEY,
  event_uid TEXT NOT NULL,
  encoding TEXT NOT NULL,
  created_at TEXT NOT NULL,
  epoch INTEGER NOT NULL,      -- the 'write an integer' repair column
  true_epoch INTEGER NOT NULL  -- measurement truth, same value, never read by a reader
);
"""

READERS = [
    ("raw_text_desc", "ORDER BY created_at DESC, id"),
    ("datetime_desc", "ORDER BY datetime(created_at) DESC, id"),
    ("julianday_desc", "ORDER BY julianday(created_at) DESC, id"),
    ("epoch_int_desc", "ORDER BY epoch DESC, id"),
]


def make_db(path):
    if os.path.exists(path):
        os.remove(path)
    con = sqlite3.connect(path)
    con.execute("PRAGMA journal_mode=DELETE")
    return con


def insert_rows(con, table, rows):
    con.executemany(
        "INSERT INTO %s (event_uid, encoding, created_at, epoch, true_epoch)"
        " VALUES (?,?,?,?,?)" % table,
        rows,
    )
    con.commit()


def run_reader(con, table, order_by):
    sql = "SELECT id, event_uid, encoding, created_at, epoch, true_epoch FROM %s %s" % (
        table,
        order_by,
    )
    return [dict(zip(["id", "event_uid", "encoding", "created_at", "epoch", "true_epoch"], r))
            for r in con.execute(sql)]


def score(rows, key_sql_probe):
    """rows already in returned order. Window metric is tie-tolerant: a returned
    row counts as 'outside' only if its true instant is strictly older than the
    10th largest true instant in the table (ties inside one event are not errors)."""
    if not rows:
        return {}
    true_max = max(r["true_epoch"] for r in rows)
    thr = sorted((r["true_epoch"] for r in rows), reverse=True)[9]
    returned10 = rows[:10]
    inversions = 0
    for i in range(len(rows)):
        for j in range(i + 1, len(rows)):
            if rows[i]["true_epoch"] < rows[j]["true_epoch"]:
                inversions += 1
    pairs = len(rows) * (len(rows) - 1) // 2
    return {
        "rows": len(rows),
        "top1_id": rows[0]["id"],
        "top1_event": rows[0]["event_uid"],
        "top1_encoding": rows[0]["encoding"],
        "top1_sqlite_key": key_sql_probe(rows[0]["created_at"]),
        "top1_is_true_newest_row": rows[0]["true_epoch"] == true_max,
        "rows_in_window_older_than_true_10th": sum(
            1 for r in returned10 if r["true_epoch"] < thr),
        "inverted_pairs": inversions,
        "total_pairs": pairs,
    }


def probes(con):
    def p(s):
        r = con.execute("SELECT datetime(?), julianday(?)", (s, s)).fetchone()
        return {"datetime": r[0], "julianday": None if r[1] is None else round(r[1], 9)}
    return p


def record(out, **kw):
    out.write(json.dumps(kw, sort_keys=True) + "\n")


def main():
    started = time.time()
    env = {
        "python": sys.version.split()[0],
        "sqlite_library": sqlite3.sqlite_version,
        "platform": platform.platform(),
        "tz_impl": TZ_IMPL,
        "TZ_env": os.environ.get("TZ"),
        "host_utc_offset_seconds": -time.timezone,
        "run_started_utc": datetime.now(UTC).isoformat(),
        "note": "one host, one sqlite build; timings are not a performance claim",
    }
    with open(os.path.join(HERE, "environment.json"), "w") as f:
        json.dump(env, f, indent=2, sort_keys=True)

    tmp = os.environ.get("TMPDIR", "/tmp")
    dbfile = os.path.join(tmp, "ordering_fixture.sqlite")
    con = make_db(dbfile)
    probe = probes(con)

    # ------------------------------------------------ arm A: mixed encodings
    events = instants(datetime(2026, 11, 1, 7, 40, tzinfo=UTC), 5, 40)
    con.execute(SCHEMA.format(t="mixed"))
    rows = []
    for i, ts in enumerate(events):
        uid = "e%02d" % i
        for name, fn in ENCODINGS:
            rows.append((uid, name, fn(ts), int(ts.timestamp()), int(ts.timestamp())))
    insert_rows(con, "mixed", rows)

    # homogeneous control arms, one table per encoding
    for name, fn in ENCODINGS:
        t = "h_" + name
        con.execute(SCHEMA.format(t=t))
        insert_rows(con, t, [("e%02d" % i, name, fn(ts), int(ts.timestamp()), int(ts.timestamp()))
                             for i, ts in enumerate(events)])

    # ------------------------------------------------ arm B: mixed offsets
    b_events = instants(datetime(2026, 10, 31, 18, 0, tzinfo=UTC), 120, 12)
    con.execute(SCHEMA.format(t="offsets"))
    rows = []
    for i, ts in enumerate(b_events):
        uid = "o%02d" % i
        rows.append((uid, "utc", ts.strftime("%Y-%m-%dT%H:%M:%S+00:00"),
                     int(ts.timestamp()), int(ts.timestamp())))
        jst = ts.astimezone(timezone(timedelta(hours=9)))
        rows.append((uid, "jst", jst.strftime("%Y-%m-%dT%H:%M:%S+09:00"),
                     int(ts.timestamp()), int(ts.timestamp())))
    insert_rows(con, "offsets", rows)

    # ------------------------------------------------ arm C: DST fold, local naive
    c_events = instants(datetime(2026, 11, 1, 8, 30, tzinfo=UTC), 10, 12)
    con.execute(SCHEMA.format(t="dst_fold"))
    rows = []
    for i, ts in enumerate(c_events):
        local = ts.astimezone(LA).replace(tzinfo=None)
        rows.append(("d%02d" % i, "local_naive", local.strftime("%Y-%m-%d %H:%M:%S"),
                     int(ts.timestamp()), int(ts.timestamp())))
    insert_rows(con, "dst_fold", rows)

    out = open(RESULTS, "w")
    record(out, arm="A_mixed_encodings", event_count=len(events),
           detail="40 events x 4 encodings in one TEXT created_at column; 160 rows")
    print("ARM A mixed encodings: sample stored strings for one event")
    for name, fn in ENCODINGS:
        print("  %-13s %r" % (name, fn(events[0])))

    for reader, order in READERS:
        rows_out = run_reader(con, "mixed", order)
        rec = {"arm": "A_mixed_encodings", "reader": reader, "order_by": order}
        rec.update(score(rows_out, probe))
        rec["top1_row"] = {k: rows_out[0][k] for k in ("id", "event_uid", "encoding", "created_at")}
        rec["true_newest_event"] = "e39"
        rec["window_sample"] = [{k: r[k] for k in ("id", "event_uid", "encoding", "created_at")}
                                for r in rows_out[:5]]
        record(out, **rec)
        print("  %-15s top1=%s/%s newest_row=%s outside_top10=%s inverted=%d/%d" % (
            reader, rows_out[0]["event_uid"], rows_out[0]["encoding"],
            rec["top1_is_true_newest_row"], rec["rows_in_window_older_than_true_10th"],
            rec["inverted_pairs"], rec["total_pairs"]))

    for name, _fn in ENCODINGS:
        for reader, order in READERS:
            if reader == "raw_text_desc" and name == "sql_strftime":
                pass
            rows_out = run_reader(con, "h_" + name, order)
            rec = {"arm": "A_control_homogeneous", "encoding": name, "reader": reader,
                   "order_by": order}
            rec.update(score(rows_out, probe))
            record(out, **rec)

    print("ARM A2 one writer per event (legacy str() for the newest 20 events):")
    con.execute(SCHEMA.format(t="two_writers"))
    rows = []
    for i, ts in enumerate(events):
        if i < 20:
            rows.append(("e%02d" % i, "iso_aware", e_iso_aware(ts), int(ts.timestamp()), int(ts.timestamp())))
        else:
            rows.append(("e%02d" % i, "str_naive", e_str_naive(ts), int(ts.timestamp()), int(ts.timestamp())))
    insert_rows(con, "two_writers", rows)
    record(out, arm="A2_two_writers", event_count=len(events),
           detail="40 events, one row each: e00-e19 written with isoformat() ('T'), e20-e39 written with str(datetime) (space)")
    for reader, order in READERS:
        rows_out = run_reader(con, "two_writers", order)
        rec = {"arm": "A2_two_writers", "reader": reader, "order_by": order}
        rec.update(score(rows_out, probe))
        rec["true_newest_event"] = "e39"
        rec["window_sample"] = [{k: r[k] for k in ("id", "event_uid", "encoding", "created_at")}
                                for r in rows_out[:4]]
        record(out, **rec)
        print("  %-15s top1=%s/%s newest_row=%s outside10=%s inverted=%d/%d" % (
            reader, rows_out[0]["event_uid"], rows_out[0]["encoding"],
            rec["top1_is_true_newest_row"], rec["rows_in_window_older_than_true_10th"],
            rec["inverted_pairs"], rec["total_pairs"]))

    print("ARM B mixed UTC offsets (+00:00 and +09:00 for the same instants)")
    for reader, order in READERS:
        rows_out = run_reader(con, "offsets", order)
        rec = {"arm": "B_mixed_offsets", "reader": reader, "order_by": order}
        rec.update(score(rows_out, probe))
        rec["window_sample"] = [{k: r[k] for k in ("id", "event_uid", "encoding", "created_at")}
                                for r in rows_out[:4]]
        record(out, **rec)
        print("  %-15s top1=%s/%s(%s) newest=%s outside_top10=%s inverted=%d/%d" % (
            reader, rows_out[0]["event_uid"], rows_out[0]["encoding"],
            rows_out[0]["created_at"], rec["top1_is_true_newest_row"],
            rec["rows_in_window_older_than_true_10th"], rec["inverted_pairs"], rec["total_pairs"]))

    print("ARM C DST fold (America/Los_Angeles 2026-11-01), local naive strings")
    dup = con.execute("SELECT created_at, COUNT(*) c FROM dst_fold GROUP BY created_at"
                      " HAVING c > 1 ORDER BY created_at").fetchall()
    record(out, arm="C_dst_fold", reader=None, duplicate_wallclock_strings=[list(d) for d in dup],
           detail="12 events 10 min apart across the 02:00 PDT -> 01:00 PST fold")
    for d in dup:
        print("  duplicate wall clock: %r x%d" % (d[0], d[1]))
    for reader, order in READERS:
        rows_out = run_reader(con, "dst_fold", order)
        rec = {"arm": "C_dst_fold", "reader": reader, "order_by": order}
        rec.update(score(rows_out, probe))
        record(out, **rec)
        print("  %-15s top1=%s newest=%s outside_top10=%s inverted=%d/%d" % (
            reader, rows_out[0]["event_uid"], rec["top1_is_true_newest_row"],
            rec["rows_in_window_older_than_true_10th"], rec["inverted_pairs"],
            rec["total_pairs"]))

    print("REPAIR CHECK: rows each repair still misorders")
    for arm in ("mixed", "dst_fold"):
        for reader, order in READERS:
            rows_out = run_reader(con, arm, order)
            rec = {"arm": "D_repair_" + arm, "reader": reader, "order_by": order}
            rec.update(score(rows_out, probe))
            record(out, **rec)
            print("  %-10s %-15s outside_top10=%s inverted=%d" % (
                arm, reader, rec["rows_in_window_older_than_true_10th"], rec["inverted_pairs"]))

    print("PARSE PROBES (datetime()/julianday() interpretation of each stored string)")
    seen = set()
    for row in con.execute("SELECT DISTINCT encoding, created_at FROM mixed ORDER BY encoding, created_at LIMIT 400"):
        pass
    for name, fn in ENCODINGS:
        s = fn(events[0])
        p = probe(s)
        record(out, arm="parse_probe", encoding=name, stored=s, **p)
        print("  %-13s %-32r -> datetime=%r julianday=%r" % (name, s, p["datetime"], p["julianday"]))
    for s in ("2026-11-01T07:40:00Z", "2026-11-01 07:40:00.123456", "2026-11-01T07:40:00.123456+00:00"):
        p = probe(s)
        record(out, arm="parse_probe_extra", stored=s, **p)
        print("  %-13s %-32r -> %r" % ("extra", s, p))
    out.close()

    with open(os.path.join(HERE, "run.log"), "w") as f:
        f.write("fixture.py completed in %.2fs\n" % (time.time() - started))
        f.write(json.dumps(env, indent=2, sort_keys=True) + "\n")
    print("elapsed %.2fs; db=%s" % (time.time() - started, dbfile))


if __name__ == "__main__":
    main()
