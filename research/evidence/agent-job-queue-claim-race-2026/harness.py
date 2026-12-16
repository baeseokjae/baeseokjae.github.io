#!/usr/bin/env python3
"""Claim-race matrix: five SQLite claim patterns, 2/4 worker processes,
rollback (DELETE) vs WAL journal, natural and forced arms.
Verdict computed from an append-only effects ledger, never jobs.status.
"""
import json, os, sqlite3, sys, time, tempfile, multiprocessing as mp

JOBS = 200
WORK_ITERS = 5000          # deterministic CPU loop, ~0.2 ms (measured below)
TRIALS = int(os.environ.get("TRIALS", "20"))
PATTERNS = os.environ.get("PATTERNS", "P1,P2,P3,P4,P5").split(",")
TIME_BUDGET = float(os.environ.get("TIME_BUDGET", "260"))
OUT = os.environ["OUT"]    # jsonl path
SCRATCH = os.environ["SCRATCH"]

def init_db(path, mode):
    if os.path.exists(path):
        os.remove(path)
    for suf in ("-wal", "-shm", "-journal"):
        p = path + suf
        if os.path.exists(p):
            os.remove(p)
    con = sqlite3.connect(path, isolation_level=None)
    con.execute(f"PRAGMA journal_mode={mode}")
    con.execute("PRAGMA synchronous=OFF")   # durability is not the variable under test
    con.executescript("""
    CREATE TABLE jobs(id INTEGER PRIMARY KEY, payload TEXT,
                      status TEXT NOT NULL DEFAULT 'queued',
                      owner TEXT, claimed_at TEXT);
    CREATE TABLE effects(id INTEGER PRIMARY KEY, job_id INTEGER,
                         worker TEXT, at TEXT);
    """)
    con.executemany("INSERT INTO jobs(id,payload) VALUES(?,?)",
                    [(i, "job-%d" % i) for i in range(1, JOBS + 1)])
    con.commit(); con.close()

def burn(n):
    s = 0
    for i in range(n):
        s += (i * 2654435761) & 0xFFFF
    return s

def claim(con, pattern, wid, barrier):
    """Return job id or None when the queue is empty."""
    if pattern == "P1":
        r = con.execute("SELECT id FROM jobs WHERE status='queued' ORDER BY id LIMIT 1").fetchone()
        if r is None:
            return None
        if barrier is not None:
            try:
                barrier.wait(timeout=5)
            except Exception:
                pass
        con.execute("UPDATE jobs SET status='running', owner=?, claimed_at=? WHERE id=?",
                    (wid, time.time(), r[0]))
        return r[0]
    if pattern == "P2":
        while True:
            r = con.execute("SELECT id FROM jobs WHERE status='queued' ORDER BY id LIMIT 1").fetchone()
            if r is None:
                return None
            cur = con.execute("UPDATE jobs SET status='running', owner=?, claimed_at=? "
                              "WHERE id=? AND status='queued'", (wid, time.time(), r[0]))
            if cur.rowcount == 1:
                return r[0]
    if pattern == "P3":
        con.execute("BEGIN IMMEDIATE")
        try:
            r = con.execute("SELECT id FROM jobs WHERE status='queued' ORDER BY id LIMIT 1").fetchone()
            if r is None:
                con.execute("COMMIT")
                return None
            con.execute("UPDATE jobs SET status='running', owner=?, claimed_at=? WHERE id=?",
                        (wid, time.time(), r[0]))
            con.execute("COMMIT")
            return r[0]
        except Exception:
            con.execute("ROLLBACK")
            raise
    if pattern == "P4":
        cur = con.execute("UPDATE jobs SET status='running', owner=?, claimed_at=? "
                          "WHERE id=(SELECT id FROM jobs WHERE status='queued' ORDER BY id LIMIT 1) "
                          "RETURNING id", (wid, time.time()))
        r = cur.fetchone()
        return r[0] if r else None
    if pattern == "P5":
        r = con.execute("SELECT id FROM jobs WHERE status='queued' ORDER BY id LIMIT 1").fetchone()
        if r is None:
            return None
        if barrier is not None:
            try:
                barrier.wait(timeout=5)
            except Exception:
                pass
        con.execute("UPDATE jobs SET status='running', owner=?, claimed_at=? WHERE id=?",
                    (wid, time.time(), r[0]))
        return r[0]
    raise ValueError(pattern)

def worker(pattern, dbpath, wid, barrier, q):
    st = {"attempts": 0, "executed": 0, "errors": {}, "claims": 0}
    con = sqlite3.connect(dbpath, timeout=3.0, isolation_level=None)
    con.execute("PRAGMA busy_timeout=3000")
    while True:
        try:
            jid = claim(con, pattern, wid, barrier)
        except Exception as e:
            st["attempts"] += 1
            key = type(e).__name__
            st["errors"][key] = st["errors"].get(key, 0) + 1
            if key == "IntegrityError":
                continue
            time.sleep(0.001)
            continue
        if jid is None:
            break
        st["attempts"] += 1
        st["claims"] += 1
        burn(WORK_ITERS)
        for attempt in range(50):
            try:
                con.execute("BEGIN IMMEDIATE")
                con.execute("INSERT INTO effects(job_id,worker,at) VALUES(?,?,?)",
                            (jid, str(wid), time.time()))
                con.execute("UPDATE jobs SET status='done' WHERE id=?", (jid,))
                con.execute("COMMIT")
                st["executed"] += 1
                break
            except Exception as e:
                try: con.execute("ROLLBACK")
                except Exception: pass
                key = "sideeffect:" + type(e).__name__
                st["errors"][key] = st["errors"].get(key, 0) + 1
                time.sleep(0.001)
    con.close()
    q.put(st)

