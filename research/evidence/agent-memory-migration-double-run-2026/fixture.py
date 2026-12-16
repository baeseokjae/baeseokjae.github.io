"""Harness for the agent-memory double-run migration experiment.

Stdlib only. No network, no model. One SQLite file per trial inside $TMPDIR.
Workers are real OS processes started together at a shared absolute timestamp.

Arms
  A  naive check-then-act, N in {1,2,4,8}, 10 reps, read->write gap 50 ms
  A0 naive check-then-act, N=8, 10 reps, gap 0 ms (natural race rate)
  B  same statements inside BEGIN IMMEDIATE with the version re-read, N in {1,2,4,8}, 10 reps
  C  PRAGMA journal_mode/foreign_keys inside vs outside a transaction
  D  SIGKILL after the first DDL statement, then restart, autocommit and transactional

Writes one JSON object per line (append-only) to --out, which defaults to a
fresh results-<UTC timestamp>.jsonl next to this script; an existing output
file is never overwritten without --force. Each trial's database file is
created in a private memmig-* directory under $TMPDIR, and only that
directory is removed at exit -- a TMPDIR supplied in the environment is never
deleted, because this script did not create it.
Run: python fixture.py [--out run.jsonl] [--reps 10]
"""
import argparse
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
WORKER = os.path.join(HERE, "worker.py")
TARGET_VERSION = 1

BASE_SCHEMA = """
CREATE TABLE facts(
    id INTEGER PRIMARY KEY,
    subject TEXT NOT NULL,
    predicate TEXT NOT NULL,
    object TEXT NOT NULL,
    confidence REAL
)
"""

# The pre-migration schema in the article's story has no `confidence` column.
PRE_SCHEMA = """
CREATE TABLE facts(
    id INTEGER PRIMARY KEY,
    subject TEXT NOT NULL,
    predicate TEXT NOT NULL,
    object TEXT NOT NULL
)
"""


def now():
    return datetime.now(timezone.utc).isoformat()


def fresh_db(tmpdir, name):
    path = os.path.join(tmpdir, name + ".sqlite")
    if os.path.exists(path):
        os.remove(path)
    con = sqlite3.connect(path, isolation_level=None)
    con.executescript(PRE_SCHEMA)
    con.execute(
        "INSERT INTO facts(subject,predicate,object) VALUES ('agent','runs_on','sqlite')"
    )
    con.execute("PRAGMA user_version=0")
    con.close()
    return path


def inspect(path):
    con = sqlite3.connect(path, timeout=10.0, isolation_level=None)
    cols = [r[1] for r in con.execute("PRAGMA table_info(facts)").fetchall()]
    idx = sorted(r[1] for r in con.execute("PRAGMA index_list(facts)").fetchall())
    ver = con.execute("PRAGMA user_version").fetchone()[0]
    jm = con.execute("PRAGMA journal_mode").fetchone()[0]
    fk = con.execute("PRAGMA foreign_keys").fetchone()[0]
    integrity = con.execute("PRAGMA integrity_check").fetchone()[0]
    con.close()
    return {
        "columns": cols,
        "indexes": idx,
        "user_version": ver,
        "journal_mode": jm,
        "integrity_check": integrity,
    }


