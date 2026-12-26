#!/usr/bin/env python3
"""Recompute every aggregate this article cites from the two recorded fixtures.

This is not an experiment. It reads the two published ledgers byte-for-byte
(pinned SHA-256 below), re-aggregates the cells the article quotes, asserts
each quoted number, and prints a deterministic JSON report on stdout.

    python3 research/evidence/multi-agent-coding-workflow-2026/recompute_recovery.py --root .

Exit status is 0 only when the input hashes match and every quoted cell agrees.
Output is deterministic: no timestamps, sorted keys. Two runs on the same
inputs produce byte-identical bytes, so recomputed.json can be hash-pinned.

Scope: loopback fixtures only. No vendor endpoint, load balancer, multi-region
retry path or monetary cost is represented here.
"""
import argparse
import csv
import hashlib
import json
import sys
from pathlib import Path

RETRY_CSV = "research/evidence/agent-tool-retry-duplicate-side-effects-2026/ledger.csv"
RESTART_CSV = "research/evidence/agent-crash-restart-step-replay-2026/matrix.csv"

# Hashes of the input records as published with the two linked experiments.
EXPECTED_INPUTS = {
    RETRY_CSV: "9c0ce280f00d69cdc80f088af36653e28c66b93efa00e6697492229e955c8ccd",
    RESTART_CSV: "03fb9258eb1ce94f310a7aab6f4870c4b4f4aabe8e48d6924194029f21f25c9c",
}

# Every number the article states, as (check id, expected value, actual value).
def build_checks(retry, restart):
    def r(policy, mode, field):
        return retry[f"{policy}|{mode}"][field]

    def m(policy, kill, field):
        return restart[f"{policy}|{kill}"][field]

    checks = [
        ("retry_rows", 650, sum(x["trials"] for x in retry.values())),
        ("restart_rows", 84, sum(x["trials"] for x in restart.values())),
        # Repeated side effect on retry: post-commit stall, blind fresh key.
        ("retry_blind_postcommit_duplicate", 50, r("a_blind_new_key", "timeout_after", "duplicate_trials")),
        ("retry_blind_postcommit_effects", 100, r("a_blind_new_key", "timeout_after", "effects_committed")),
        ("retry_blind_postcommit_trials", 50, r("a_blind_new_key", "timeout_after", "trials")),
        # Pre-commit stall: the request never reached execution.
        ("retry_blind_precommit_duplicate", 0, r("a_blind_new_key", "timeout_before", "duplicate_trials")),
        ("retry_blind_precommit_effects", 0, r("a_blind_new_key", "timeout_before", "effects_committed")),
        ("retry_blind_precommit_trials", 50, r("a_blind_new_key", "timeout_before", "trials")),
        # Persisted-key policies after the commit.
        ("retry_reuse_postcommit_duplicate", 0, r("b_reuse_key", "timeout_after", "duplicate_trials")),
        ("retry_arghash_postcommit_duplicate", 0, r("c_arg_hash_dedupe", "timeout_after", "duplicate_trials")),
        # No-retry control: zero duplicates, effect still committed, one attempt.
        ("retry_noretry_duplicate", 0, r("d_no_retry", "timeout_after", "duplicate_trials")),
        ("retry_noretry_effects", 50, r("d_no_retry", "timeout_after", "effects_committed")),
        ("retry_noretry_attempts", 1, r("d_no_retry", "timeout_after", "attempts")),
        # Context cost is reported in characters.
        ("retry_prompt_chars_first_attempt", 1920, r("a_blind_new_key", "none", "prompt_chars_resent")),
        ("retry_prompt_chars_one_retry", 5640, r("a_blind_new_key", "timeout_after", "prompt_chars_resent")),
        # Step replay after restart: done-first and no-journal duplicate at both kill points.
        ("restart_done_first_k1_duplicate", 5, m("done_first", "K1_precommit", "duplicate_trials")),
        ("restart_done_first_k1_trials", 5, m("done_first", "K1_precommit", "trials")),
        ("restart_done_first_k2_duplicate", 5, m("done_first", "K2_after_commit", "duplicate_trials")),
        ("restart_done_first_k2_trials", 5, m("done_first", "K2_after_commit", "trials")),
        ("restart_no_journal_k1_duplicate", 5, m("no_journal", "K1_precommit", "duplicate_trials")),
        ("restart_no_journal_k2_duplicate", 5, m("no_journal", "K2_after_commit", "duplicate_trials")),
        # Persisted-and-reused key, or intent-then-reconcile: no duplicate.
        ("restart_intent_first_k1_duplicate", 0, m("intent_first", "K1_precommit", "duplicate_trials")),
        ("restart_intent_first_k2_duplicate", 0, m("intent_first", "K2_after_commit", "duplicate_trials")),
        ("restart_reconcile_k1_duplicate", 0, m("intent_reconcile", "K1_precommit", "duplicate_trials")),
        ("restart_reconcile_k2_duplicate", 0, m("intent_reconcile", "K2_after_commit", "duplicate_trials")),
        ("restart_reconcile_k2_trials", 5, m("intent_reconcile", "K2_after_commit", "trials")),
        # Read-back cut requests from 4 to 3 per trial without changing duplicates.
        ("restart_reconcile_k1_posts_per_trial", 3, m("intent_reconcile", "K1_precommit", "posts_per_trial")),
        ("restart_other_policies_posts_per_trial", 4, m("intent_first", "K1_precommit", "posts_per_trial")),
    ]
    return [{"id": cid, "expected": exp, "actual": act, "pass": exp == act} for cid, exp, act in checks]


