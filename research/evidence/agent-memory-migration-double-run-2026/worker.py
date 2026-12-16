"""One startup worker: applies (or tries to apply) the memory-schema migration.

Invoked as a separate OS process by fixture.py so that the race is a real
inter-process race over one SQLite file, not threads inside one interpreter.

usage: worker.py DB ARM START_AT_EPOCH GAP_MS KILL_AFTER_STMT1
ARM is one of: naive | guarded
Emits one JSON object on stdout. Exit code 0 = started and finished cleanly,
3 = migration raised, 4 = barrier missed.
"""
import json
import os
import signal
import sqlite3
import sys
import time

TARGET_VERSION = 1
BUSY_TIMEOUT_MS = 5000

DDL = [
    ("alter", "ALTER TABLE facts ADD COLUMN confidence REAL"),
    ("index", "CREATE INDEX idx_facts_confidence ON facts(confidence)"),
]


def emit(**kw):
    sys.stdout.write(json.dumps(kw) + "\n")
    sys.stdout.flush()


def main() -> int:
    db_path, arm, start_at, gap_ms, kill_after_stmt1 = sys.argv[1:6]
    start_at = float(start_at)
    gap_ms = int(gap_ms)
    kill_after_stmt1 = int(kill_after_stmt1)
    worker_pid = os.getpid()

    # Barrier: every worker sleeps until the same absolute wall-clock instant so
    # the "both processes read version 0" window is reproducible, not luck.
    time.sleep(max(0.0, start_at - time.time()))
    rec = {
        "arm": arm,
        "worker_pid": worker_pid,
        "t_read_version": None,
        "version_read": None,
        "outcome": None,
        "error_class": None,
        "error_message": None,
        "statements_done": [],
    }

    con = sqlite3.connect(db_path, timeout=BUSY_TIMEOUT_MS / 1000.0, isolation_level=None)
    con.execute("PRAGMA busy_timeout=%d" % BUSY_TIMEOUT_MS)

    try:
        if arm == "naive":
            # check-then-act: read the version in autocommit mode, then DDL.
            rec["t_read_version"] = time.time()
            rec["version_read"] = con.execute("PRAGMA user_version").fetchone()[0]
            if rec["version_read"] >= TARGET_VERSION:
                rec["outcome"] = "skipped_version_current"
            else:
                if gap_ms:
                    # Widens the read->write window to make the interleaving
                    # deterministic; recorded in results so the article can say
                    # exactly how much slack the failing schedule was given.
                    time.sleep(gap_ms / 1000.0)
                for name, sql in DDL:
                    con.execute(sql)
                    rec["statements_done"].append(name)
                    if kill_after_stmt1 and name == "alter":
                        os.kill(os.getpid(), signal.SIGKILL)
                con.execute("PRAGMA user_version=%d" % TARGET_VERSION)
                rec["statements_done"].append("user_version")
                rec["outcome"] = "migrated"
        elif arm == "guarded":
            # Serialise the whole migration and re-read the version *inside* it.
            con.execute("BEGIN IMMEDIATE")
            rec["t_read_version"] = time.time()
            rec["version_read"] = con.execute("PRAGMA user_version").fetchone()[0]
            if rec["version_read"] >= TARGET_VERSION:
                con.execute("COMMIT")
                rec["outcome"] = "skipped_version_current"
            else:
                for name, sql in DDL:
                    con.execute(sql)
                    rec["statements_done"].append(name)
                    if kill_after_stmt1 and name == "alter":
                        os.kill(os.getpid(), signal.SIGKILL)
                con.execute("PRAGMA user_version=%d" % TARGET_VERSION)
                rec["statements_done"].append("user_version")
                con.execute("COMMIT")
                rec["outcome"] = "migrated"
        else:
            raise SystemExit("unknown arm %r" % arm)
    except Exception as exc:  # noqa: BLE001 - the exception identity is the datum
        rec["outcome"] = "failed"
        rec["error_class"] = type(exc).__name__
        rec["error_message"] = str(exc)
        emit(**rec)
        return 3

    emit(**rec)
    return 0


if __name__ == "__main__":
    sys.exit(main())
