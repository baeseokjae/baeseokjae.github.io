#!/usr/bin/env python3
"""Fixture: does OFFSET paging on a mutating SQLite facts table lose live rows?

Arms:
  A: fresh autocommit connection per page, ORDER BY id LIMIT 100 OFFSET k
  B: keyset paging, WHERE id > last ORDER BY id LIMIT 100 (fresh conn per page)
  C: one connection, BEGIN before page 1, LIMIT/OFFSET pages inside the txn, COMMIT at end

Scenarios:
  S1 single_delete : compactor deletes the 100 oldest live rows once, between page 1 and page 2
  S2 delete_each_page : same 100-row delete after every page
  S3 backdated_insert : ORDER BY created_at keyset paging + row inserted with created_at earlier than watermark
  S4 timer_5ms : compactor on a 5 ms thread timer (timing sensitivity)

Verifier compares ID sets (not COUNT(*)).
"""
import json, os, sqlite3, sys, threading, time, platform

ROWS = 5000
PAGE = 100


def base_created_at(i):
    return "2026-01-%02dT%02d:%02d:%02d" % (1 + (i // 1000) % 28, (i // 60) % 24, i % 60, i % 60)


def make_db(path):
    if os.path.exists(path):
        os.remove(path)
    for suf in ("-wal", "-shm"):
        if os.path.exists(path + suf):
            os.remove(path + suf)
    c = sqlite3.connect(path)
    c.execute("PRAGMA journal_mode=WAL")
    c.execute("PRAGMA synchronous=NORMAL")
    c.execute("CREATE TABLE facts(id INTEGER PRIMARY KEY, text TEXT, created_at TEXT)")
    c.executemany("INSERT INTO facts(id,text,created_at) VALUES(?,?,?)",
                  ((i, "fact-%d" % i, base_created_at(i)) for i in range(1, ROWS + 1)))
    c.commit()
    c.close()


def ids_now(path):
    c = sqlite3.connect(path)
    s = {r[0] for r in c.execute("SELECT id FROM facts")}
    c.close()
    return s


def ids_now_conn(c):
    return {r[0] for r in c.execute("SELECT id FROM facts")}


def compactor_delete_oldest(path, n):
    """Delete the n oldest live rows; return the ids actually deleted and committed."""
    c = sqlite3.connect(path, timeout=10)
    ids = [r[0] for r in c.execute("SELECT id FROM facts ORDER BY id LIMIT ?", (n,))]
    if ids:
        c.executemany("DELETE FROM facts WHERE id=?", ((i,) for i in ids))
    c.commit()
    c.close()
    return set(ids)


def arm_a(path, hook=None):
    """OFFSET paging, autocommit, fresh connection per page."""
    out, pages = [], 0
    k = 0
    while True:
        c = sqlite3.connect(path, timeout=10)
        rows = c.execute("SELECT id,text FROM facts ORDER BY id LIMIT ? OFFSET ?", (PAGE, k)).fetchall()
        c.close()
        out.extend(r[0] for r in rows)
        pages += 1
        if len(rows) < PAGE:
            break
        k += PAGE
        if hook:
            hook(pages)
    return out, pages


def arm_b(path, hook=None):
    out, pages, last = [], 0, 0
    while True:
        c = sqlite3.connect(path, timeout=10)
        rows = c.execute("SELECT id,text FROM facts WHERE id > ? ORDER BY id LIMIT ?", (last, PAGE)).fetchall()
        c.close()
        out.extend(r[0] for r in rows)
        pages += 1
        if not rows:
            break
        last = rows[-1][0]
        if len(rows) < PAGE:
            break
        if hook:
            hook(pages)
    return out, pages


def arm_b_created(path, hook=None, backdate_at_page=None):
    """Keyset paging on a non-monotonic sort key (created_at, id) + backdated insert."""
    out, pages, last = [], 0, ("", 0)
    while True:
        c = sqlite3.connect(path, timeout=10)
        rows = c.execute("SELECT id,created_at FROM facts WHERE (created_at,id) > (?,?) "
                         "ORDER BY created_at,id LIMIT ?", (last[0], last[1], PAGE)).fetchall()
        c.close()
        out.extend(r[0] for r in rows)
        pages += 1
        if not rows:
            break
        last = (rows[-1][1], rows[-1][0])
        if backdate_at_page and pages == backdate_at_page:
            # writer inserts a NEW fact whose created_at sorts BEFORE the current watermark
            c = sqlite3.connect(path, timeout=10)
            newid = (c.execute("SELECT MAX(id) FROM facts").fetchone()[0] or 0) + 1
            c.execute("INSERT INTO facts(id,text,created_at) VALUES(?,?,?)",
                      (newid, "backdated-%d" % newid, "2025-06-01T00:00:00"))
            c.commit()
            c.close()
        if len(rows) < PAGE:
            if backdate_at_page and pages == backdate_at_page:
                continue
            break
        if hook:
            hook(pages)
    return out, pages


def arm_c(path, hook=None):
    """One read transaction (BEGIN .. COMMIT) around all pages."""
    c = sqlite3.connect(path, timeout=10, isolation_level=None)
    c.execute("BEGIN")
    out, pages, k = [], 0, 0
    try:
        while True:
            rows = c.execute("SELECT id,text FROM facts ORDER BY id LIMIT ? OFFSET ?", (PAGE, k)).fetchall()
            out.extend(r[0] for r in rows)
            pages += 1
            if len(rows) < PAGE:
                break
            k += PAGE
            if hook:
                hook(pages)
    finally:
        c.execute("COMMIT")
        c.close()
    return out, pages


def verdict(exported, live_end, deleted, live_start, arm, scenario, trial, pages, elapsed, exit_code=0):
    exp_set = set(exported)
    missing_live = sorted(live_end - exp_set)
    missing_live_never_deleted = sorted((live_end - exp_set) - deleted)
    skipped_then_deleted = sorted(deleted - exp_set)
    dup = len(exported) - len(exp_set)
    extra = sorted(exp_set - live_start)
    return {
        "arm": arm, "scenario": scenario, "trial": trial, "pages": pages,
        "exported_count": len(exported), "exported_distinct": len(exp_set),
        "live_at_start": len(live_start), "live_at_end": len(live_end),
        "deleted_during_run": len(deleted),
        "missing_live": len(missing_live),
        "missing_live_never_deleted": len(missing_live_never_deleted),
        "missing_live_ids_sample": missing_live[:20],
        "skipped_then_deleted": len(skipped_then_deleted),
        "skipped_then_deleted_ids_sample": skipped_then_deleted[:20],
        "duplicates": dup,
        "extra_exported_not_in_start": len(extra),
        "extra_ids_sample": extra[:20],
        "elapsed_ms": round(elapsed * 1000, 2),
        "exit_code": exit_code,
        "count_match_but_incomplete": (len(exp_set) == len(live_end) and len(missing_live) > 0),
    }


def run_trial(arm_name, scenario, trial, tmpdir):
    path = os.path.join(tmpdir, "memory.db")
    make_db(path)
    live_start = ids_now(path)
    deleted, counter = set(), {"n": 0}

    def single_hook(pages):
        if pages == 1:
            deleted.update(compactor_delete_oldest(path, PAGE))

    def each_page_hook(pages):
        deleted.update(compactor_delete_oldest(path, PAGE))

    t0 = time.time()
    ex = 0
    if arm_name == "A":
        exported, pages = arm_a(path, single_hook if scenario == "S1_single_delete" else (each_page_hook if scenario == "S2_delete_each_page" else None))
    elif arm_name == "B":
        exported, pages = arm_b(path, single_hook if scenario == "S1_single_delete" else (each_page_hook if scenario == "S2_delete_each_page" else None))
    elif arm_name == "C":
        exported, pages = arm_c(path, single_hook if scenario == "S1_single_delete" else (each_page_hook if scenario == "S2_delete_each_page" else None))
    elif arm_name == "Bcreated":
        exported, pages = arm_b_created(path, None, backdate_at_page=5)
    else:
        raise ValueError(arm_name)
    elapsed = time.time() - t0
    live_end = ids_now(path)
    return verdict(exported, live_end, deleted, live_start, arm_name, scenario, trial, pages, elapsed, ex)


def run_timer_trial(arm_name, trial, tmpdir):
    """Compactor on a 5 ms timer thread: shows timing sensitivity."""
    path = os.path.join(tmpdir, "memory.db")
    make_db(path)
    live_start = ids_now(path)
    deleted = set()
    stop = threading.Event()

    def compactor():
        c = sqlite3.connect(path, timeout=10)
        while not stop.is_set():
            time.sleep(0.005)
            try:
                ids = [r[0] for r in c.execute("SELECT id FROM facts ORDER BY id LIMIT 20")]
                if ids:
                    c.executemany("DELETE FROM facts WHERE id=?", ((i,) for i in ids))
                    c.commit()
                    deleted.update(ids)
            except sqlite3.Error:
                pass
        c.close()

    th = threading.Thread(target=compactor, daemon=True)
    th.start()
    t0 = time.time()
    if arm_name == "A":
        exported, pages = arm_a(path, None)
    elif arm_name == "B":
        exported, pages = arm_b(path, None)
    else:
        exported, pages = arm_c(path, None)
    elapsed = time.time() - t0
    stop.set()
    th.join(timeout=2)
    live_end = ids_now(path)
    return verdict(exported, live_end, deleted, live_start, arm_name, "S4_timer_5ms", trial, pages, elapsed, 0)


def main():
    tmpdir = sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.abspath(__file__))
    trials = int(sys.argv[2]) if len(sys.argv) > 2 else 20
    timer_trials = int(sys.argv[3]) if len(sys.argv) > 3 else 5
    out = {
        "meta": {
            "host": platform.node(),
            "platform": platform.platform(),
            "python": sys.version.split()[0],
            "sqlite3_module": sqlite3.version,
            "sqlite3_lib": sqlite3.sqlite_version,
            "journal_mode": "WAL",
            "synchronous": "NORMAL",
            "rows": ROWS, "page_size": PAGE,
            "trials_per_arm": trials, "timer_trials_per_arm": timer_trials,
            "started_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        },
        "trials": [],
    }
    for scenario in ("S1_single_delete", "S2_delete_each_page"):
        for arm in ("A", "B", "C"):
            for t in range(1, trials + 1):
                out["trials"].append(run_trial(arm, scenario, t, tmpdir))
    for t in range(1, trials + 1):
        out["trials"].append(run_trial("Bcreated", "S3_backdated_insert", t, tmpdir))
    for arm in ("A", "B", "C"):
        for t in range(1, timer_trials + 1):
            out["trials"].append(run_timer_trial(arm, t, tmpdir))
    out["meta"]["finished_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

    # per-arm/scenario summary
    summary = {}
    for tr in out["trials"]:
        key = tr["scenario"] + "|" + tr["arm"]
        s = summary.setdefault(key, {"n": 0, "missing_live_total": 0, "missing_live_never_deleted_total": 0,
                                     "skipped_then_deleted_total": 0, "dup_total": 0,
                                     "extra_total": 0, "exit_codes": set(), "count_match_incomplete": 0,
                                     "exported_total": 0, "live_end_total": 0, "pages_total": 0,
                                     "elapsed_ms_total": 0.0, "missing_live_ids_union": set()})
        s["n"] += 1
        s["missing_live_total"] += tr["missing_live"]
        s["missing_live_never_deleted_total"] += tr["missing_live_never_deleted"]
        s["skipped_then_deleted_total"] += tr["skipped_then_deleted"]
        s["dup_total"] += tr["duplicates"]
        s["extra_total"] += tr["extra_exported_not_in_start"]
        s["exit_codes"].add(tr["exit_code"])
        s["count_match_incomplete"] += 1 if tr["count_match_but_incomplete"] else 0
        s["exported_total"] += tr["exported_distinct"]
        s["live_end_total"] += tr["live_at_end"]
        s["pages_total"] += tr["pages"]
        s["elapsed_ms_total"] += tr["elapsed_ms"]
        s["missing_live_ids_union"].update(tr["missing_live_ids_sample"])
    for k, s in summary.items():
        s["exit_codes"] = sorted(s["exit_codes"])
        s["mean_exported"] = round(s["exported_total"] / s["n"], 1)
        s["mean_live_end"] = round(s["live_end_total"] / s["n"], 1)
        s["mean_pages"] = round(s["pages_total"] / s["n"], 1)
        s["mean_elapsed_ms"] = round(s["elapsed_ms_total"] / s["n"], 2)
        s["missing_live_ids_seen"] = sorted(s["missing_live_ids_union"])[:20]
        del s["missing_live_ids_union"]
        del s["exported_total"]; del s["live_end_total"]; del s["pages_total"]; del s["elapsed_ms_total"]
    out["summary"] = summary
    p = os.path.join(tmpdir, "results.json")
    with open(p, "w") as f:
        json.dump(out, f, indent=1, sort_keys=True)
    print(json.dumps({"meta": out["meta"], "summary": summary}, indent=1, sort_keys=True))
    print("WROTE", p)


if __name__ == "__main__":
    main()
