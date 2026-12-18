#!/usr/bin/env python3
"""Env-side precision probe (correction round, 2026-12-17).

The graded arm B stepped 126976 -> 131072 bytes, so it pinned only that the
envp ceiling is somewhere in that gap. This probe pins the exact value-side
ceiling for two environment names and records the argv control with the same
child, so the NAME=VALUE+NUL accounting can be checked instead of inferred.

The environment is pinned to PATH plus the single payload variable, so the
total argv+envp block (< 2 MiB here) never interferes with the per-string
measurement.

Writes env_precision.jsonl (one JSON object per line) and prints a summary.
"""
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
CHILD = os.path.join(HERE, "child.py")
PY = sys.executable
PATH_ENV = "/usr/bin:/bin"
LIMIT = 131072  # PAGE_SIZE(4096) * 32 == MAX_ARG_STRLEN


def env_case(name: str, value_len: int) -> dict:
    env = {"PATH": PATH_ENV, name: "x" * value_len}
    started = time.perf_counter()
    row = {
        "mode": "env",
        "name": name,
        "name_len": len(name.encode()),
        "declared_bytes": value_len,
        "accounting_ceiling": LIMIT - len(name.encode()) - 2,
    }
    try:
        proc = subprocess.run(
            [PY, CHILD, "-", "env", name], env=env, capture_output=True, text=True
        )
        row["elapsed_ms"] = round((time.perf_counter() - started) * 1000, 1)
        row["exit_status"] = proc.returncode
        row["stderr"] = proc.stderr.strip()[:200]
        if proc.returncode == 0:
            observed = json.loads(proc.stdout)
            row["exec"] = "ok"
            row["child_received_bytes"] = observed["received_bytes"]
            row["child_sha12"] = observed["sha256_12"]
        else:
            row["exec"] = "child-error"
    except OSError as exc:
        row["elapsed_ms"] = round((time.perf_counter() - started) * 1000, 1)
        row["exec"] = "failed"
        row["exception"] = type(exc).__name__
        row["errno"] = exc.errno
        row["strerror"] = exc.strerror
        row["message"] = str(exc)
    return row


def argv_case(value_len: int) -> dict:
    started = time.perf_counter()
    row = {"mode": "argv", "declared_bytes": value_len, "accounting_ceiling": LIMIT - 1}
    try:
        proc = subprocess.run(
            [PY, CHILD, "x" * value_len, "argv"],
            env={"PATH": PATH_ENV},
            capture_output=True,
            text=True,
        )
        row["elapsed_ms"] = round((time.perf_counter() - started) * 1000, 1)
        row["exit_status"] = proc.returncode
        row["stderr"] = proc.stderr.strip()[:200]
        observed = json.loads(proc.stdout)
        row["exec"] = "ok"
        row["child_received_bytes"] = observed["received_bytes"]
        row["child_sha12"] = observed["sha256_12"]
    except OSError as exc:
        row["elapsed_ms"] = round((time.perf_counter() - started) * 1000, 1)
        row["exec"] = "failed"
        row["exception"] = type(exc).__name__
        row["errno"] = exc.errno
        row["strerror"] = exc.strerror
        row["message"] = str(exc)
    return row


def main() -> int:
    rows = []
    # 13-byte name: ceiling 131072 - 13 - 2 = 131057
    for length in (131050, 131055, 131056, 131057, 131058, 131059, 131060):
        rows.append(env_case("ROCKB_PAYLOAD", length))
    # 1-byte name: ceiling 131072 - 1 - 2 = 131069
    for length in (131067, 131068, 131069, 131070, 131071):
        rows.append(env_case("X", length))
    # argv control with the same child: ceiling 131072 - 1 (NUL) = 131071
    for length in (131070, 131071, 131072):
        rows.append(argv_case(length))

    out = os.path.join(HERE, "env_precision.jsonl")
    with open(out, "w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, sort_keys=True) + "\n")

    for row in rows:
        print(
            f"{row['mode']:4} name={row.get('name', '-'):13} "
            f"value={row['declared_bytes']:6} "
            f"ceiling={row['accounting_ceiling']:6} "
            f"{row['exec']:5} errno={row.get('errno', '-')} "
            f"received={row.get('child_received_bytes', '-')}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
