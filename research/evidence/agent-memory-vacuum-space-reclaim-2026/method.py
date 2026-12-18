#!/usr/bin/env python3
"""Reproducible fixture for agent-memory-vacuum-space-reclaim-2026.

Python stdlib only (sqlite3, os, time, hashlib, json, shutil, subprocess, threading).
No network. Run from the job tree:

    python3 research/evidence/agent-memory-vacuum-space-reclaim-2026/method.py

All database files are created under $TMPDIR; only raw.json is written back into
research/evidence/<slug>/. Payload is derived from sha256(row id) so the fixture is
byte-for-byte reproducible.

journal_mode is DELETE (the sqlite3 default) in every arm except where noted, so
'file bytes' means the main database file and no WAL sidecar is in play. Sidecar
sizes are still recorded on every measurement.
"""
import hashlib, json, os, shutil, sqlite3, subprocess, sys, tempfile, threading, time

SLUG = "agent-memory-vacuum-space-reclaim-2026"
HERE = os.path.dirname(os.path.abspath(__file__))
WORK = os.path.join(tempfile.gettempdir(), "vac-fixture-%d" % os.getpid())
N_FACTS = 40000
PAYLOAD = 2048
BATCH = 2000

rows = []
t0 = time.time()


def log(**kw):
    kw.setdefault("at", round(time.time() - t0, 3))
    rows.append(kw)
    print(json.dumps(kw), flush=True)


def payload(i):
    h = hashlib.sha256(("fact-%d" % i).encode()).hexdigest()
    return (h * 32)[:PAYLOAD]


def sidecars(path):
    d = os.path.dirname(path) or "."
    b = os.path.basename(path)
    out = {}
    for suf in ("-journal", "-wal", "-shm"):
        p = os.path.join(d, b + suf)
        if os.path.exists(p):
            out[suf] = os.path.getsize(p)
    return out


def stats(conn, path):
    ps = conn.execute("PRAGMA page_size").fetchone()[0]
    pc = conn.execute("PRAGMA page_count").fetchone()[0]
    fl = conn.execute("PRAGMA freelist_count").fetchone()[0]
    av = conn.execute("PRAGMA auto_vacuum").fetchone()[0]
    jm = conn.execute("PRAGMA journal_mode").fetchone()[0]
    return {
        "file_bytes": os.path.getsize(path),
        "page_size": ps,
        "page_count": pc,
        "page_count_x_page_size": ps * pc,
        "freelist_count": fl,
        "freelist_bytes": fl * ps,
        "auto_vacuum": av,
        "journal_mode": str(jm).lower(),
        "sidecars": sidecars(path),
    }


def live_bytes(conn):
    n, = conn.execute("SELECT count(*) FROM facts").fetchone()
    b, = conn.execute("SELECT coalesce(sum(length(payload)),0) FROM facts").fetchone()
    return {"live_rows": n, "live_payload_bytes": b}


def full_stats(conn, path):
    d = stats(conn, path)
    d.update(live_bytes(conn))
    return d


def connect(path):
    c = sqlite3.connect(path, timeout=30.0, isolation_level=None)
    return c


def free_bytes(path):
    st = os.statvfs(os.path.dirname(path) or ".")
    return st.f_bavail * st.f_frsize


class FreeSampler(threading.Thread):
    """Samples free bytes on the containing filesystem while a VACUUM runs."""

    def __init__(self, path, interval=0.01):
        super().__init__(daemon=True)
        self.path, self.interval = path, interval
        self.start_free = free_bytes(path)
        self.min_free = self.start_free
        self.samples = 0
        self._ev = threading.Event()

    def run(self):
        while not self._ev.is_set():
            f = free_bytes(self.path)
            if f < self.min_free:
                self.min_free = f
            self.samples += 1
            time.sleep(self.interval)

    def stop(self):
        self._ev.set()
        self.join()
        return {
            "free_bytes_before": self.start_free,
            "free_bytes_min": self.min_free,
            "peak_free_space_delta_bytes": self.start_free - self.min_free,
            "samples": self.samples,
        }


# ---------------------------------------------------------------- build
def build_base(path):
    if os.path.exists(path):
        os.remove(path)
    c = connect(path)
    c.execute("PRAGMA journal_mode=DELETE")
    c.execute("PRAGMA synchronous=FULL")
    c.execute("""CREATE TABLE facts(
        id INTEGER PRIMARY KEY,
        created_at INTEGER NOT NULL,
        namespace TEXT NOT NULL,
        payload TEXT NOT NULL)""")
    c.execute("BEGIN")
    batch = []
    for i in range(1, N_FACTS + 1):
        batch.append((i, 1700000000 + i, "ns-%d" % (i % 8), payload(i)))
        if len(batch) >= BATCH:
            c.executemany("INSERT INTO facts VALUES (?,?,?,?)", batch)
            batch = []
    if batch:
        c.executemany("INSERT INTO facts VALUES (?,?,?,?)", batch)
    c.execute("COMMIT")
    d = full_stats(c, path)
    c.close()
    return d


