"""Isolation and ownership regression suite for agent scratch directories.

Run:  python3 run_suite.py
Exit code 0 only when every check passes. The fixture creates its run parent
with tempfile.mkdtemp(), so scratch data lands in this process's TMPDIR, and
deletes what it created. No shared hard-coded path is used and no production
data is read.
"""
from __future__ import annotations

import json
import os
import platform
import queue
import stat
import sys
import tempfile
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

# PYTHONSAFEPATH may exclude the script directory; make the sibling module importable.
sys.path.insert(0, str(Path(__file__).resolve().parent))

import scratch_layout as layout

JOB = "synthetic-job-0001"
TRIALS = 8
PUBLISH_CYCLES = 200
PAYLOAD_BYTES = 32 * 1024


def check_concurrent_dirs(parent):
    records, errors = [], queue.Queue()
    barrier = threading.Barrier(TRIALS)

    def worker(i):
        attempt = f"attempt-{i:02d}"
        try:
            workdir = layout.allocate(parent, JOB, attempt)
            mode = stat.S_IMODE(workdir.stat().st_mode)
            barrier.wait(timeout=10)
            layout.write_json_atomic(workdir / layout.MANIFEST, {"job_id": JOB, "attempt": attempt})
            seen = layout.validate_result(workdir, JOB, attempt)
            records.append({
                "attempt": attempt,
                "dir": workdir.name,
                "dir_mode_octal": oct(mode),
                "own_manifest_accepted": layout.owns(seen, JOB, attempt),
            })
        except Exception as exc:  # diagnostic path
            errors.put(f"{i}: {exc!r}")

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(TRIALS)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=20)
    dirs = {r["dir"] for r in records}
    distinct = len(dirs) == len(records) == TRIALS
    modes = sorted({r["dir_mode_octal"] for r in records})
    accepted = all(r["own_manifest_accepted"] for r in records)
    # Each worker removed nothing; the suite removes every private directory
    # it created after the measurements are recorded.
    for r in records:
        layout.remove_attempt(Path(parent) / r["dir"], JOB, r["attempt"])
    passed = distinct and modes == ["0o700"] and accepted and errors.empty()
    return passed, {
        "trials": TRIALS,
        "distinct_directories": distinct,
        "observed_distinct": len(dirs),
        "dir_modes": modes,
        "own_manifests_accepted": sum(r["own_manifest_accepted"] for r in records),
        "errors": list(errors.queue),
        "records": sorted(records, key=lambda r: r["attempt"]),
    }


def check_ownership_predicate(parent):
    workdir = layout.allocate(parent, JOB, "attempt-20")
    layout.write_json_atomic(workdir / layout.MANIFEST, {"job_id": JOB, "attempt": "attempt-20"})
    own = layout.owns(layout.read_json(workdir / layout.MANIFEST), JOB, "attempt-20")
    foreign_attempt = layout.owns(layout.read_json(workdir / layout.MANIFEST), JOB, "attempt-99")
    foreign_job = layout.owns(layout.read_json(workdir / layout.MANIFEST), "synthetic-job-9999", "attempt-20")
    missing = layout.owns({"job_id": JOB}, JOB, "attempt-20")
    rejected = 0
    for job, attempt in ((JOB, "attempt-99"), ("synthetic-job-9999", "attempt-20")):
        try:
            layout.validate_result(workdir, job, attempt)
        except layout.OwnershipError:
            rejected += 1
    passed = own and not foreign_attempt and not foreign_job and not missing and rejected == 2
    layout.remove_attempt(workdir, JOB, "attempt-20")
    return passed, {
        "own_accepted": own,
        "foreign_attempt_accepted": foreign_attempt,
        "foreign_job_accepted": foreign_job,
        "missing_field_accepted": missing,
        "validator_rejections": rejected,
    }


def check_cleanup_preserves_peers(parent):
    attempts = ["attempt-30", "attempt-31", "attempt-32"]
    dirs = {a: layout.allocate(parent, JOB, a) for a in attempts}
    for a, d in dirs.items():
        layout.write_json_atomic(d / layout.MANIFEST, {"job_id": JOB, "attempt": a})
    layout.remove_attempt(dirs["attempt-31"], JOB, "attempt-31")
    own_gone = not dirs["attempt-31"].exists()
    peers_intact = all(
        dirs[a].is_dir()
        and layout.validate_result(dirs[a], JOB, a)["attempt"] == a
        for a in ("attempt-30", "attempt-32")
    )
    blocked = 0
    for a in ("attempt-30", "attempt-32"):
        try:
            layout.remove_attempt(dirs[a], JOB, "attempt-31")
        except layout.OwnershipError:
            blocked += 1
    # A mismatched removal must not have deleted anything.
    still_there = all(dirs[a].is_dir() for a in ("attempt-30", "attempt-32"))
    for a in ("attempt-30", "attempt-32"):
        layout.remove_attempt(dirs[a], JOB, a)
    passed = own_gone and peers_intact and blocked == 2 and still_there
    return passed, {
        "attempts_created": len(attempts),
        "own_directory_removed": own_gone,
        "peer_directories_intact": peers_intact,
        "mismatched_removals_blocked": blocked,
        "peers_survived_mismatch": still_there,
    }