def load_csv(path):
    with path.open(newline="") as handle:
        return list(csv.DictReader(handle))


def group(rows, keys, spec):
    out = {}
    for row in rows:
        key = "|".join(row[k] for k in keys)
        cell = out.setdefault(key, {f: 0 for f in spec["sum"]})
        for field in spec["sum"]:
            cell[field] += int(row[field])
        cell.setdefault("trials", 0)
        cell["trials"] += 1
        for field in spec.get("unique", []):
            cell.setdefault(field + "_values", set()).add(row[field])
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("."))
    parser.add_argument("--out", type=Path, help="write the report here instead of stdout only")
    args = parser.parse_args()
    root = args.root.resolve()

    inputs, raw = [], {}
    for rel, expected in EXPECTED_INPUTS.items():
        data = (root / rel).read_bytes()
        actual = hashlib.sha256(data).hexdigest()
        if actual != expected:
            print(json.dumps({"status": "fail", "error": f"input hash mismatch: {rel}", "expected": expected, "actual": actual}))
            return 1
        inputs.append({"path": rel, "sha256": actual, "bytes": len(data)})
        raw[rel] = load_csv(root / rel)

    retry_rows = raw[RETRY_CSV]
    restart_rows = raw[RESTART_CSV]
    for entry in inputs:
        entry["rows"] = len(raw[entry["path"]])

    retry = group(retry_rows, ["policy", "fault_mode"],
                  {"sum": ["effects_committed", "duplicate_detected", "attempts", "prompt_chars_resent"]})
    for cell in retry.values():
        # duplicate_detected is per-trial 0/1; attempts and chars are constant per cell here.
        cell["duplicate_trials"] = cell.pop("duplicate_detected")
        cell["attempts"] = round(cell["attempts"] / cell["trials"], 2)
        cell["prompt_chars_resent"] = round(cell["prompt_chars_resent"] / cell["trials"])

    restart = group(restart_rows, ["policy", "kill_point"],
                    {"sum": ["duplicate_effects", "posts_issued", "lost_steps"], "unique": ["effects_rows"]})
    for cell in restart.values():
        cell["duplicate_trials"] = cell.pop("duplicate_effects")
        cell["posts_per_trial"] = round(cell["posts_issued"] / cell["trials"], 2)
        rows_seen = cell.pop("effects_rows_values")
        cell["effects_rows"] = int(rows_seen.pop()) if len(rows_seen) == 1 else sorted(int(x) for x in rows_seen)
        cell["lost_steps"] = cell["lost_steps"]

    checks = build_checks(retry, restart)
    report = {
        "schema": "rockb-recompute-v1",
        "slug": "multi-agent-coding-workflow-2026",
        "purpose": "Recompute the aggregates quoted by the article from two recorded first-party fixtures. Not a new experiment.",
        "inputs": inputs,
        "retry_cells": dict(sorted(retry.items())),
        "restart_cells": dict(sorted(restart.items())),
        "checks": checks,
        "checks_failed": [c["id"] for c in checks if not c["pass"]],
        "limits": [
            "Single host, loopback, SQLite, one client process; no vendor endpoint is characterised.",
            "Every kill in the restart matrix landed on step 1, so K1 and K2 realise one post-commit ordering and no in-flight pre-commit kill was observed.",
            "Concurrent multi-worker resume, key expiry, key-store loss, non-idempotent servers, truncated journals and a kill during the resume path were not tested.",
            "Context cost is characters, not billed tokens; no monetary cost is asserted.",
        ],
    }
    payload = json.dumps(report, indent=2, sort_keys=True) + "\n"
    if args.out:
        args.out.write_text(payload)
    print(payload, end="")
    return 0 if not report["checks_failed"] else 1


if __name__ == "__main__":
    sys.exit(main())