def launch(path, arm, n, gap_ms, reps, tmpdir, rep_tag, kill_after_statement1=False):
    """Start n workers that all wake at the same instant; collect their records."""
    start_at = time.time() + 0.25
    procs = []
    for i in range(n):
        p = subprocess.Popen(
            [
                sys.executable,
                WORKER,
                path,
                arm,
                repr(start_at),
                str(gap_ms),
                "1" if kill_after_statement1 else "0",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        procs.append(p)
    rows = []
    for i, p in enumerate(procs):
        out, err = p.communicate(timeout=60)
        rec = None
        for line in out.splitlines():
            line = line.strip()
            if line.startswith("{"):
                try:
                    rec = json.loads(line)
                except json.JSONDecodeError:
                    rec = None
        if rec is None:
            rec = {"arm": arm, "outcome": "no_record", "error_class": None,
                   "error_message": (err or "").strip()[-300:] or None,
                   "statements_done": []}
        rec["worker_index"] = i
        rec["returncode"] = p.returncode
        rec["stderr_tail"] = (err or "").strip()[-300:] or None
        rows.append(rec)
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=None,
                    help="output JSONL path (default: results-<UTC stamp>.jsonl "
                         "next to this script)")
    ap.add_argument("--reps", type=int, default=10)
    ap.add_argument("--force", action="store_true",
                    help="overwrite an existing --out file")
    args = ap.parse_args()

    # Never write over a recorded run by default: a published results.jsonl in
    # a reader's clone has to survive the documented command.
    out_path = args.out or os.path.join(
        HERE, "results-%s.jsonl" % datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ"))
    if os.path.exists(out_path):
        if not args.force:
            sys.exit("refusing to overwrite %s (pass a different --out or --force)" % out_path)
        os.remove(out_path)

    # The harness creates its own private directory under the system temp root
    # (tempfile honours $TMPDIR) and removes only that one. A TMPDIR supplied in
    # the environment is never deleted.
    tmpdir = tempfile.mkdtemp(prefix="memmig-")
    created_tmpdir = True

    def write(obj):
        obj["recorded_at"] = now()
        with open(out_path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(obj, sort_keys=True) + "\n")

    env = {
        "kind": "environment",
        "recorded_at": now(),
        "python_version": sys.version.split()[0],
        "sqlite_library_version": sqlite3.sqlite_version,
        "sqlite_module": sqlite3.__file__,
        "platform": sys.platform,
        "hostname_uname": " ".join(os.uname()),
        "cpu_count": os.cpu_count(),
        "tmpdir": tmpdir,
        "target_user_version": TARGET_VERSION,
        "pre_schema": PRE_SCHEMA.strip(),
        "migration_statements": [
            "ALTER TABLE facts ADD COLUMN confidence REAL",
            "CREATE INDEX idx_facts_confidence ON facts(confidence)",
            "PRAGMA user_version=1",
        ],
        "busy_timeout_ms": 5000,
        "note": "confidence exists as a NULL-able column in the post-migration "
                "schema; the injected ALTER is what the second starter trips on.",
    }
    write(env)
    print("[env] python %s sqlite %s" % (env["python_version"], env["sqlite_library_version"]),
          flush=True)

    # ---- Arm A: naive, gap widened ----
    for n in (1, 2, 4, 8):
        for rep in range(args.reps):
            path = fresh_db(tmpdir, "A_n%d_r%d" % (n, rep))
            rows = launch(path, "naive", n, 50, args.reps, tmpdir, "A_n%d_r%d" % (n, rep))
            snap = inspect(path)
            rec = {
                "kind": "trial",
                "arm": "A_naive",
                "n_workers": n,
                "rep": rep,
                "gap_ms": 50,
                "per_worker": [
                    {k: r.get(k) for k in ("worker_index", "returncode", "outcome",
                                           "version_read", "error_class", "error_message",
                                           "statements_done")}
                    for r in rows
                ],
                "workers_failed": sum(1 for r in rows if r.get("returncode") not in (0,)),
                "workers_nonzero": sum(1 for r in rows if r.get("returncode") not in (0,)),
                "outcome_counts": {
                    o: sum(1 for r in rows if r.get("outcome") == o)
                    for o in sorted({r.get("outcome") for r in rows})
                },
                "final_schema": snap,
                "duplicate_column_error": any(
                    "duplicate column" in (r.get("error_message") or "") for r in rows
                ),
            }
            write(rec)
        print("[A] n=%d done" % n, flush=True)

    # ---- Arm A0: naive, no artificial gap ----
    for rep in range(args.reps):
        path = fresh_db(tmpdir, "A0_r%d" % rep)
        rows = launch(path, "naive", 8, 0, args.reps, tmpdir, "A0_r%d" % rep)
        snap = inspect(path)
        write({
            "kind": "trial",
            "arm": "A0_naive_no_gap",
            "n_workers": 8,
            "rep": rep,
            "gap_ms": 0,
            "per_worker": [
                {k: r.get(k) for k in ("worker_index", "returncode", "outcome",
                                       "version_read", "error_class", "error_message",
                                       "statements_done")}
                for r in rows
            ],
            "workers_failed": sum(1 for r in rows if r.get("returncode") not in (0,)),
            "outcome_counts": {
                o: sum(1 for r in rows if r.get("outcome") == o)
                for o in sorted({r.get("outcome") for r in rows})
            },
            "final_schema": snap,
            "duplicate_column_error": any(
                "duplicate column" in (r.get("error_message") or "") for r in rows
            ),
        })
    print("[A0] done", flush=True)

    # ---- Arm B: guarded ----
    for n in (1, 2, 4, 8):
        for rep in range(args.reps):
            path = fresh_db(tmpdir, "B_n%d_r%d" % (n, rep))
            rows = launch(path, "guarded", n, 50, args.reps, tmpdir, "B_n%d_r%d" % (n, rep))
            snap = inspect(path)
            write({
                "kind": "trial",
                "arm": "B_guarded",
                "n_workers": n,
                "rep": rep,
                "gap_ms": 50,
                "per_worker": [
                    {k: r.get(k) for k in ("worker_index", "returncode", "outcome",
                                           "version_read", "error_class", "error_message",
                                           "statements_done")}
                    for r in rows
                ],
                "workers_failed": sum(1 for r in rows if r.get("returncode") not in (0,)),
                "outcome_counts": {
                    o: sum(1 for r in rows if r.get("outcome") == o)
                    for o in sorted({r.get("outcome") for r in rows})
                },
                "final_schema": snap,
                "duplicate_column_error": any(
                    "duplicate column" in (r.get("error_message") or "") for r in rows
                ),
            })
        print("[B] n=%d done" % n, flush=True)

    # ---- Arm C: connection PRAGMAs inside vs outside a transaction ----
    cpath = fresh_db(tmpdir, "C_pragmas")
    con = sqlite3.connect(cpath, timeout=10.0, isolation_level=None)
    c = {"kind": "arm_c", "arm": "C_pragmas", "db": os.path.basename(cpath)}
    c["before"] = {
        "journal_mode": con.execute("PRAGMA journal_mode").fetchone()[0],
        "foreign_keys": con.execute("PRAGMA foreign_keys").fetchone()[0],
    }
    con.execute("BEGIN IMMEDIATE")
    try:
        c["inside_txn_pragma_journal_mode_return"] = con.execute(
            "PRAGMA journal_mode=WAL").fetchone()[0]
        c["inside_txn_pragma_journal_mode_error"] = None
    except Exception as exc:  # noqa: BLE001 - the exception identity is the datum
        c["inside_txn_pragma_journal_mode_return"] = None
        c["inside_txn_pragma_journal_mode_error"] = {
            "error_class": type(exc).__name__, "error_message": str(exc)}
    try:
        c["inside_txn_pragma_foreign_keys_return"] = [
            list(r) for r in con.execute("PRAGMA foreign_keys=ON").fetchall()]
        c["inside_txn_pragma_foreign_keys_error"] = None
    except Exception as exc:  # noqa: BLE001
        c["inside_txn_pragma_foreign_keys_return"] = None
        c["inside_txn_pragma_foreign_keys_error"] = {
            "error_class": type(exc).__name__, "error_message": str(exc)}
    c["inside_txn_read_back"] = {
        "journal_mode": con.execute("PRAGMA journal_mode").fetchone()[0],
        "foreign_keys": con.execute("PRAGMA foreign_keys").fetchone()[0],
    }
    con.execute("COMMIT")
    c["after_commit_same_connection"] = {
        "journal_mode": con.execute("PRAGMA journal_mode").fetchone()[0],
        "foreign_keys": con.execute("PRAGMA foreign_keys").fetchone()[0],
    }
    con.close()
    con2 = sqlite3.connect(cpath, timeout=10.0, isolation_level=None)
    c["fresh_connection"] = {
        "journal_mode": con2.execute("PRAGMA journal_mode").fetchone()[0],
        "foreign_keys": con2.execute("PRAGMA foreign_keys").fetchone()[0],
    }
    # control: the same two pragmas issued with no transaction open
    c["outside_first"] = {
        "journal_mode_return": con2.execute("PRAGMA journal_mode=WAL").fetchone()[0],
        "foreign_keys_return": con2.execute("PRAGMA foreign_keys=ON").fetchall(),
    }
    c["outside_read_back"] = {
        "journal_mode": con2.execute("PRAGMA journal_mode").fetchone()[0],
        "foreign_keys": con2.execute("PRAGMA foreign_keys").fetchone()[0],
    }
    con2.close()
    con3 = sqlite3.connect(cpath, timeout=10.0, isolation_level=None)
    c["fresh_connection_after_outside_set"] = {
        "journal_mode": con3.execute("PRAGMA journal_mode").fetchone()[0],
        "foreign_keys": con3.execute("PRAGMA foreign_keys").fetchone()[0],
    }
    con3.close()
    write(c)
    print("[C] done", flush=True)

    # ---- Arm D: SIGKILL after statement 1, then restart ----
    for arm in ("naive", "guarded"):
        for rep in range(3):
            path = fresh_db(tmpdir, "D_%s_r%d" % (arm, rep))
            rows = launch(path, arm, 1, 50, args.reps, tmpdir,
                          "D_%s_r%d" % (arm, rep), kill_after_statement1=True)
            killed = inspect(path)
            # restart: run the same arm again, single process
            restart_rows = launch(path, arm, 1, 0, args.reps, tmpdir,
                                  "Drestart_%s_r%d" % (arm, rep))
            after_restart = inspect(path)
            write({
                "kind": "arm_d",
                "arm": "D_kill_%s" % arm,
                "rep": rep,
                "n_workers": 1,
                "kill_after_statement": "ALTER TABLE facts ADD COLUMN confidence REAL",
                "killed_worker": [{k: r.get(k) for k in ("returncode", "outcome",
                                                         "error_class", "error_message",
                                                         "statements_done")}
                                  for r in rows],
                "schema_after_kill": killed,
                "restart_worker": [{k: r.get(k) for k in ("returncode", "outcome",
                                                          "error_class", "error_message",
                                                          "statements_done")}
                                   for r in restart_rows],
                "schema_after_restart": after_restart,
                "restart_failed": any(r.get("returncode") not in (0,) for r in restart_rows),
            })
    print("[D] done", flush=True)

    # ---- integrity: post-migration DB is usable, confidence readable ----
    zpath = fresh_db(tmpdir, "Z_usable")
    launch(zpath, "guarded", 4, 50, args.reps, tmpdir, "Z_usable")
    con = sqlite3.connect(zpath, isolation_level=None)
    con.execute("INSERT INTO facts(subject,predicate,object,confidence) VALUES ('a','b','c',0.75)")
    got = con.execute("SELECT confidence FROM facts WHERE subject='a'").fetchone()
    write({
        "kind": "usability_check",
        "arm": "Z_usable",
        "insert_after_migration": "ok",
        "confidence_read_back": got[0] if got else None,
        "final_schema": inspect(zpath),
    })
    con.close()

    print("[done] wrote %s" % out_path, flush=True)
    if created_tmpdir:
        shutil.rmtree(tmpdir, ignore_errors=True)


if __name__ == "__main__":
    main()
