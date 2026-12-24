#!/usr/bin/env python3
"""Reader-facing delay-cost worksheet: gh export -> open-PR-days -> break-even.

Input is the JSON that `gh pr list` writes:

    gh pr list --state merged --limit 500 \
      --json number,createdAt,mergedAt,reviews,additions,deletions > prs.json

Usage:

    python3 worksheet.py prs.json [loaded_rate_usd_per_hour] [months]

Standard library only, no network, no analytics product. The window divisor is
the observed span from the first `createdAt` to the last `mergedAt`, in 30-day
months, unless you pass a third argument to override it. Nothing here estimates
the rework rate: it is printed as a break-even threshold so you can compare it
with the number you believe for your own repository.
"""
import json
import statistics
import sys
from datetime import datetime

MONTH_DAYS = 30.0
BUCKETS = [("< 0.5 d", 0.0, 0.5), ("0.5-1 d", 0.5, 1.0), ("1-2 d", 1.0, 2.0),
           ("2-5 d", 2.0, 5.0), ("> 5 d", 5.0, float("inf"))]


def parse(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def load(path):
    with open(path) as f:
        raw = json.load(f)
    return [p for p in raw if p.get("mergedAt") and p.get("createdAt")]


def days_between(a, b):
    return (parse(b) - parse(a)).total_seconds() / 86400.0


def first_review(pr):
    subs = [parse(r["submittedAt"]) for r in pr.get("reviews") or []
            if r.get("submittedAt")]
    return min(subs) if subs else None


def main():
    if len(sys.argv) < 2:
        sys.exit("usage: worksheet.py prs.json [loaded_rate] [months]")
    prs = load(sys.argv[1])
    if not prs:
        sys.exit("no merged pull requests in that export")
    rate = float(sys.argv[2]) if len(sys.argv) > 2 else 75.0

    open_days = {p["number"]: days_between(p["createdAt"], p["mergedAt"]) for p in prs}
    wait = {}
    no_review = 0
    for p in prs:
        fr = first_review(p)
        if fr is None:
            no_review += 1
            continue
        wait[p["number"]] = (fr - parse(p["createdAt"])).total_seconds() / 86400.0

    first_open = min(parse(p["createdAt"]) for p in prs)
    last_merge = max(parse(p["mergedAt"]) for p in prs)
    span_days = (last_merge - first_open).total_seconds() / 86400.0
    months = float(sys.argv[3]) if len(sys.argv) > 3 else span_days / MONTH_DAYS

    opd = sum(open_days.values())
    per_month = opd / months

    # step 1
    print(f"merged PRs: {len(prs)}   wait measured on: {len(wait)}"
          f"   no review recorded: {no_review}")
    print(f"window: {first_open.date()} to {last_merge.date()}"
          f"  = {span_days:.2f} d = {months:.2f} months at {MONTH_DAYS:.0f} d/month")
    if wait:
        print(f"days to first review: median {statistics.median(wait.values()):.2f}"
              f"   mean {statistics.mean(wait.values()):.2f}")

    # step 2
    print(f"open-PR-days total: {opd:.1f}   per month: {per_month:.1f}"
          f"   merged PRs per month: {len(prs) / months:.1f}")

    # step 3
    for label, lo, hi in BUCKETS:
        n = sum(1 for v in wait.values() if lo <= v < hi)
        d = sum(open_days[k] for k, v in wait.items() if lo <= v < hi)
        share = (100.0 * d / opd) if opd else 0.0
        print(f"  {label:>7}: {n:3d} PRs   {d:6.1f} open-PR-days   {share:4.1f}% of total")

    # step 4
    print(f"cost of the wait at ${rate:,.0f}/hour loaded:")
    for m in (0, 15, 30):
        print(f"  {m:>2} min of rework per stale PR-day -> ${per_month * m / 60.0 * rate:,.0f}/month")

    # break-even: minutes of rework per stale PR-day at which waiting == a monthly price
    print("break-even rework rate for a monthly bot price P:"
          "  minutes = P * 60 / (open-PR-days per month * loaded rate)")
    for price in (65.35, 114.0, 130.70, 380.0):
        print(f"  P = ${price:>7,.2f} -> {price * 60.0 / (per_month * rate):.2f} min/stale PR-day")


if __name__ == "__main__":
    main()
