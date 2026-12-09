#!/usr/bin/env python3
"""Descriptor-baseline regression test for an agent tool wrapper.

Asserts that the wrapper shapes which close their handles return to the process's
descriptor baseline, and measures (does not assume) that a retained-PIPE registry
grows by three descriptors per call. Stdlib only; no network, no vendor call.

    python3 test_fd_baseline.py --calls 50 --out test_result.json
"""
import argparse
import gc
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from close_tool_process import BoundedRegistry, close_tool_process, fd_count  # noqa: E402

CHILD = ["true"]


def spawn():
    """Popen with all three standard streams on pipes, the leaking shape."""
    return subprocess.Popen(CHILD, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE)


def measure(calls):
    out = {"child": CHILD[0], "calls": calls, "cases": {}}
    base = fd_count()
    out["baseline_fds"] = base

    # 1. context-managed run: documented to close std fds and wait.
    for _ in range(calls):
        with spawn() as p:
            p.communicate()
    out["cases"]["popen_context_manager"] = fd_count()

    # 2. tool wrapper using the helper, unbounded registry of closed handles.
    registry = []
    for _ in range(calls):
        p = spawn()
        registry.append(close_tool_process(p))
    gc.collect()
    out["cases"]["close_tool_process_kept_objects"] = fd_count()
    registry.clear()

    # 3. bounded registry of size 4: ceiling is 4 * 3 + slack.
    bounded = BoundedRegistry(limit=4)
    peak = 0
    for _ in range(calls):
        bounded.add(spawn())
        peak = max(peak, fd_count() or 0)
    out["cases"]["bounded_registry_peak_fds"] = peak
    out["cases"]["bounded_registry_end_fds"] = fd_count()
    bounded.clear()
    gc.collect()
    out["cases"]["bounded_registry_after_clear"] = fd_count()

    # 4. leak control: retain handles and never read or close them.
    leak_n = 20
    retained = [spawn() for _ in range(leak_n)]
    with_registry = fd_count()
    gc.collect()
    out["cases"]["leak_control_with_registry"] = with_registry
    out["cases"]["leak_control_after_gc"] = fd_count()
    out["cases"]["leak_control_delta"] = with_registry - base
    out["cases"]["leak_per_call"] = round((with_registry - base) / leak_n, 3)
    for p in retained:
        close_tool_process(p)
    retained.clear()
    gc.collect()
    out["cases"]["leak_control_after_close"] = fd_count()

    # assertions
    tol = 0
    checks = {
        "context_manager_returns_to_baseline": out["cases"]["popen_context_manager"] - base <= tol,
        "helper_returns_to_baseline": out["cases"]["close_tool_process_kept_objects"] - base <= tol,
        "bounded_registry_bounded": peak - base <= 4 * 3 + 4,
        "bounded_registry_after_clear_baseline": out["cases"]["bounded_registry_after_clear"] - base <= tol,
        "leak_control_grows_3_per_call": abs(out["cases"]["leak_per_call"] - 3.0) < 0.51,
        "gc_does_not_reclaim_while_referenced": out["cases"]["leak_control_after_gc"] == with_registry,
        "leak_control_after_close_near_baseline": out["cases"]["leak_control_after_close"] - base <= 4,
    }
    out["checks"] = checks
    out["passed"] = all(checks.values())
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--calls", type=int, default=50)
    ap.add_argument("--out", default="test_result.json")
    args = ap.parse_args()
    if fd_count() is None:
        print(json.dumps({"status": "skipped", "reason": "/proc/self/fd not available"}))
        return 0
    result = measure(args.calls)
    result["recorded_at_utc"] = subprocess.check_output(
        ["date", "-u", "+%Y-%m-%dT%H:%M:%SZ"], text=True).strip()
    result["python"] = sys.version.split()[0]
    with open(args.out, "w") as fh:
        json.dump(result, fh, indent=2)
    print(json.dumps({"passed": result["passed"], "out": args.out, "cases": result["cases"]}, indent=2))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
