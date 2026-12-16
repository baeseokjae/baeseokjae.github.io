#!/usr/bin/env python3
"""Regenerate summary.json from the published per-trial rows.

Reads trials_natural.jsonl and trials_forced.jsonl (the two files written by
harness.py in the natural and forced passes), groups the rows by
arm|pattern|workers|journal_mode, and writes summary.json next to them.

Usage:
    python3 aggregate.py            # writes ./summary.json
    python3 aggregate.py --out x.json

No network, no third-party modules. Counts are sums over trials; the
*_mean fields are integer means rounded half away from zero, the same
convention the published summary.json used.
"""
import json
import os
import sys
from collections import OrderedDict

HERE = os.path.dirname(os.path.abspath(__file__))
INPUTS = ("trials_forced.jsonl", "trials_natural.jsonl")


def load(path):
    rows = []
    with open(path) as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            row = json.loads(line)
            if "aborted" in row:
                continue
            rows.append(row)
    return rows


def mean_count(values):
    """Mean of counts, one decimal when fractional, int when exact."""
    total = sum(values)
    value = total / len(values)
    if value == int(value):
        return int(value)
    return round(value, 1)


def mean_floor(values):
    """Wall-time mean as published: integer part of the mean."""
    return int(sum(values) / len(values))


def main():
    out_path = os.path.join(HERE, "summary.json")
    args = sys.argv[1:]
    if len(args) == 2 and args[0] == "--out":
        out_path = args[1]

    rows = []
    for name in INPUTS:
        rows.extend(load(os.path.join(HERE, name)))

    cells = {}
    for row in rows:
        key = "%s|%s|%dw|%s" % (
            row["arm"], row["pattern"], row["workers"], row["journal_mode"])
        cells.setdefault(key, []).append(row)

    def order(key):
        arm, pattern, workers, journal = key.split("|")
        return ("forced", "natural").index(arm), pattern, int(workers[0]), \
            ("DELETE", "WAL").index(journal)

    summary = OrderedDict()
    for key in sorted(cells, key=order):
        group = cells[key]
        exceptions = {}
        for row in group:
            for name, count in (row.get("exceptions") or {}).items():
                exceptions[name] = exceptions.get(name, 0) + count
        summary[key] = OrderedDict([
            ("n", len(group)),
            ("trials_with_duplicate", sum(1 for r in group if r["duplicate_executions"] > 0)),
            ("duplicate_executions_total", sum(r["duplicate_executions"] for r in group)),
            ("dup_jobs_total", sum(r["jobs_executed_twice_plus"] for r in group)),
            ("jobs_never_executed_total", sum(r["jobs_never_executed"] for r in group)),
            ("claim_attempts_mean", mean_count([r["claim_attempts"] for r in group])),
            ("claims_granted_mean", mean_count([r["claims_granted"] for r in group])),
            ("wall_ms_mean", mean_floor([r["wall_ms"] for r in group])),
            ("wall_ms_min", min(r["wall_ms"] for r in group)),
            ("wall_ms_max", max(r["wall_ms"] for r in group)),
            ("exceptions", exceptions),
            ("jobs_executed_once_total", sum(r["jobs_executed_once"] for r in group)),
            ("ledger_rows_total", sum(r["ledger_rows"] for r in group)),
            ("jobs_marked_done_total", sum(r["jobs_marked_done"] for r in group)),
            ("stuck_total", sum(r["jobs_stuck_running"] for r in group)),
            ("hung_processes_total", sum(r["worker_processes_hung"] for r in group)),
        ])

    natural_meta = {}
    meta_path = os.path.join(HERE, "trials_natural.jsonl.meta.json")
    if os.path.exists(meta_path):
        with open(meta_path) as fh:
            natural_meta = json.load(fh)

    document = OrderedDict([
        ("summary", summary),
        ("meta", natural_meta),
        ("trials", len(rows)),
        ("aborted", None),
    ])
    with open(out_path, "w") as fh:
        json.dump(document, fh, indent=1)
    print(json.dumps({"rows": len(rows), "cells": len(summary), "out": out_path}))


if __name__ == "__main__":
    main()