def arm_a(base, a):
    """The premise: delete 90% of rows, measure the file."""
    shutil.copyfile(base, a)
    c = connect(a)
    rec = {}
    rec["after_insert"] = full_stats(c, a)
    t = time.time()
    c.execute("BEGIN")
    c.execute("DELETE FROM facts WHERE id % 10 != 0")
    c.execute("COMMIT")
    rec["delete_90pct_ms"] = round((time.time() - t) * 1000, 1)
    rec["after_delete"] = full_stats(c, a)
    rec["integrity_check"] = c.execute("PRAGMA integrity_check").fetchone()[0]
    c.close()
    copy = a + ".postdelete-copy"
    shutil.copyfile(a, copy)
    rec["post_delete_copy_bytes"] = os.path.getsize(copy)
    rec["bytes_reclaimed_by_delete"] = (
        rec["after_insert"]["file_bytes"] - rec["after_delete"]["file_bytes"])
    rec["page_count_delta"] = (
        rec["after_delete"]["page_count"] - rec["after_insert"]["page_count"])
    return rec


def arm_b(a):
    """Reuse: insert 30k new facts into the freed space."""
    c = connect(a)
    rec = {"before": full_stats(c, a)}
    t = time.time()
    batch = []
    c.execute("BEGIN")
    for i in range(N_FACTS + 1, N_FACTS + 30001):
        batch.append((i, 1800000000 + i, "ns-%d" % (i % 8), payload(i)))
        if len(batch) >= BATCH:
            c.executemany("INSERT INTO facts VALUES (?,?,?,?)", batch)
            batch = []
    if batch:
        c.executemany("INSERT INTO facts VALUES (?,?,?,?)", batch)
    c.execute("COMMIT")
    rec["insert_30k_ms"] = round((time.time() - t) * 1000, 1)
    rec["after_reinsert"] = full_stats(c, a)
    rec["file_growth_bytes"] = (
        rec["after_reinsert"]["file_bytes"] - rec["before"]["file_bytes"])
    rec["freelist_consumed_pages"] = (
        rec["before"]["freelist_count"] - rec["after_reinsert"]["freelist_count"])
    rec["freelist_remaining_pages"] = rec["after_reinsert"]["freelist_count"]
    c.close()
    return rec


def arm_c(src, dst, run):
    """Full VACUUM, idle."""
    shutil.copyfile(src, dst)
    c = connect(dst)
    before = full_stats(c, dst)
    s = FreeSampler(dst)
    s.start()
    t = time.time()
    c.execute("VACUUM")
    ms = round((time.time() - t) * 1000, 1)
    samp = s.stop()
    after = full_stats(c, dst)
    c.close()
    return {
        "run": run,
        "wall_ms": ms,
        "bytes_before": before["file_bytes"],
        "bytes_after": after["file_bytes"],
        "bytes_reclaimed": before["file_bytes"] - after["file_bytes"],
        "page_count_before": before["page_count"],
        "page_count_after": after["page_count"],
        "freelist_after": after["freelist_count"],
        "journal_during_run": samp,
        "sidecars_after_run": after["sidecars"],
        "result_vs_live_bytes": after["file_bytes"] - after["live_payload_bytes"],
    }


WRITER = r'''
import json, os, sqlite3, sys, time, hashlib
path, out, busy_timeout, stopfile = sys.argv[1], sys.argv[2], float(sys.argv[3]), sys.argv[4]
def payload(i):
    h = hashlib.sha256(("w-%d" % i).encode()).hexdigest()
    return (h * 32)[:512]
c = sqlite3.connect(path, timeout=busy_timeout, isolation_level=None)
attempts = committed = 0
errors = {}
lat = []
i = 0
while not os.path.exists(stopfile):
    i += 1
    attempts += 1
    t = time.time()
    try:
        c.execute("INSERT INTO facts(id,created_at,namespace,payload) VALUES (?,?,?,?)",
                  (900000 + i, 1900000000 + i, "live", payload(i)))
        lat.append((time.time() - t) * 1000.0)
        committed += 1
    except Exception as e:
        k = type(e).__name__ + ":" + (getattr(e, "sqlite_errorname", "") or str(e)[:40])
        errors[k] = errors.get(k, 0) + 1
        lat.append((time.time() - t) * 1000.0)
    time.sleep(0.02)
json.dump({"attempts": attempts, "committed": committed, "errors": errors,
           "longest_write_stall_ms": round(max(lat), 1) if lat else None,
           "longest_successful_write_ms": None,
           "p95_write_ms": round(sorted(lat)[int(len(lat) * 0.95)], 1) if lat else None},
          open(out, "w"))
'''


