#!/usr/bin/env python3
"""In-gap visibility probe for a shared sqlite3 connection.

Arm C of the main fixture counted facts without edges *after* both writer
threads joined. That count cannot distinguish a torn group from the peer
thread's own edge-less fact, so this probe observes the gap itself: writer B
commits the shared transaction, then writer A - which has inserted a fact and
not yet its edge - is observed by a *separate* connection before it writes the
edge. Standard library only, no network, no sleeps: both threads are ordered by
threading.Event.
"""
import json
import os
import sqlite3
import sys
import tempfile
import threading
import time

FACTS = [f"fact-{i:02d}" for i in range(40)]
TRIALS = 10
ROOT = sys.argv[1] if len(sys.argv) > 1 else tempfile.mkdtemp(prefix="torn-probe-")


def fresh_db(tag, trial):
    path = os.path.join(ROOT, f"{tag}_{trial}.db")
    for suffix in ("", "-wal", "-shm"):
        if os.path.exists(path + suffix):
            os.unlink(path + suffix)
    con = sqlite3.connect(path)
    con.executescript(
        "CREATE TABLE memory(id INTEGER PRIMARY KEY, fact TEXT UNIQUE, created_at TEXT);"
        "CREATE TABLE edge(id INTEGER PRIMARY KEY, fact_id INTEGER REFERENCES memory(id), kind TEXT);"
    )
    con.commit()
    con.close()
    return path


def probe(path):
    """Independent connection: what a reader can see right now."""
    con = sqlite3.connect(path, timeout=5)
    try:
        facts = [r[0] for r in con.execute("SELECT fact FROM memory ORDER BY id")]
        orphans = [
            r[0]
            for r in con.execute(
                "SELECT m.fact FROM memory m LEFT JOIN edge e ON e.fact_id = m.id WHERE e.id IS NULL"
            )
        ]
        edges = con.execute("SELECT COUNT(*) FROM edge").fetchone()[0]
        return {"facts": facts, "orphans": orphans, "edges": edges}
    finally:
        con.close()


def trial_once(trial):
    path = fresh_db("torn", trial)
    conn = sqlite3.connect(path, check_same_thread=False)
    fact_done = threading.Event()
    peer_committed = threading.Event()
    log = {}

    def writer_a():
        cur = conn.execute(
            "INSERT INTO memory(fact, created_at) VALUES(?,?)", (FACTS[0], "2026-12-18T00:00:00Z")
        )
        fact_id = cur.lastrowid
        log["a_fact_id"] = fact_id
        fact_done.set()
        if not peer_committed.wait(10):
            log["a_timeout"] = True
        log["gap_observation"] = probe(path)
        conn.execute("INSERT INTO edge(fact_id, kind) VALUES(?,?)", (fact_id, "derived"))
        conn.commit()
        log["a_commit"] = "ok"

    def writer_b():
        if not fact_done.wait(10):
            log["b_timeout"] = True
        conn.execute(
            "INSERT INTO memory(fact, created_at) VALUES(?,?)", (FACTS[1], "2026-12-18T00:00:01Z")
        )
        conn.commit()
        log["b_commit"] = "ok"
        peer_committed.set()

    ta = threading.Thread(target=writer_a)
    tb = threading.Thread(target=writer_b)
    ta.start()
    tb.start()
    ta.join()
    tb.join()
    final = probe(path)
    conn.close()
    for suffix in ("", "-wal", "-shm"):
        if os.path.exists(path + suffix):
            os.unlink(path + suffix)

    gap = log.get("gap_observation", {})
    return {
        "arm": "C_probe",
        "trial": trial,
        "connection": "one shared connection, check_same_thread=False, default isolation_level",
        "journal_mode": "DELETE",
        "writer_a_fact": FACTS[0],
        "writer_b_fact": FACTS[1],
        "gap_facts_visible": gap.get("facts", []),
        "gap_edges_visible": gap.get("edges"),
        "gap_orphans": gap.get("orphans", []),
        "a_fact_visible_without_edge": FACTS[0] in gap.get("orphans", []),
        "final_facts": final.get("facts", []),
        "final_edges": final.get("edges"),
        "log": {k: v for k, v in log.items() if k != "gap_observation"},
    }


def main():
    os.makedirs(ROOT, exist_ok=True)
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "torn_gap_probe.jsonl")
    rows = []
    for trial in range(TRIALS):
        rec = trial_once(trial)
        rec["ts"] = time.time()
        rows.append(rec)
        print(json.dumps(rec))
    with open(out, "w") as fh:
        for rec in rows:
            fh.write(json.dumps(rec, sort_keys=True) + "\n")
    hit = sum(1 for r in rows if r["a_fact_visible_without_edge"])
    print(f"\n{hit}/{len(rows)} trials: writer A's fact was visible on a separate "
          f"connection while its edge row did not yet exist")
    print(f"records: {out}")


if __name__ == "__main__":
    main()
