"""Deterministic measurement of Python sqlite3 connection sharing across threads.

stdlib only, no network, no model. Every interleaving is ordered by threading.Barrier
or threading.Event; no sleeps are used to create races.
"""
import json, os, sqlite3, sys, threading, time, queue, uuid

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results.jsonl")
facts = ["f%02d" % i for i in range(40)]
rows = []
lock = threading.Lock()

def rec(**kw):
    kw.setdefault("ts", time.time())
    with lock:
        rows.append(kw)

def fresh_db(name):
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "db-%s-%s.sqlite" % (name, uuid.uuid4().hex[:8]))
    c = sqlite3.connect(p)
    c.executescript("""
        PRAGMA journal_mode=DELETE;
        CREATE TABLE memory(id INTEGER PRIMARY KEY, fact TEXT UNIQUE, created_at TEXT);
        CREATE TABLE edge(id INTEGER PRIMARY KEY, fact_id INTEGER REFERENCES memory(id), kind TEXT);
    """)
    c.commit(); c.close()
    return p

def count(p, table="memory"):
    c = sqlite3.connect(p, timeout=5)
    n = c.execute("SELECT COUNT(*) FROM %s" % table).fetchone()[0]
    c.close(); return n

def facts_without_edge(p):
    c = sqlite3.connect(p, timeout=5)
    n = c.execute("SELECT COUNT(*) FROM memory m WHERE NOT EXISTS (SELECT 1 FROM edge e WHERE e.fact_id=m.id)").fetchone()[0]
    c.close(); return n

def now():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

# ---------------- Arm A: default thread affinity ----------------
def arm_a(trials=50):
    for t in range(trials):
        p = fresh_db("a")
        conn = sqlite3.connect(p)          # created in main thread
        res = {}
        def worker():
            res["tid"] = threading.get_ident()
            res["where"] = "execute"
            try:
                conn.execute("INSERT INTO memory(fact,created_at) VALUES(?,?)", (facts[t % 40], now()))
            except Exception as e:
                res["exc"] = type(e).__name__; res["msg"] = str(e); return
            try:
                conn.commit(); res["commit"] = "ok"
            except Exception as e:
                res["exc2"] = type(e).__name__; res["msg2"] = str(e)
        th = threading.Thread(target=worker); th.start(); th.join()
        main_tid = threading.get_ident()
        usable = None; err = None
        try:
            usable = conn.execute("SELECT COUNT(*) FROM memory").fetchone()[0]
        except Exception as e:
            err = type(e).__name__ + ": " + str(e)
        rec(arm="A", trial=t, main_thread=main_tid, worker=res.get("tid"),
            raised_at=res.get("where"), exc=res.get("exc"), msg=res.get("msg"),
            commit_after=res.get("commit"), rows_after_worker=count(p),
            main_thread_reuse=("ok count=%s" % usable) if err is None else err)
        conn.close(); os.unlink(p)

# ---------------- Arm B: shared connection, three transaction modes ----------------
def connect_shared(p, mode):
    if mode == "legacy":
        return sqlite3.connect(p, check_same_thread=False)          # isolation_level=""
    if mode == "explicit":
        return sqlite3.connect(p, check_same_thread=False, isolation_level=None)
    if mode == "autocommit_true":
        return sqlite3.connect(p, check_same_thread=False, autocommit=True)
    raise ValueError(mode)

def begin(conn, mode):
    if mode == "explicit":
        conn.execute("BEGIN IMMEDIATE")