def check_publish_by_rename(parent):
    workdir = layout.allocate(parent, JOB, "attempt-40")
    final = workdir / layout.MANIFEST
    staged = workdir / (layout.MANIFEST + ".staged")
    layout.write_json_atomic(final, {"cycle": 0, "payload": "x" * PAYLOAD_BYTES})
    stop = threading.Event()
    seen = {"reads": 0, "partial": 0, "cycles": set(), "errors": []}

    def reader():
        while not stop.is_set():
            try:
                record = layout.read_json(final)
                seen["reads"] += 1
                seen["cycles"].add(record.get("cycle"))
                payload = record.get("payload")
                if not isinstance(payload, str) or len(payload) != PAYLOAD_BYTES:
                    seen["partial"] += 1
            except FileNotFoundError:
                seen["errors"].append("absent")
            except (ValueError, OSError) as exc:
                seen["partial"] += 1
                seen["errors"].append(repr(exc))

    thread = threading.Thread(target=reader)
    thread.start()
    for cycle in range(1, PUBLISH_CYCLES + 1):
        staged.write_text(json.dumps({"cycle": cycle, "payload": str(cycle % 10) * PAYLOAD_BYTES}), encoding="utf-8")
        layout.publish(staged, final)
    stop.set()
    thread.join(timeout=10)
    final_record = layout.read_json(final)
    passed = (
        seen["partial"] == 0
        and not seen["errors"]
        and seen["reads"] > 0
        and final_record.get("cycle") == PUBLISH_CYCLES
    )
    layout.remove_attempt(workdir, JOB, "attempt-40")
    return passed, {
        "publish_cycles": PUBLISH_CYCLES,
        "payload_bytes": PAYLOAD_BYTES,
        "reader_samples": seen["reads"],
        "distinct_cycles_observed": len(seen["cycles"]),
        "partial_or_malformed_reads": seen["partial"],
        "absent_reads": seen["errors"],
        "final_cycle": final_record.get("cycle"),
    }


def check_reclaim_refuses_unproven(parent):
    job, attempt = JOB, "attempt-50"
    no_marker = Path(tempfile.mkdtemp(prefix=f"{attempt}-", dir=parent))
    foreign = layout.allocate(parent, JOB, attempt)
    layout.write_json_atomic(foreign / layout.OWNER, {"job_id": JOB, "attempt": "attempt-59"})
    fresh = layout.allocate(parent, JOB, attempt)
    stale = layout.allocate(parent, JOB, attempt)
    old = time.time() - 7200
    os.utime(stale, (old, old))
    statuses = layout.reclaim_stale(parent, job, attempt, older_than_s=3600)
    passed = (
        statuses.count("refused:no-marker") == 1
        and statuses.count("refused:mismatch") == 1
        and statuses.count("refused:fresh") == 1
        and statuses.count("removed") == 1
        and no_marker.is_dir()
        and foreign.is_dir()
        and fresh.is_dir()
        and not stale.exists()
    )
    layout.remove_attempt(fresh, job, attempt)
    layout.remove_attempt(foreign, job, "attempt-59")
    for child in no_marker.iterdir():
        child.unlink()
    no_marker.rmdir()
    return passed, {"statuses": statuses, "eligible_removed": not stale.exists()}


def check_name_carries_no_authority(parent):
    workdir = layout.allocate(parent, JOB, "attempt-60")
    layout.write_json_atomic(workdir / layout.MANIFEST, {"job_id": JOB, "attempt": "attempt-61"})
    rejected = False
    try:
        layout.validate_result(workdir, JOB, "attempt-60")
    except layout.OwnershipError:
        rejected = True
    layout.remove_attempt(workdir, JOB, "attempt-60")
    return rejected, {"directory_name": workdir.name, "manifest_attempt": "attempt-61",
                      "name_used_for_ownership": False, "rejected": rejected}


def main():
    started = time.monotonic()
    parent = Path(tempfile.mkdtemp(prefix="scratch-suite-"))
    checks = []

    def run(name, fn):
        passed, detail = fn(parent)
        checks.append({"name": name, "passed": bool(passed), "detail": detail})

    run("concurrent_attempts_get_distinct_private_dirs", check_concurrent_dirs)
    run("ownership_predicate_accepts_own_rejects_foreign", check_ownership_predicate)
    run("cleanup_preserves_peer_directories", check_cleanup_preserves_peers)
    run("publish_by_rename_never_exposes_partial_result", check_publish_by_rename)
    run("reclaim_refuses_unproven_ownership", check_reclaim_refuses_unproven)
    run("directory_name_carries_no_ownership_authority", check_name_carries_no_authority)

    result = {
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "python": sys.version.split()[0],
        "platform": sys.platform,
        "os_release": f"{platform.system()} {platform.release()} {platform.machine()}",
        "suite": "agent-scratch-dir-collision-2026",
        "checks": checks,
        "passed": sum(c["passed"] for c in checks),
        "total": len(checks),
        "elapsed_seconds": round(time.monotonic() - started, 3),
        "limits": [
            "single host and local filesystem",
            "threads in one process, not separate processes or hosts",
            "no hostile same-UID process, network filesystem or crash injection",
            "synthetic manifests and payloads only",
        ],
    }
    leftovers = [p.name for p in parent.iterdir()]
    result["leftover_dirs"] = leftovers
    if leftovers:
        result["passed"] = -1
    parent.rmdir()
    print(json.dumps(result, indent=2))
    return 0 if result["passed"] == result["total"] and not leftovers else 1


if __name__ == "__main__":
    raise SystemExit(main())