def run_trial(pattern, workers, mode, forced, trial):
    dbp = os.path.join(SCRATCH, "db_%s_%d_%s_%s_%d.db" % (pattern, workers, mode, "F" if forced else "N", trial))
    init_db(dbp, mode)
    if pattern == "P5":
        con = sqlite3.connect(dbp, isolation_level=None)
        try:
            con.execute("CREATE UNIQUE INDEX uniq_running ON jobs(status) WHERE status='running'")
        except Exception as e:
            pass
        con.close()
    barrier = mp.Barrier(workers, timeout=5) if (forced and pattern in ("P1", "P5")) else None
    q = mp.Queue()
    t0 = time.time()
    ps = [mp.Process(target=worker, args=(pattern, dbp, i + 1, barrier, q)) for i in range(workers)]
    for p in ps:
        p.start()
    for p in ps:
        p.join(timeout=90)
    hung = sum(1 for p in ps if p.is_alive())
    for p in ps:
        if p.is_alive():
            p.terminate()
    wall = time.time() - t0
    sts = []
    while True:
        try:
            sts.append(q.get(timeout=1))
        except Exception:
            break
    con = sqlite3.connect(dbp, isolation_level=None)
    rows = con.execute("SELECT job_id, COUNT(*) FROM effects GROUP BY job_id").fetchall()
    done = con.execute("SELECT COUNT(*) FROM jobs WHERE status='done'").fetchone()[0]
    running = con.execute("SELECT COUNT(*) FROM jobs WHERE status='running'").fetchone()[0]
    con.close()
    once = sum(1 for _, c in rows if c == 1)
    dup = sum(c - 1 for _, c in rows if c > 1)
    dup_jobs = sum(1 for _, c in rows if c > 1)
    never = JOBS - len({j for j, _ in rows})
    errs = {}
    for s in sts:
        for k, v in s["errors"].items():
            errs[k] = errs.get(k, 0) + v
    rec = {"pattern": pattern, "workers": workers, "journal_mode": mode,
           "arm": "forced" if forced else "natural", "trial": trial,
           "jobs_total": JOBS, "jobs_executed_once": once, "jobs_executed_twice_plus": dup_jobs,
           "duplicate_executions": dup, "jobs_never_executed": never,
           "ledger_rows": sum(c for _, c in rows), "jobs_marked_done": done,
           "jobs_stuck_running": running,
           "claim_attempts": sum(s["attempts"] for s in sts),
           "claims_granted": sum(s["claims"] for s in sts),
           "per_worker_executed": [s["executed"] for s in sts],
           "exceptions": errs, "worker_processes_hung": hung,
           "wall_ms": round(wall * 1000), "python": sys.version.split()[0],
           "sqlite": sqlite3.sqlite_version}
    os.remove(dbp) if os.path.exists(dbp) else None
    for suf in ("-wal", "-shm", "-journal"):
        if os.path.exists(dbp + suf):
            os.remove(dbp + suf)
    return rec

def main():
    t_start = time.time()
    # measure the work unit once
    t = time.time()
    for _ in range(1000):
        burn(WORK_ITERS)
    work_ms = (time.time() - t) / 1000 * 1000
    meta = {"jobs": JOBS, "work_iters": WORK_ITERS, "work_unit_ms": round(work_ms, 4),
            "trials_requested": TRIALS, "synchronous": "OFF", "host_cpu_count": os.cpu_count(),
            "started_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    with open(OUT + ".meta.json", "w") as f:
        json.dump(meta, f, indent=1)
    plan = []
    if "P1" in PATTERNS:
        for mode in ("DELETE", "WAL"):                 # critical evidence first
            for t in range(TRIALS):
                plan.append(("P1", 2, mode, True, t))
    for pat in [x for x in ("P1", "P2", "P3", "P4", "P5") if x in PATTERNS]:
        for mode in ("DELETE", "WAL"):
            for w in (2, 4):
                for t in range(TRIALS):
                    plan.append((pat, w, mode, False, t))
    done = 0
    with open(OUT, "w") as f:
        for (pat, w, mode, forced, t) in plan:
            if time.time() - t_start > TIME_BUDGET:
                f.write(json.dumps({"aborted": True, "completed_trials": done,
                                    "plan_size": len(plan)}) + "\n")
                f.flush()
                break
            rec = run_trial(pat, w, mode, forced, t)
            f.write(json.dumps(rec) + "\n"); f.flush()
            done += 1
    print(json.dumps({"trials_done": done, "plan_size": len(plan),
                      "elapsed_s": round(time.time() - t_start, 1), "meta": meta}))

if __name__ == "__main__":
    mp.set_start_method("fork")
    main()