def arm_d(src, dst, run, busy_timeout):
    """Full VACUUM with a live writer loop running."""
    shutil.copyfile(src, dst)
    wscript = os.path.join(WORK, "writer.py")
    with open(wscript, "w") as f:
        f.write(WRITER)
    stopfile = os.path.join(WORK, "stop-%d" % run)
    outjson = os.path.join(WORK, "writer-%d.json" % run)
    for p in (stopfile, outjson):
        if os.path.exists(p):
            os.remove(p)
    c = connect(dst)
    before = full_stats(c, dst)
    w = subprocess.Popen([sys.executable, wscript, dst, outjson, str(busy_timeout), stopfile])
    time.sleep(0.4)
    s = FreeSampler(dst)
    s.start()
    t = time.time()
    vac_err = None
    try:
        c.execute("VACUUM")
    except Exception as e:
        vac_err = type(e).__name__ + ":" + str(e)[:80]
    ms = round((time.time() - t) * 1000, 1)
    samp = s.stop()
    open(stopfile, "w").close()
    w.wait(timeout=30)
    after = full_stats(c, dst)
    c.close()
    try:
        wr = json.load(open(outjson))
    except Exception as e:
        wr = {"error": str(e)}
    return {
        "run": run,
        "busy_timeout_s": busy_timeout,
        "vacuum_wall_ms": ms,
        "vacuum_error": vac_err,
        "bytes_before": before["file_bytes"],
        "bytes_after": after["file_bytes"],
        "bytes_reclaimed": before["file_bytes"] - after["file_bytes"],
        "writer": wr,
        "journal_during_run": samp,
    }


def arm_e(src, dst):
    """auto_vacuum=INCREMENTAL conversion, then bounded incremental_vacuum calls."""
    shutil.copyfile(src, dst)
    c = connect(dst)
    rec = {"before": full_stats(c, dst)}
    # conversion: the pragma only takes effect on a fresh VACUUM
    t = time.time()
    c.execute("PRAGMA auto_vacuum=INCREMENTAL")
    c.execute("VACUUM")
    rec["conversion_vacuum_ms"] = round((time.time() - t) * 1000, 1)
    rec["after_conversion"] = full_stats(c, dst)
    rec["conversion_reclaimed_bytes"] = (
        rec["before"]["file_bytes"] - rec["after_conversion"]["file_bytes"])
    rec["auto_vacuum_after_conversion"] = rec["after_conversion"]["auto_vacuum"]
    # delete 10% of what is left
    rec["rows_before_delete"] = rec["after_conversion"]["live_rows"]
    t = time.time()
    c.execute("DELETE FROM facts WHERE id % 10 = 0 AND id <= 40000")
    rec["delete_10pct_ms"] = round((time.time() - t) * 1000, 1)
    rec["after_delete_10"] = full_stats(c, dst)
    rec["freelist_pages_after_delete"] = rec["after_delete_10"]["freelist_count"]
    steps = []
    total_ms = 0.0
    for k in range(1, 41):
        pc_before = c.execute("PRAGMA page_count").fetchone()[0]
        fl_before = c.execute("PRAGMA freelist_count").fetchone()[0]
        fb = os.path.getsize(dst)
        t = time.time()
        c.execute("PRAGMA incremental_vacuum(200)")
        ms = (time.time() - t) * 1000
        total_ms += ms
        pc_after = c.execute("PRAGMA page_count").fetchone()[0]
        fl_after = c.execute("PRAGMA freelist_count").fetchone()[0]
        fa = os.path.getsize(dst)
        steps.append({
            "call": k, "ms": round(ms, 2),
            "bytes_reclaimed": fb - fa,
            "page_count_before": pc_before, "page_count_after": pc_after,
            "freelist_before": fl_before, "freelist_after": fl_after,
        })
        if fl_after == 0:
            break
    rec["steps"] = steps
    rec["total_incremental_ms"] = round(total_ms, 2)
    rec["longest_single_call_ms"] = max((s["ms"] for s in steps), default=None)
    rec["pages_reclaimed_total"] = (
        rec["after_delete_10"]["page_count"] - steps[-1]["page_count_after"]) if steps else 0
    rec["monotonic_page_count"] = all(
        s["page_count_after"] <= s["page_count_before"] for s in steps)
    rec["total_bytes_reclaimed"] = (
        rec["after_delete_10"]["file_bytes"] - os.path.getsize(dst))
    rec["after_incremental"] = full_stats(c, dst)
    c.close()
    return rec


