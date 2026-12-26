#!/usr/bin/env python3
"""Verify the fixture: every patch applies as one hunk, compiles, and flips
exactly the behaviour its class claims.

For each defect the base tree is copied to a scratch directory, the single
patch is applied with `patch -p1`, and all twenty probes are run in a fresh
interpreter. The base tree must pass all twenty; the patched tree must fail its
own probe (and the run records how many others also fail, which is honest
about overlap between classes).

    python3 verify.py            # writes verification.json

Scratch space comes from TMPDIR; nothing outside this directory is touched.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BASE = ROOT / "base"
RUNNER = r"""
import json, sys
from probes import PROBES
out = {}
for key, fn in PROBES.items():
    try:
        out[key] = bool(fn())
    except Exception as exc:  # a probe that raises is a failed probe
        out[key] = False
        out[key + "_error"] = type(exc).__name__ + ": " + str(exc)[:120]
print(json.dumps(out))
"""


def run_probes(tree):
    runner = tree / "_run_probes.py"
    runner.write_text(RUNNER)
    env = dict(os.environ, PYTHONPATH=str(tree / "src") + os.pathsep + str(tree),
               PYTHONDONTWRITEBYTECODE="1")
    proc = subprocess.run([sys.executable, str(runner)], cwd=str(tree), env=env,
                          capture_output=True, text=True, timeout=120)
    if proc.returncode != 0:
        raise SystemExit("probe runner failed: " + proc.stderr[-800:])
    return json.loads(proc.stdout.strip().splitlines()[-1])


def copy_base(dest):
    shutil.copytree(BASE, dest)


def main():
    manifest = json.loads((ROOT / "manifest.json").read_text())
    defects = manifest["defects"]
    scratch = Path(tempfile.mkdtemp(prefix="fixture-verify-", dir=os.environ.get("TMPDIR")))
    results = {"checked_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
               "seed": manifest["seed"], "generator_sha256": manifest["generator_sha256"],
               "defects": len(defects), "base": {}, "patched": []}
    try:
        base_tree = scratch / "base"
        copy_base(base_tree)
        base = run_probes(base_tree)
        results["base"] = base
        if not all(v for k, v in base.items() if not k.endswith("_error")):
            raise SystemExit("base tree fails its own probes: %s" % base)

        for d in defects:
            tree = scratch / d["id"]
            copy_base(tree)
            patch_path = ROOT / d["patch"]
            diff_text = patch_path.read_text()
            hunks = sum(1 for line in diff_text.splitlines() if line.startswith("@@"))
            proc = subprocess.run(["patch", "-p1", "-s", "-i", str(patch_path)],
                                  cwd=str(tree), capture_output=True, text=True)
            if proc.returncode != 0:
                raise SystemExit("patch failed for %s: %s" % (d["id"], proc.stderr))
            probes = run_probes(tree)
            others = [k for k, v in probes.items()
                      if not k.endswith("_error") and not v and k != d["id"]]
            record = {"id": d["id"], "class": d["class"], "hunks": hunks,
                      "applied": proc.returncode == 0, "own_probe_failed": not probes[d["id"]],
                      "collateral_failures": others,
                      "diff_sha256": d["diff_sha256"],
                      "diff_sha256_recomputed": __import__("hashlib").sha256(
                          diff_text.encode()).hexdigest()}
            record["ok"] = record["hunks"] == 1 and record["own_probe_failed"]
            results["patched"].append(record)
            print("%-3s hunks=%d own_probe_failed=%s collateral=%s"
                  % (d["id"], hunks, record["own_probe_failed"], ",".join(others) or "-"))
        results["all_ok"] = all(r["ok"] for r in results["patched"])
        results["base_probes_passing"] = sum(1 for k, v in base.items()
                                             if not k.endswith("_error") and v)
        (ROOT / "verification.json").write_text(json.dumps(results, indent=2) + "\n")
        print("base probes passing: %d/20" % results["base_probes_passing"])
        print("all defects verified:", results["all_ok"])
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    return 0 if results.get("all_ok") else 1


if __name__ == "__main__":
    sys.exit(main())
