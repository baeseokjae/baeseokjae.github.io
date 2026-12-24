#!/usr/bin/env python3
"""Deterministic synthetic PR-ledger generator + delay-cost worksheet.

Seed is fixed and printed. Output is a CSV ledger and a JSON summary.
No real repository data is used; every timestamp is synthetic.

Window rule (v2, fixes the r0 defect): the observation window is 84 days
starting WINDOW_START and *closing* at WINDOW_END, which is before the
publication date. A drawn pull request whose merge would fall past WINDOW_END
is redrawn (rejection sampling), so every merge used in the totals lies inside
the declared window and no row is right-censored. The redraw count is printed.
The divisor everywhere is the observed span, first open -> last merge, in
30-day months; there is no separate hard-coded divisor to drift out of sync.
"""
import csv, hashlib, json, random, statistics, sys
from datetime import datetime, timedelta, timezone

SEED = 20261224
N_PRS = 120
WINDOW_DAYS = 84
START = datetime(2026, 9, 28, 9, 0, tzinfo=timezone.utc)
WINDOW_END = START + timedelta(days=WINDOW_DAYS)   # 2026-12-21T09:00:00Z
RATE_USD_PER_HOUR = 75.0
REWORK_ARMS = [0, 15, 30]

rng = random.Random(SEED)


def draw_one():
    """Draw one synthetic PR. No window filter is applied here."""
    # arrivals spread across the whole window, not a shortened sub-interval
    opened = START + timedelta(days=rng.uniform(0, WINDOW_DAYS - 0.5),
                               hours=rng.uniform(0, 9))
    # time to first human review: lognormal, median ~1.8 days
    days_to_review = rng.lognormvariate(0.0, 0.85) * 1.8
    first_review = opened + timedelta(days=days_to_review)

    # review rounds: 1..4; each extra round adds discussion time
    rounds = rng.choices([1, 2, 3, 4], weights=[45, 33, 16, 6])[0]
    tail = sum(rng.uniform(0.3, 1.4) for _ in range(rounds - 1))

    # stale-branch rebase: 12% of PRs with wait > 1 day need a second pass
    rebase = 0.0
    if days_to_review > 1.0 and rng.random() < 0.12:
        rebase = rng.uniform(0.5, 1.5)

    merged = first_review + timedelta(days=tail + rebase)
    changed = max(5, int(rng.lognormvariate(4.4, 0.7)))
    return {
        "opened_at": opened.isoformat(timespec="seconds"),
        "first_review_at": first_review.isoformat(timespec="seconds"),
        "merged_at": merged.isoformat(timespec="seconds"),
        "review_rounds": rounds,
        "changed_lines": changed,
        "rebase_pass": 1 if rebase else 0,
        "days_to_first_review": round(days_to_review, 3),
        "open_days": round((merged - opened).total_seconds() / 86400, 3),
    }


def gen():
    rows, redrawn = [], 0
    while len(rows) < N_PRS:
        r = draw_one()
        if datetime.fromisoformat(r["merged_at"]) > WINDOW_END:
            redrawn += 1          # right-censored draw: not in the window
            continue
        r["number"] = len(rows) + 1
        rows.append(r)
    return rows, redrawn


def concurrency_stats(rows):
    # sample every 6 hours up to the last merge; mean/peak open PRs
    cur, peak, samples = 0, 0, []
    last = max(datetime.fromisoformat(r["merged_at"]) for r in rows)
    spans = [(datetime.fromisoformat(r["opened_at"]),
              datetime.fromisoformat(r["merged_at"])) for r in rows]
    t = START
    while t < last:
        cur = sum(1 for a, b in spans if a <= t < b)
        samples.append(cur)
        peak = max(peak, cur)
        t += timedelta(hours=6)
    return round(statistics.mean(samples), 2), peak