def arm_b(mode, scenario, trials=10):
    for t in range(trials):
        p = fresh_db("b")
        conn = connect_shared(p, mode)
        started = threading.Barrier(2)
        a_inserted = threading.Event()
        b_done = threading.Event()
        log = {}

        def writer_a():
            started.wait(10)          # both writers are live before either statement
            try:
                begin(conn, mode)
                conn.execute("INSERT INTO memory(fact,created_at) VALUES(?,?)", (facts[0], now()))
                log["a_insert"] = "ok"
            except Exception as e:
                log["a_insert_exc"] = type(e).__name__ + ": " + str(e); b_done.set(); return
            a_inserted.set()
            b_done.wait(10)
            try:
                conn.commit(); log["a_commit"] = "ok"
                log["a_in_transaction_after"] = conn.in_transaction
            except Exception as e:
                log["a_commit_exc"] = type(e).__name__ + ": " + str(e)

        def writer_b():
            started.wait(10)          # both writers are live before either statement
            if scenario == "peer_rollback":
                # B retries a fact A has already inserted in the same open transaction
                # (a retried batch is the ordinary way this happens), so UNIQUE(memory.fact)
                # raises a real IntegrityError inside that transaction. B's handler then
                # calls rollback(), which is the code path under test.
                a_inserted.wait(10)
                try:
                    begin(conn, mode)
                    conn.execute("INSERT INTO memory(fact,created_at) VALUES(?,?)", (facts[0], now()))
                    log["b_insert"] = "ok"
                except Exception as e:
                    log["b_insert_exc"] = type(e).__name__ + ": " + str(e)
                    try:
                        conn.rollback(); log["b_rollback"] = "ok"
                    except Exception as e2:
                        log["b_rollback_exc"] = type(e2).__name__ + ": " + str(e2)
                    b_done.set(); return
                # a duplicate that did not raise: same handler, recorded as such
                try:
                    conn.rollback(); log["b_rollback"] = "ok_noraise"
                except Exception as e2:
                    log["b_rollback_exc"] = type(e2).__name__ + ": " + str(e2)
                b_done.set(); return
            try:
                begin(conn, mode)
                conn.execute("INSERT INTO memory(fact,created_at) VALUES(?,?)", (facts[1], now()))
                log["b_insert"] = "ok"
            except Exception as e:
                log["b_insert_exc"] = type(e).__name__ + ": " + str(e); b_done.set(); return
            a_inserted.wait(10)
            try:
                conn.commit(); log["b_commit"] = "ok"
            except Exception as e:
                log["b_" + scenario + "_exc"] = type(e).__name__ + ": " + str(e)
            b_done.set()

        ta = threading.Thread(target=writer_a); tb = threading.Thread(target=writer_b)
        ta.start(); tb.start(); ta.join(); tb.join()
        n = count(p)
        rec(arm="B", mode=mode, scenario=scenario, trial=t, log=log, rows=n,
            b_exc=log.get("b_insert_exc"),
            writer_reported_success=("a_commit" in log and log.get("a_commit") == "ok"),
            expected_rows=2, lost_rows=2 - n)
        conn.close(); os.unlink(p)

# ---------------- Arm C: torn pair published by a peer commit ----------------
def arm_c(mode="legacy", trials=10):
    for t in range(trials):
        p = fresh_db("c")
        conn = connect_shared(p, mode)
        fact_done = threading.Event(); peer_committed = threading.Event(); log = {}

        def writer_a():
            try:
                begin(conn, mode)
                cur = conn.execute("INSERT INTO memory(fact,created_at) VALUES(?,?)", (facts[0], now()))
                fid = cur.lastrowid
                log["a_fact_id"] = fid
                fact_done.set()
                peer_committed.wait(10)
                conn.execute("INSERT INTO edge(fact_id,kind) VALUES(?,?)", (fid, "derived"))
                conn.commit(); log["a_commit"] = "ok"
            except Exception as e:
                log["a_exc"] = type(e).__name__ + ": " + str(e)

        def writer_b():
            fact_done.wait(10)
            try:
                begin(conn, mode)
                conn.execute("INSERT INTO memory(fact,created_at) VALUES(?,?)", (facts[1], now()))
                conn.commit(); log["b_commit"] = "ok"
            except Exception as e:
                log["b_exc"] = type(e).__name__ + ": " + str(e)
            peer_committed.set()

        ta = threading.Thread(target=writer_a); tb = threading.Thread(target=writer_b)
        ta.start(); tb.start(); ta.join(); tb.join()
        torn = facts_without_edge(p)
        rec(arm="C", mode=mode, trial=t, log=log, fact_without_edge=torn,
            rows=count(p), edges=count(p, "edge"))
        conn.close(); os.unlink(p)

# ---------------- Arm D: which detector catches the loss ----------------
def arm_d(trials=5):
    for t in range(trials):
        p = fresh_db("d")
        conn = connect_shared(p, "legacy")
        mon = sqlite3.connect(p, timeout=5)      # separate connection, the 'monitor'
        dv_before_writer = conn.execute("PRAGMA data_version").fetchone()[0]
        dv_before_mon = mon.execute("PRAGMA data_version").fetchone()[0]
        a_inserted = threading.Event(); b_done = threading.Event(); log = {}
        def writer_a():
            conn.execute("INSERT INTO memory(fact,created_at) VALUES(?,?)", (facts[0], now()))
            log["a_reported"] = "saved"
            a_inserted.set(); b_done.wait(10)
            conn.commit(); log["a_commit"] = "ok"
        def writer_b():
            a_inserted.wait(10)
            try:
                conn.execute("INSERT INTO memory(fact,created_at) VALUES(?,?)", (facts[0], now()))   # duplicate of A's fact
                log["b_insert"] = "ok"
            except Exception as e:
                log["b_exc"] = type(e).__name__ + ": " + str(e)
            conn.rollback(); log["b"] = "rollback ok"; b_done.set()
        ta = threading.Thread(target=writer_a); tb = threading.Thread(target=writer_b)
        ta.start(); tb.start(); ta.join(); tb.join()
        dv_after_writer = conn.execute("PRAGMA data_version").fetchone()[0]
        dv_after_mon = mon.execute("PRAGMA data_version").fetchone()[0]
        rec(arm="D", trial=t, log=log, rows=count(p),
            writer_says_saved=1, data_version_writer=[dv_before_writer, dv_after_writer],
            data_version_monitor=[dv_before_mon, dv_after_mon])
        conn.close(); mon.close(); os.unlink(p)

