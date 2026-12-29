#!/usr/bin/env python3
"""Run a synthetic four-way unittest matrix; no network or third-party packages."""
import argparse
import hashlib
import json
import platform
import unittest
from datetime import datetime, timezone
from pathlib import Path

CARD_SHA256 = "6a530f36a096c6f5ee00379c28be982f9eb8490c679ee142cb680f0e15a17160"


def base_code(subtotal):
    return subtotal > 50


def boundary_fix(subtotal):
    return subtotal >= 50


def raised_threshold(subtotal):
    return subtotal >= 60


# None encodes a bool-type-only assertion, not an expected value.
BASE_TESTS = {49: False, 51: True, 59: True, 61: True}
FIX_TESTS = {**BASE_TESTS, 50: True}
WEAK_TESTS = {**BASE_TESTS, 51: None, 59: False}
CHANGE_TESTS = {49: False, 50: False, 51: False, 59: False, 60: True, 61: True}

# Policy key for proposed code. Only the approved-change case gets the new rule.
CASES = {
    "unchanged_control": (base_code, BASE_TESTS, "base_policy"),
    "boundary_fix": (boundary_fix, FIX_TESTS, "base_policy"),
    "masked_regression": (raised_threshold, WEAK_TESTS, "base_policy"),
    "authorized_change": (raised_threshold, CHANGE_TESTS, "approved_change"),
}


class ShippingCheck(unittest.TestCase):
    def __init__(self, code, subtotal, expected):
        super().__init__("runTest")
        self.code, self.subtotal, self.expected = code, subtotal, expected
        self.actual = None

    def runTest(self):
        self.actual = self.code(self.subtotal)
        if self.expected is None:
            self.assertIsInstance(self.actual, bool)
        else:
            self.assertIs(self.actual, self.expected)


def run_suite(code, expectations):
    checks = [ShippingCheck(code, amount, expected)
              for amount, expected in sorted(expectations.items())]
    result = unittest.TestResult()
    unittest.TestSuite(checks).run(result)
    if (result.errors or result.skipped or result.expectedFailures
            or result.unexpectedSuccesses or result.testsRun != len(expectations)
            or result.testsRun == 0):
        raise RuntimeError("Incomparable unittest cell: " + repr(result))
    failed = {check.subtotal for check, _ in result.failures}
    return {
        "status": "PASS" if result.wasSuccessful() else "FAIL",
        "tests_run": result.testsRun,
        "failures": sorted(failed),
        "checks": [
            {"usd": c.subtotal, "assertion": "bool_type" if c.expected is None else "identity",
             "expected": c.expected, "actual": c.actual, "passed": c.subtotal not in failed}
            for c in checks
        ],
    }


def compare_policy(code, card, key):
    rows = [{"usd": row["subtotal_usd"], "expected": row[key],
             "actual": code(row["subtotal_usd"])} for row in card["expected_rows"]]
    return {"policy": key, "rows": rows, "mismatches": [r for r in rows
            if r["expected"] is not r["actual"]]}


def expectation_changes(proposed, card, key):
    expected_by_amount = {r["subtotal_usd"]: r[key] for r in card["expected_rows"]}
    changes = []
    for amount in sorted(BASE_TESTS.keys() | proposed.keys()):
        before, after = BASE_TESTS.get(amount, "absent"), proposed.get(amount, "absent")
        if before is after:
            continue
        changes.append({"usd": amount, "base": before, "proposed": after,
                        "rule_expected": expected_by_amount[amount],
                        "review": ("type_only" if after is None else
                                   "removed" if after == "absent" else
                                   "rule_aligned" if after is expected_by_amount[amount] else
                                   "contradicts_rule")})
    return changes


def measure(card):
    results = []
    for name, (new_code, new_tests, rule_key) in CASES.items():
        cells = {f"{code_version}_code__{test_version}_tests": run_suite(code, suite)
                 for code_version, code in (("base", base_code), ("proposed", new_code))
                 for test_version, suite in (("base", BASE_TESTS), ("proposed", new_tests))}
        results.append({"case": name, "cells": cells,
                        "base_rule_audit": compare_policy(base_code, card, "base_policy"),
                        "proposed_rule_audit": compare_policy(new_code, card, rule_key),
                        "proposed_against_old_rule": compare_policy(new_code, card, "base_policy"),
                        "expectations_needing_manual_review": expectation_changes(new_tests, card, rule_key)})
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--label", default="rerun", help="Record a run label; does not change tests")
    args = parser.parse_args()
    started = datetime.now(timezone.utc)
    raw = Path(__file__).with_name("rule-card.json").read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if digest != CARD_SHA256:
        raise SystemExit("Rule card differs from frozen version")
    cases = measure(json.loads(raw))
    print(json.dumps({"label": args.label, "started_at_utc": started.isoformat(),
                      "finished_at_utc": datetime.now(timezone.utc).isoformat(),
                      "python": platform.python_version(), "runtime": platform.python_implementation(),
                      "rule_card_sha256": digest, "cases": cases}, indent=2))


if __name__ == "__main__":
    main()
