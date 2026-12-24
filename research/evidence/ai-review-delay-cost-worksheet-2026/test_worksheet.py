#!/usr/bin/env python3
"""Local checks for ai-review-delay-cost-worksheet-2026.

Run from the repository root or from this directory:

    python3 test_worksheet.py

It performs four checks, all offline:

1. determinism - regenerating the fixture reproduces pr_ledger.csv and
   worksheet_results.json byte for byte;
2. window - every merge lies inside the declared 84-day window, and the
   window closes before the article's publication date;
3. the article's own inline snippet, run with NO third argument on a
   gh-shaped JSON built from the published ledger, prints the published
   per-month figure (140.2) and not the r0 defect value (1,228.3);
4. worksheet.py, the standalone reader script, agrees with the snippet.

Check 3 exists because the r0 draft's snippet defaulted to
max(createdAt) -> max(mergedAt), which on this ledger spanned 10 days and
overstated open-PR-days per month by about 8.8x. That regression must not
come back.
"""
import csv
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
SLUG = "ai-review-delay-cost-worksheet-2026"
ARTICLE = os.path.join(ROOT, "content", "posts", f"{SLUG}.md")
LEDGER = os.path.join(HERE, "pr_ledger.csv")
SUMMARY = os.path.join(HERE, "worksheet_results.json")
GEN = os.path.join(HERE, "gen_worksheet.py")
WORKSHEET = os.path.join(HERE, "worksheet.py")

failures = []


def sha256(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def check(name, ok, detail=""):
    print(("PASS  " if ok else "FAIL  ") + name + (("  " + detail) if detail else ""))
    if not ok:
        failures.append(name)


def gh_shaped_json(tmpdir):
    """Build the shape `gh pr list --json ...` emits, from the ledger."""
    out = []
    with open(LEDGER, newline="") as f:
        for row in csv.DictReader(f):
            reviews = [{"state": "COMMENTED", "submittedAt": row["first_review_at"]}]
            for extra in range(int(row["review_rounds"]) - 1):
                reviews.append({"state": "COMMENTED", "submittedAt": row["merged_at"]})
            out.append({
                "number": int(row["number"]),
                "createdAt": row["opened_at"].replace("+00:00", "Z"),
                "mergedAt": row["merged_at"].replace("+00:00", "Z"),
                "reviews": reviews,
                "additions": int(row["changed_lines"]),
                "deletions": 0,
            })
    path = os.path.join(tmpdir, "prs.json")
    with open(path, "w") as f:
        json.dump(out, f)
    return path


def extract_python_snippet():
    with open(ARTICLE) as f:
        text = f.read()
    m = re.search(r"```python\n(.*?)```", text, re.S)
    if not m:
        return None
    return m.group(1)


def run(script_path, args, tmpdir):
    p = subprocess.run([sys.executable, script_path] + args,
                       cwd=tmpdir, capture_output=True, text=True)
    return p.returncode, p.stdout + p.stderr


def main():
    summary = json.load(open(SUMMARY))

    # 1. determinism
    t1 = tempfile.mkdtemp(prefix="ws1-")
    subprocess.run([sys.executable, GEN, t1], check=True,
                   capture_output=True, text=True, cwd=t1)
    check("gen_worksheet.py reproduces pr_ledger.csv byte for byte",
          sha256(os.path.join(t1, "pr_ledger.csv")) == sha256(LEDGER))
    check("gen_worksheet.py reproduces worksheet_results.json byte for byte",
          sha256(os.path.join(t1, "worksheet_results.json")) == sha256(SUMMARY))
    check("generator hash in worksheet_results.json matches the file on disk",
          summary["generator_sha256"] == sha256(GEN),
          summary["generator_sha256"])

    # 2. window and dates
    rows = list(csv.DictReader(open(LEDGER, newline="")))
    win_start = datetime.fromisoformat(summary["window_start"])
    win_end = datetime.fromisoformat(summary["window_end"])
    opens = [datetime.fromisoformat(r["opened_at"]) for r in rows]
    merges = [datetime.fromisoformat(r["merged_at"]) for r in rows]
    pub = datetime.fromisoformat("2026-12-24T01:26:00+00:00")
    check("every merge lies inside the declared window",
          all(win_start <= m <= win_end for m in merges),
          f"last merge {max(merges).isoformat()}")
    check("declared window closes before the publication instant",
          win_end < pub, f"{win_end.isoformat()} < {pub.isoformat()}")
    check("every open lies inside the declared window",
          all(win_start <= o <= win_end for o in opens))
    span = (max(merges) - min(opens)).total_seconds() / 86400
    check("observed span recorded honestly", abs(span - summary["obs_span_days"]) < 0.01,
          f"{span:.2f} d vs {summary['obs_span_days']} d")
    check("declared arrival spread is close to the full window",
          (max(opens) - min(opens)).total_seconds() / 86400 > 0.95 * summary["window_days_declared"],
          f"{(max(opens) - min(opens)).total_seconds() / 86400:.1f} d of "
          f"{summary['window_days_declared']} d")

    # 3. the article's own snippet, default path
    snippet = extract_python_snippet()
    check("article contains a python snippet", snippet is not None)
    if snippet:
        t2 = tempfile.mkdtemp(prefix="ws2-")
        prs = gh_shaped_json(t2)
        snip = os.path.join(t2, "snippet.py")
        with open(snip, "w") as f:
            f.write(snippet)
        rc, out = run(snip, [prs], t2)
        print("--- article snippet, no third argument ---")
        print(out.strip())
        m = re.search(r"per month: ([0-9.]+)", out)
        per_month = float(m.group(1)) if m else float("nan")
        check("snippet exits cleanly", rc == 0, f"rc={rc}")
        check("snippet default per-month figure matches the published value",
              abs(per_month - summary["open_pr_days_per_30d_month"]) < 0.2,
              f"{per_month} vs {summary['open_pr_days_per_30d_month']}")
        check("snippet does not reproduce the r0 max(createdAt) defect",
              abs(per_month - 1228.3) > 1.0, f"printed {per_month}")
        m = re.search(r"median ([0-9.]+)", out)
        check("snippet median days-to-first-review matches the summary",
              m and abs(float(m.group(1)) - summary["median_days_to_first_review"]) < 0.02,
              m.group(1) if m else "missing")
        check("snippet prints the bucket split (the fourth-to-third step claim)",
              out.count("open-PR-days") >= 5, "expected one line per bucket")
        m = re.findall(r"\$\s*([0-9][0-9,]*\.?[0-9]*)/month", out)
        costs = [float(x.replace(",", "")) for x in m]
        check("snippet prints three cost arms",
              len(costs) == 3 and abs(costs[1] - summary["monthly_cost_of_waiting_usd"]["15"]) < 3,
              str(costs))

        # override argument still works
        rc3, out3 = run(snip, [prs, "75", "2.754"], t2)
        check("snippet accepts an explicit divisor override", rc3 == 0)

        # 4. standalone reader script agrees
        rc4, out4 = run(WORKSHEET, [prs], t2)
        print("--- worksheet.py, default ---")
        print(out4.strip())
        m = re.search(r"per month: ([0-9.]+)", out4)
        check("worksheet.py agrees with the snippet",
              rc4 == 0 and m and abs(float(m.group(1)) - per_month) < 0.2,
              m.group(1) if m else f"rc={rc4}")

    print()
    if failures:
        print(f"{len(failures)} FAILED: {failures}")
        return 1
    print("all checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