def arm_f(src, run):
    """VACUUM INTO: compact copy, size and time only."""
    dst = os.path.join(WORK, "f-%d.db" % run)
    if os.path.exists(dst):
        os.remove(dst)
    c = connect(src)
    s = FreeSampler(dst if os.path.exists(dst) else src)
    t = time.time()
    s.start()
    c.execute("VACUUM INTO ?", (dst,))
    ms = round((time.time() - t) * 1000, 1)
    samp = s.stop()
    c.close()
    return {
        "run": run,
        "wall_ms": ms,
        "source_bytes": os.path.getsize(src),
        "copy_bytes": os.path.getsize(dst),
        "shrink_bytes": os.path.getsize(src) - os.path.getsize(dst),
        "journal_during_run": samp,
    }


def main():
    os.makedirs(WORK, exist_ok=True)
    os.makedirs(HERE, exist_ok=True)
    base = os.path.join(WORK, "base.db")
    a = os.path.join(WORK, "a.db")
    env = {
        "python": sys.version.split()[0],
        "sqlite_version": sqlite3.sqlite_version,
        "host_uname": os.uname().sysname + " " + os.uname().release + " " + os.uname().machine,
        "cpu_count": os.cpu_count(),
        "work_dir": WORK,
        "filesystem": os.statvfs(WORK).f_bsize,
        "free_bytes_at_start": free_bytes(base),
        "n_facts_seeded": N_FACTS,
        "payload_bytes": PAYLOAD,
    }
    log(stage="env", **{k: v for k, v in env.items() if k != "work_dir"})
    t = time.time()
    ins = build_base(base)
    log(stage="seed", seed_ms=round((time.time() - t) * 1000, 1), **ins)

    A = arm_a(base, a)
    log(stage="arm_a", **{"after_insert": A["after_insert"], "after_delete": A["after_delete"],
                          "delete_90pct_ms": A["delete_90pct_ms"],
                          "integrity_check": A["integrity_check"],
                          "post_delete_copy_bytes": A["post_delete_copy_bytes"],
                          "bytes_reclaimed_by_delete": A["bytes_reclaimed_by_delete"],
                          "page_count_delta": A["page_count_delta"]})

    B = arm_b(a)
    log(stage="arm_b", **B)

    post = os.path.join(WORK, "post_delete.db")
    shutil.copyfile(a, post) if False else None
    # rebuild the post-delete state cleanly for arms C-F (arm B mutated a.db)
    post = os.path.join(WORK, "post.db")
    shutil.copyfile(base, post)
    c = connect(post)
    c.execute("DELETE FROM facts WHERE id % 10 != 0")
    c.close()
    log(stage="post_state", **full_stats(connect(post), post))

    C = []
    for r in (1, 2, 3):
        rec = arm_c(post, os.path.join(WORK, "c-%d.db" % r), r)
        C.append(rec)
        log(stage="arm_c", **rec)

    D = []
    for r, bt in ((1, 5.0), (2, 0.0), (3, 5.0)):
        rec = arm_d(post, os.path.join(WORK, "d-%d.db" % r), r, bt)
        D.append(rec)
        log(stage="arm_d", **rec)

    E = arm_e(post, os.path.join(WORK, "e.db"))
    log(stage="arm_e", **{k: v for k, v in E.items() if k != "steps"})
    for s in E["steps"]:
        log(stage="arm_e_step", **s)

    F = []
    for r in (1, 2, 3):
        rec = arm_f(post, r)
        F.append(rec)
        log(stage="arm_f", **rec)

    def med(xs):
        xs = sorted(xs)
        return xs[len(xs) // 2] if xs else None

    summary = {
        "env": env,
        "seed": ins,
        "arm_a": A,
        "arm_b": B,
        "arm_c": {"runs": C,
                  "median_wall_ms": med([r["wall_ms"] for r in C]),
                  "median_reclaimed_bytes": med([r["bytes_reclaimed"] for r in C]),
                  "peak_free_delta_range": [min(r["journal_during_run"]["peak_free_space_delta_bytes"] for r in C),
                                            max(r["journal_during_run"]["peak_free_space_delta_bytes"] for r in C)]},
        "arm_d": D,
        "arm_e": E,
        "arm_f": {"runs": F, "median_wall_ms": med([r["wall_ms"] for r in F]),
                  "median_copy_bytes": med([r["copy_bytes"] for r in F])},
        "total_wall_ms": round((time.time() - t0) * 1000, 1),
        "rows": rows,
    }
    with open(os.path.join(HERE, "raw.json"), "w") as f:
        json.dump(summary, f, indent=1, sort_keys=False)
    print("\nWROTE", os.path.join(HERE, "raw.json"))


if __name__ == "__main__":
    main()
