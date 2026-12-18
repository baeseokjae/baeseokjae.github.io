#!/usr/bin/env python3
"""Corrected Arm E only (incremental auto-vacuum).

The first full run deleted 100% of the rows instead of 10%, because the surviving
ids after `DELETE WHERE id % 10 != 0` are exactly the multiples of ten, so
`DELETE WHERE id % 10 = 0` removed the whole remainder. This re-runs the arm with
`id % 100 = 0` as the 10% predicate. Same host, same seed, same PRAGMAs.
"""
import hashlib, json, os, shutil, sqlite3, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
WORK = os.path.join(tempfile.gettempdir(), "vac-e2-%d" % os.getpid())
N, PAYLOAD, BATCH = 40000, 2048, 2000
rows = []
t0 = time.time()


def log(**kw):
    kw["at"] = round(time.time() - t0, 3)
    rows.append(kw)
    print(json.dumps(kw), flush=True)


def payload(i):
    return (hashlib.sha256(("fact-%d" % i).encode()).hexdigest() * 32)[:PAYLOAD]


def full(c, p):
    ps = c.execute("PRAGMA page_size").fetchone()[0]
    pc = c.execute("PRAGMA page_count").fetchone()[0]
    fl = c.execute("PRAGMA freelist_count").fetchone()[0]
    n, = c.execute("SELECT count(*) FROM facts").fetchone()
    b, = c.execute("SELECT coalesce(sum(length(payload)),0) FROM facts").fetchone()
    return {"file_bytes": os.path.getsize(p), "page_size": ps, "page_count": pc,
            "freelist_count": fl, "freelist_bytes": fl * ps,
            "auto_vacuum": c.execute("PRAGMA auto_vacuum").fetchone()[0],
            "journal_mode": str(c.execute("PRAGMA journal_mode").fetchone()[0]).lower(),
            "live_rows": n, "live_payload_bytes": b}


os.makedirs(WORK, exist_ok=True)
base = os.path.join(WORK, "base.db")
c = sqlite3.connect(base, isolation_level=None)
c.execute("PRAGMA journal_mode=DELETE")
c.execute("CREATE TABLE facts(id INTEGER PRIMARY KEY, created_at INTEGER NOT NULL,"
          " namespace TEXT NOT NULL, payload TEXT NOT NULL)")
c.execute("BEGIN")
b = []
for i in range(1, N + 1):
    b.append((i, 1700000000 + i, "ns-%d" % (i % 8), payload(i)))
    if len(b) >= BATCH:
        c.executemany("INSERT INTO facts VALUES (?,?,?,?)", b); b = []
c.execute("COMMIT")
c.execute("DELETE FROM facts WHERE id % 10 != 0")
c.close()
log(stage="post_state", **full(sqlite3.connect(base), base))

e = os.path.join(WORK, "e.db")
shutil.copyfile(base, e)
c = sqlite3.connect(e, timeout=30.0, isolation_level=None)
rec = {"before": full(c, e)}
t = time.time()
c.execute("PRAGMA auto_vacuum=INCREMENTAL")
c.execute("VACUUM")
rec["conversion_vacuum_ms"] = round((time.time() - t) * 1000, 1)
rec["after_conversion"] = full(c, e)
rec["conversion_reclaimed_bytes"] = rec["before"]["file_bytes"] - rec["after_conversion"]["file_bytes"]
log(stage="arm_e_conversion", conversion_ms=rec["conversion_vacuum_ms"],
    reclaimed=rec["conversion_reclaimed_bytes"], after=rec["after_conversion"])

t = time.time()
c.execute("DELETE FROM facts WHERE id % 100 = 0")
rec["delete_10pct_ms"] = round((time.time() - t) * 1000, 1)
rec["after_delete_10"] = full(c, e)
log(stage="arm_e_delete10", ms=rec["delete_10pct_ms"], **rec["after_delete_10"])

steps, total = [], 0.0
for k in range(1, 41):
    pcb, flb, fb = (c.execute("PRAGMA page_count").fetchone()[0],
                    c.execute("PRAGMA freelist_count").fetchone()[0],
                    os.path.getsize(e))
    t = time.time()
    c.execute("PRAGMA incremental_vacuum(200)")
    ms = (time.time() - t) * 1000
    total += ms
    pca, fla, fa = (c.execute("PRAGMA page_count").fetchone()[0],
                    c.execute("PRAGMA freelist_count").fetchone()[0],
                    os.path.getsize(e))
    s = {"call": k, "ms": round(ms, 2), "bytes_reclaimed": fb - fa,
         "page_count_before": pcb, "page_count_after": pca,
         "freelist_before": flb, "freelist_after": fla}
    steps.append(s); log(stage="arm_e_step", **s)
    if fla == 0:
        break

rec["steps"] = steps
rec["total_incremental_ms"] = round(total, 2)
rec["longest_single_call_ms"] = max((s["ms"] for s in steps), default=None)
rec["monotonic_page_count"] = all(s["page_count_after"] <= s["page_count_before"] for s in steps)
rec["pages_reclaimed_total"] = rec["after_delete_10"]["page_count"] - steps[-1]["page_count_after"]
rec["total_bytes_reclaimed"] = rec["after_delete_10"]["file_bytes"] - os.path.getsize(e)
rec["after_incremental"] = full(c, e)
c.close()
log(stage="arm_e_summary", steps=len(steps), total_ms=rec["total_incremental_ms"],
    longest=rec["longest_single_call_ms"], monotonic=rec["monotonic_page_count"],
    pages=rec["pages_reclaimed_total"], bytes=rec["total_bytes_reclaimed"],
    after=rec["after_incremental"])
json.dump({"corrected_arm_e": rec, "rows": rows}, open(os.path.join(HERE, "arm_e_corrected.json"), "w"), indent=1)
print("WROTE arm_e_corrected.json")
