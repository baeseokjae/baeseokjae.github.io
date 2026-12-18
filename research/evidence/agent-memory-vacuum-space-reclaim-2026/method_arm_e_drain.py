#!/usr/bin/env python3
"""Arm E follow-up: does incremental_vacuum(N) release N pages, or does the
python cursor need its result set stepped to exhaustion?

Both prior runs issued `c.execute("PRAGMA incremental_vacuum(200)")` and never fetched
the pragma's result rows, and both observed exactly one page reclaimed per call. This
test issues the same pragma twice on two identical copies of the same file: once
without fetching (reproducing the earlier behaviour) and once draining the cursor with
fetchall(). Same host, same seed, same PRAGMAs.
"""
import hashlib, json, os, shutil, sqlite3, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
WORK = os.path.join(tempfile.gettempdir(), "vac-e3-%d" % os.getpid())
N, PAYLOAD, BATCH = 40000, 2048, 2000
out = {}
t0 = time.time()


def payload(i):
    return (hashlib.sha256(("fact-%d" % i).encode()).hexdigest() * 32)[:PAYLOAD]


def q(c, s):
    return c.execute(s).fetchone()[0]


def snap(c, p):
    return {"file_bytes": os.path.getsize(p), "page_count": q(c, "PRAGMA page_count"),
            "freelist_count": q(c, "PRAGMA freelist_count"),
            "auto_vacuum": q(c, "PRAGMA auto_vacuum")}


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

variants = {}
for name in ("no_fetch", "fetchall"):
    p = os.path.join(WORK, name + ".db")
    shutil.copyfile(base, p)
    c = sqlite3.connect(p, timeout=30.0, isolation_level=None)
    c.execute("PRAGMA auto_vacuum=INCREMENTAL")
    c.execute("VACUUM")
    before_conv = None
    c.execute("DELETE FROM facts WHERE id % 100 = 0")
    s0 = snap(c, p)
    steps = []
    for k in range(1, 41):
        pc0, fl0, fb = q(c, "PRAGMA page_count"), q(c, "PRAGMA freelist_count"), os.path.getsize(p)
        t = time.time()
        cur = c.execute("PRAGMA incremental_vacuum(200)")
        if name == "fetchall":
            nrows = len(cur.fetchall())
        else:
            nrows = None  # cursor never drained, as in the earlier runs
        ms = (time.time() - t) * 1000
        pc1, fl1, fa = q(c, "PRAGMA page_count"), q(c, "PRAGMA freelist_count"), os.path.getsize(p)
        steps.append({"call": k, "ms": round(ms, 2), "rows_returned": nrows,
                      "bytes_reclaimed": fb - fa, "page_count_before": pc0,
                      "page_count_after": pc1, "freelist_before": fl0, "freelist_after": fl1})
        if fl1 == 0:
            break
    s1 = snap(c, p)
    variants[name] = {
        "before_delete": s0, "after_calls": s1, "calls": len(steps),
        "pages_reclaimed": s0["page_count"] - s1["page_count"],
        "bytes_reclaimed": s0["file_bytes"] - s1["file_bytes"],
        "total_ms": round(sum(x["ms"] for x in steps), 2),
        "longest_call_ms": max(x["ms"] for x in steps),
        "first_steps": steps[:4], "steps": steps,
    }
    c.close()

out["variants"] = variants
out["total_wall_ms"] = round((time.time() - t0) * 1000, 1)
json.dump(out, open(os.path.join(HERE, "arm_e_drain_test.json"), "w"), indent=1)
for k, v in variants.items():
    print(k, "calls", v["calls"], "pages", v["pages_reclaimed"], "bytes", v["bytes_reclaimed"],
          "total_ms", v["total_ms"], "longest", v["longest_call_ms"])
print("wall", out["total_wall_ms"])