def main():
    rows, redrawn = gen()
    src = open(__file__, "rb").read()
    gen_hash = hashlib.sha256(src).hexdigest()

    out = sys.argv[1] if len(sys.argv) > 1 else "."
    fieldnames = ["number", "opened_at", "first_review_at", "merged_at",
                  "review_rounds", "changed_lines", "rebase_pass",
                  "days_to_first_review", "open_days"]
    with open(f"{out}/pr_ledger.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)

    ttfr = sorted(r["days_to_first_review"] for r in rows)
    open_days_total = sum(r["open_days"] for r in rows)

    first_open = min(datetime.fromisoformat(r["opened_at"]) for r in rows)
    last_open = max(datetime.fromisoformat(r["opened_at"]) for r in rows)
    last_merge = max(datetime.fromisoformat(r["merged_at"]) for r in rows)
    span_days = (last_merge - first_open).total_seconds() / 86400
    months = span_days / 30.0

    open_pr_days_per_month = open_days_total / months
    mean_open, peak_open = concurrency_stats(rows)

    buckets = {"<0.5d": 0, "0.5-1d": 0, "1-2d": 0, "2-5d": 0, ">5d": 0}
    bucket_days = {k: 0.0 for k in buckets}
    for r in rows:
        d = r["days_to_first_review"]
        k = ("<0.5d" if d < 0.5 else "0.5-1d" if d < 1 else "1-2d" if d < 2
             else "2-5d" if d < 5 else ">5d")
        buckets[k] += 1
        bucket_days[k] += r["open_days"]

    prs_per_month = N_PRS / months

    cost = {}
    for arm in REWORK_ARMS:
        cost[arm] = round(open_pr_days_per_month * (arm / 60.0) * RATE_USD_PER_HOUR, 2)

    # Test prices. Two are vendor list prices (seats); two are constructed
    # per-PR prices used only to show how a per-PR bill behaves - the
    # $1.50 anchor is Cursor's reported average run cost in the sibling post
    # cursor-bugbot-review-2026, the $3.00 is that anchor doubled for stress.
    bots = {
        "constructed_per_pr_1_50": 1.50 * prs_per_month,
        "copilot_business_19_seat_x6": 6 * 19.0,
        "constructed_per_pr_3_00_stress": 3.00 * prs_per_month,
        "copilot_business_19_seat_x20": 20 * 19.0,
    }
    crossovers = {}
    for name, price in bots.items():
        minutes = price * 60.0 / (open_pr_days_per_month * RATE_USD_PER_HOUR)
        crossovers[name] = {
            "bot_price_usd_per_month": round(price, 2),
            "breakeven_rework_minutes_per_stale_pr_day": round(minutes, 2),
            "verdict_at_0min": "bot more expensive" if price > 0 else "tie",
            "verdict_at_15min": ("waiting more expensive"
                                 if cost[15] > price else "bot more expensive"),
            "verdict_at_30min": ("waiting more expensive"
                                 if cost[30] > price else "bot more expensive"),
            "ratio_cost30_to_bot": round(cost[30] / price, 1),
        }

    # sensitivity: double volume (open-PR-days and PRs both x2)
    doubled_opd, doubled_prs = open_pr_days_per_month * 2, prs_per_month * 2
    vol = {}
    for name, per_pr in (("constructed_per_pr_1_50", 1.50),
                         ("copilot_business_19_seat_x6", None),
                         ("copilot_business_19_seat_x20", None)):
        price = per_pr * doubled_prs if per_pr is not None else bots[name]
        vol[name] = {
            "bot_price_usd_per_month": round(price, 2),
            "breakeven_rework_minutes_per_stale_pr_day":
                round(price * 60.0 / (doubled_opd * RATE_USD_PER_HOUR), 2),
        }

    summary = {
        "generator": "gen_worksheet.py",
        "generator_sha256": gen_hash,
        "seed": SEED,
        "n_prs": N_PRS,
        "window_days_declared": WINDOW_DAYS,
        "window_start": START.isoformat(),
        "window_end": WINDOW_END.isoformat(),
        "window_rule": "arrivals drawn across the full window; a draw merging after window_end is redrawn (rejection sampling)",
        "resampled_censored_draws": redrawn,
        "obs_first_open": first_open.isoformat(),
        "obs_last_open": last_open.isoformat(),
        "obs_last_merge": last_merge.isoformat(),
        "obs_span_days": round(span_days, 2),
        "obs_span_months_30d": round(months, 3),
        "all_merges_inside_window": last_merge <= WINDOW_END,
        "first_open_at_window_start": round(
            (first_open - START).total_seconds() / 86400, 2),
        "loaded_rate_usd_per_hour": RATE_USD_PER_HOUR,
        "median_days_to_first_review": round(statistics.median(ttfr), 2),
        "mean_days_to_first_review": round(statistics.mean(ttfr), 2),
        "p90_days_to_first_review": round(ttfr[int(0.9 * len(ttfr)) - 1], 2),
        "mean_open_days": round(open_days_total / N_PRS, 2),
        "open_pr_days_total": round(open_days_total, 1),
        "open_pr_days_per_30d_month": round(open_pr_days_per_month, 1),
        "prs_per_30d_month": round(prs_per_month, 1),
        "mean_concurrent_open_prs": mean_open,
        "peak_concurrent_open_prs": peak_open,
        "rebase_pass_share": round(sum(r["rebase_pass"] for r in rows) / N_PRS, 3),
        "wait_buckets_count": buckets,
        "wait_buckets_open_pr_days": {k: round(v, 1) for k, v in bucket_days.items()},
        "monthly_cost_of_waiting_usd": cost,
        "test_prices_note": "$19 seat prices are GitHub Copilot Business list prices; the two per-PR prices are constructed (1.50 anchored to Cursor's reported average run cost, 3.00 a deliberate 2x stress), not vendor list prices.",
        "breakeven_table": crossovers,
        "flip_between_0_and_15_min": all(
            crossovers[n]["breakeven_rework_minutes_per_stale_pr_day"] < 15
            for n in bots),
        "crossover_minutes_range": [
            min(c["breakeven_rework_minutes_per_stale_pr_day"] for c in crossovers.values()),
            max(c["breakeven_rework_minutes_per_stale_pr_day"] for c in crossovers.values()),
        ],
        "volume_doubled": {
            "open_pr_days_per_30d_month": round(doubled_opd, 1),
            "prs_per_30d_month": round(doubled_prs, 1),
            "crossovers": vol,
        },
        "one_tenth_queue": {
            "open_pr_days_per_30d_month": round(open_pr_days_per_month / 10, 2),
            "breakeven_minutes_at_380": round(
                380.0 * 60.0 / ((open_pr_days_per_month / 10) * RATE_USD_PER_HOUR), 1),
        },
    }
    with open(f"{out}/worksheet_results.json", "w") as f:
        json.dump(summary, f, indent=1)
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
