# Method: ai-review-delay-cost-worksheet-2026

Status: original synthetic measurement, run 2026-12-24 (server UTC), corrected
2026-12-24 for the observation-window and default-divisor defects found in
review (see "Correction" below).

## What this is not

No real repository was measured. The ledger is generated. Every rate in the
worked example is illustrative and must be labelled hypothetical in the article.
The rework-minutes-per-stale-PR-day input is the reader's own tunable; no
prevalence claim is made about it.

## Artifacts

- gen_worksheet.py - generator + summary printer, single file, seed fixed in
  source. Does not read a reader's export.
  sha256 bb2628dbf22919f5c599a12c24dc745ff91d1044200ec33bce73d1d1b04fab1c
- worksheet.py - the reader worksheet: consumes a `gh pr list` JSON export.
  sha256 7aba53a6566f6afc1ee5a92deca00ae3f2fbe90c0bc32800a17cbbbb40844910
- pr_ledger.csv - 120 generated PRs.
  sha256 e265036ae7ebbe4fcd6cdd2a73ad6dca4fad9d4ac36ff1f04c0b5494e91e7205
- worksheet_results.json - summary printed by the generator.
  sha256 bc99e7110800e61f67a5a21c36374bc1c0e58f492112fb1702aeed21617722f7
- test_worksheet.py - offline checks: fixture determinism, window bounds, and
  the article's own inline snippet run with no third argument.

## Reproduce

    python3 gen_worksheet.py outdir
    python3 test_worksheet.py            # from the repository root

The generator prints the JSON summary and writes outdir/pr_ledger.csv.
Deterministic: same seed, same Python version, same output. The test
re-generates the fixture and compares bytes. Synthetic volume is ~35 KB total,
far below the 64 MiB fixture budget.

## Observation window (the rule that produces the totals)

The window is 84 days starting 2026-09-28T09:00Z and therefore closing at
2026-12-21T09:00Z, which is before the article's publication date. Arrivals are
drawn across the whole window. A draw whose merge would fall after the window
end is redrawn rather than truncated, so every merge used in the totals lies
inside the declared window and no row is right-censored; three draws were
replaced in this run (recorded as resampled_censored_draws). The divisor is the
observed span, first open to last merge, in 30-day months: 82.63 days =
2.754 months. There is no separately hard-coded divisor.

## Generator model (all parameters are choices, not observations)

- arrivals: uniform over the window (not business-day aware), 80.1 days of
  spread between first and last open
- days to first review: lognormal, sigma 0.85, median 1.8 days
- review rounds: 1/2/3/4 with weights 45/33/16/6; each extra round adds
  0.3-1.4 days after first review
- rebase pass: 12% of PRs waiting more than 1 day, adding 0.5-1.5 days
- changed lines: lognormal(4.4, 0.7), floored at 5

## Worksheet

1. median and distribution of days to first review
2. open-PR-days = sum over PRs of (merged_at - opened_at) in days
3. the same total split by wait bucket, and per 30-day month
4. cost of waiting = open-PR-days x rework_minutes / 60 x loaded_rate
5. break-even rework rate = bot_price x 60 / (open-PR-days x loaded_rate)

## Observed on this fixture (seed 20261224)

median 1.98 d to first review; mean 2.47; p90 5.02; mean open 3.22 d;
386.1 open-PR-days over an 82.63-day span; 140.2 per 30-day month;
43.6 merged PRs per month; mean 4.63 concurrent open PRs, peak 12.
Buckets: 11/16/36/44/13 PRs and 11.0/29.3/84.0/160.5/101.3 open-PR-days.

At $75/h loaded: 0 min -> $0; 15 min -> $2,628.47/mo; 30 min -> $5,256.93/mo.

Break-even rework minutes per stale PR-day, by monthly price:
$65.35 (constructed per-PR $1.50) -> 0.37; $114 (6 seats at $19) -> 0.65;
$130.70 (constructed per-PR $3.00, 2x stress) -> 0.75; $380 (20 seats at $19)
-> 2.17.

The two per-PR prices are constructed, not quoted: the $1.50 anchor is the
$1.00-$1.50 average run cost reported for Cursor's Bugbot in the sibling post
cursor-bugbot-review-2026, and $3.00 doubles that anchor as a stress case. The
seat prices are GitHub Copilot Business list prices.

Sign flips between the 0- and 15-minute arms for all four prices. Crossover
sits at the low end of the 0-30 minute range, which is the basis for the
scope correction recorded in the brief: the threshold is low, and the article
must argue from the threshold rather than from a claim that the decision is
balanced.

## Reader export (verified against the gh manual, source S1)

    gh pr list --state merged --limit 500 \
      --json number,createdAt,mergedAt,reviews,additions,deletions > prs.json

Known gaps: default limit is 30 and default state is open, so both must be set;
review objects do carry a submission timestamp (`submitted_at`, documented in
the REST pull request reviews reference, absent on reviews still in PENDING),
but the export has no representation of review rounds, comment-level timing or
per-file dwell, so round counts are a proxy for effort and not a duration;
open days are calendar days and include weekends.

## Correction (2026-12-24, review findings C1-C4)

An earlier version of the inline snippet divided by max(createdAt) ->
max(mergedAt) while the prose described first open -> last merge; on the
published ledger that printed 1,228.3 open-PR-days a month instead of 140.2, an
8.8x overstatement on the reader's own export. The earlier ledger also contained
a merge after the declared window (and after publication), which put 14.1 of
409.4 open-PR-days outside the stated window. Both are fixed: the divisor is
min(createdAt) -> max(mergedAt) in code and prose, the window rule above
guarantees every merge is inside, and test_worksheet.py asserts the no-argument
output so the first defect cannot return silently. The r0 values (146.2
open-PR-days a month, $2,742/$5,484, crossovers 0.35-2.08) are superseded by the
recomputed figures above and are preserved in the review record, not in these
artifacts.