# ---------------- Arm E: repair ladder ----------------
def workload_writer(conn_factory, n_per, stats, errors, name, torn):
    try:
        conn = conn_factory()
        for i in range(n_per):
            try:
                conn.execute("BEGIN IMMEDIATE")
                cur = conn.execute("INSERT INTO memory(fact,created_at) VALUES(?,?)",
                                   ("%s-%d-%d" % (name, threading.get_ident() % 100000, i), now()))
                conn.execute("INSERT INTO edge(fact_id,kind) VALUES(?,?)", (cur.lastrowid, "derived"))
                conn.commit(); stats.append(1)
            except Exception as e:
                errors.append(type(e).__name__ + ": " + str(e))
                try: conn.rollback()
                except Exception: pass
        if torn is not None:
            torn.append(facts_without_edge(DB_E))
        conn.close()
    except Exception as e:
        errors.append("outer " + type(e).__name__ + ": " + str(e))

def arm_e(kind, trials=10, n_per=10):
    global DB_E
    for t in range(trials):
        p = fresh_db("e")
        DB_E = p
        barrier = threading.Barrier(2)
        shared_conn = connect_shared(p, "explicit")
        stats = []; errors = []; torn = []
        local = threading.local()
        def per_thread_conn(busy):
            def f():
                c = sqlite3.connect(p, timeout=5, check_same_thread=False)
                c.execute("PRAGMA journal_mode=WAL")
                c.execute("PRAGMA busy_timeout=%d" % busy)
                return c
            return f
        def shared_locked():
            return None  # handled in run()
        created = {}
        def run():
            barrier.wait(10)
            if kind == "thread_local_busy5000":
                workload_writer(per_thread_conn(5000), n_per, stats, errors, "a", torn)
            elif kind == "thread_local_busy0":
                workload_writer(per_thread_conn(0), n_per, stats, errors, "a", torn)
            elif kind == "shared_lock":
                for i in range(n_per):
                    try:
                        with _LOCK:
                            shared_conn.execute("BEGIN IMMEDIATE")
                            cur = shared_conn.execute("INSERT INTO memory(fact,created_at) VALUES(?,?)", ("L-%d-%d" % (threading.get_ident(), i), now()))
                            shared_conn.execute("INSERT INTO edge(fact_id,kind) VALUES(?,?)", (cur.lastrowid, "derived"))
                            shared_conn.commit(); stats.append(1)
                    except Exception as e:
                        errors.append(type(e).__name__ + ": " + str(e))
                        try: shared_conn.rollback()
                        except Exception: pass
                torn.append(facts_without_edge(p))
            elif kind == "single_writer_queue":
                q.put((threading.get_ident(), n_per))
        _LOCK = threading.Lock()
        q = queue.Queue()
        def drain():
            while True:
                item = q.get()
                if item is None: break
                name, cnt = item
                conn = connect_shared(p, "explicit")
                for i in range(cnt):
                    conn.execute("BEGIN IMMEDIATE")
                    cur = conn.execute("INSERT INTO memory(fact,created_at) VALUES(?,?)", ("%s-q%d" % (name, i), now()))
                    conn.execute("INSERT INTO edge(fact_id,kind) VALUES(?,?)", (cur.lastrowid, "derived"))
                    conn.commit(); stats.append(1)
                conn.close()
        if kind == "single_writer_queue":
            d = threading.Thread(target=drain); d.start()
            producers = [threading.Thread(target=run) for _ in range(2)]
            for x in producers: x.start()
            for x in producers: x.join()
            q.put(None); d.join()
            torn.append(facts_without_edge(p))
        else:
            ths = [threading.Thread(target=run) for _ in range(2)]
            for x in ths: x.start()
            for x in ths: x.join()
        rec(arm="E", kind=kind, trial=t, committed=len(stats), errors=len(errors),
            error_sample=errors[:3], rows=count(p), edges=count(p, "edge"),
            fact_without_edge=(torn[-1] if torn else None), expected_rows=2 * n_per)
        os.unlink(p)

if __name__ == "__main__":
    arm_a(10)
    arm_b("legacy", "natural_commit", 10)
    arm_b("legacy", "peer_rollback", 10)
    arm_c("legacy", 10)
    arm_d(5)
    for k in ["thread_local_busy5000", "thread_local_busy0", "shared_lock", "single_writer_queue"]:
        arm_e(k, 2, 5)
    with open(OUT, "w") as f:
        for r in rows: f.write(json.dumps(r, sort_keys=True) + "\n")
    print("rows", len(rows))
