---
title: "What a Day of Review Waiting Costs: The Break-Even Between Patience and a Review Bot (2026)"
date: 2026-12-24T01:26:00+00:00
description: "A worksheet that turns a gh pr list export into open-PR-days per month and prices idle review time at 0, 15 and 30 minutes of rework per stale PR-day. On a synthetic 120-PR ledger at a $75/hour loaded rate the wait costs $0, $2,628 or $5,257 a month, and the break-even sits at 0.37-2.17 minutes per stale PR-day against monthly prices of $65-380 - a hypothetical fixture check, with the rework rate left as the reader's own input."
draft: false
tags:
  - cost of delay
  - pr review latency
  - review automation pricing
  - open pr days
  - ai code review roi
  - gh pr list json
  - rework cost
  - break-even analysis
schema: schema-ai-review-delay-cost-worksheet-2026
cover:
  image: /images/ai-review-delay-cost-worksheet-2026-presentation.svg
  alt: "Bar chart titled What a day of review waiting costs, showing the cost of idle review time on a synthetic 120-PR ledger at a 75 dollar loaded rate: 0 dollars a month at zero rework minutes, 2,628 dollars at 15 minutes per stale PR-day and 5,257 dollars at 30, with a dashed line at 380 dollars marking a twenty-seat review bot."
  caption: "Cost of waiting on the article's synthetic fixture, 140.2 open-PR-days a month at $75/hour. Hypothetical illustration, not a vendor or customer result."
  relative: false
  hidden: false
images:
  - /images/ai-review-delay-cost-worksheet-2026-presentation.svg
lastmod: 2026-12-24T01:35:00+00:00
---

You can price the wait on your own pull requests with one multiplication: open-PR-days a month, times rework minutes per stale day, times your loaded rate. The one input I cannot supply is the rework minutes. The worksheet returns the rework rate at which a bot becomes the cheaper option, and the answer can land either way.

The visible number in this decision is the subscription price, and the invisible one is the queue. A pull request that sits for two days is not a line item anywhere: it is a branch drifting away from the base, a [conflict resolved file by file by hand](https://docs.github.com/en/pull-requests/how-tos/merge-and-close-pull-requests/resolving-a-merge-conflict-on-github), a review redone after a rebase, a diff the same engineer reads twice. [Why AI-generated pull requests wait longer than human ones](/posts/ai-coding-pr-review-bottleneck-2026/) measures that queue; this page does not re-explain it, it converts it into money. The arithmetic below is the same arithmetic you would do before deciding whether to pay someone to shorten a line you are standing in - except here the line is made of open pull requests and the hourly rate is your own.

Keep one distinction in view, because it decides what you are buying. Making the queue faster for free - smaller diffs, scheduled review windows, routing by risk - is a process change and costs no licence. Paying to remove the wait is a purchase. The process side is covered in [how to cut AI PR review time with size caps, risk routing and review SLAs](/posts/ai-pr-review-time-optimization-2026/), and you should exhaust the free levers before you price a bot, because a bot that reviews faster still waits for a human to approve.

## What your export actually contains

The whole method rests on one claim about data availability: a reader with repository read access and the GitHub CLI can get the timestamps. That claim is documented, not assumed. The [gh pr list manual](https://cli.github.com/manual/gh_pr_list) lists `createdAt`, `mergedAt`, `reviews`, `additions` and `deletions` as JSON fields and documents `--state merged` and `--limit` as flags, so this command returns the raw material:

```
gh pr list --state merged --limit 500 \
  --json number,createdAt,mergedAt,reviews,additions,deletions > prs.json
```

Three limits shape everything downstream. The default limit is 30 and the default state is `open`, so both flags must be set or you will silently price the wrong population. Review objects do carry a submission timestamp - GitHub's [pull request review object](https://docs.github.com/en/rest/pulls/reviews) exposes `submitted_at`, and the documentation notes that a review still in `PENDING` is not submitted and so has no `submitted_at` at all - which means first-touch timing is available from the export; what is *not* available is any representation of review *rounds*, comment-level timing or per-file dwell time, so round counts stay a coarse proxy for review effort rather than a duration. And `mergedAt` minus `createdAt` is a calendar interval: it includes weekends and holidays, which inflates idle time for teams that do not work them. None of that breaks the comparison as long as the same interval is used on both sides and the bias is stated instead of hidden.

If your forge is not GitHub, or your access is blocked, stop here. The worksheet is not portable to an export you cannot produce, and the failure condition in my own brief was exactly this: if open-PR-days cannot be computed from data a reader can export without a paid analytics product, the artifact is useless.

## The worksheet, in four steps

Step one is the distribution of days to first review, with the median reported next to the mean, because a median hides the tail that costs the most. Step two is open-PR-days: for each merged pull request, the calendar days between opening and merge, summed. That single number is the stock of work-in-progress your team carries, expressed in the only unit that multiplies cleanly by a rate. Step three splits that total by wait bucket - under half a day, half to one, one to two, two to five, over five - so you can see whether a few pathological PRs or a broad background hum produce the number. Step four multiplies: open-PR-days per month, times rework minutes per stale PR-day, divided by 60, times your loaded hourly rate.

The rework minutes are yours. This article does not estimate them and makes no prevalence claim about them; a team whose branches rarely conflict and whose reviews survive a rebase has a different number from a team rebasing daily. What the worksheet does is run the whole calculation at 0, 15 and 30 minutes, so you can see whether the decision is close or not before you spend a pilot discovering the input.

Here is the calculation as a script you can run against your own export. It uses only the standard library, reads the JSON that `gh pr list` produces, and prints the four steps above in order:

```python
import json, statistics, sys
from datetime import datetime

def parse(s): return datetime.fromisoformat(s.replace("Z", "+00:00"))

prs = [p for p in json.load(open(sys.argv[1])) if p.get("mergedAt")]
rate = float(sys.argv[2]) if len(sys.argv) > 2 else 75.0

# step 1 - days to first review, from the earliest review submission event
wait = {}
for p in prs:
    subs = [parse(r["submittedAt"]) for r in p.get("reviews") or [] if r.get("submittedAt")]
    if subs:
        wait[p["number"]] = (min(subs) - parse(p["createdAt"])).total_seconds() / 86400

# step 2 - open-PR-days, and the window they are divided by (first open -> last merge)
open_days = {p["number"]: (parse(p["mergedAt"]) - parse(p["createdAt"])).total_seconds() / 86400
             for p in prs}
first_open = min(parse(p["createdAt"]) for p in prs)
last_merge = max(parse(p["mergedAt"]) for p in prs)
span_days = (last_merge - first_open).total_seconds() / 86400
months = float(sys.argv[3]) if len(sys.argv) > 3 else span_days / 30

opd = sum(open_days.values())
print(f"merged PRs: {len(prs)}  window: {months:.2f} months ({first_open.date()} to {last_merge.date()})")
print(f"open-PR-days total: {opd:.1f}  per month: {opd/months:.1f}  PRs per month: {len(prs)/months:.1f}")
print(f"days to first review: median {statistics.median(wait.values()):.2f}  mean {statistics.mean(wait.values()):.2f}")

# step 3 - the same total, split by wait bucket
for label, lo, hi in [("< 0.5 d", 0, 0.5), ("0.5-1 d", 0.5, 1), ("1-2 d", 1, 2),
                      ("2-5 d", 2, 5), ("> 5 d", 5, 1e9)]:
    n = sum(1 for v in wait.values() if lo <= v < hi)
    d = sum(open_days[k] for k, v in wait.items() if lo <= v < hi)
    print(f"  {label:>7}: {n:3d} PRs  {d:6.1f} open-PR-days")

# step 4 - what the wait costs at 0, 15 and 30 minutes of rework per stale PR-day
for m in (0, 15, 30):
    print(f"rework {m:>2} min/stale-day -> ${opd/months*m/60*rate:,.2f}/month")
```

Run against a `prs.json`, it prints your median wait, your monthly open-PR-days, that same total split across the five wait buckets, and the cost of the wait under the three rework assumptions. The divisor is the observed span - first open to last merge, in 30-day months - and the optional third argument overrides it if you would rather use a calendar month. On the fixture below the span is 82.6 days, so the no-argument run prints 140.2 open-PR-days a month and $2,628 at 15 minutes; there is nothing to configure first. Nothing else is needed - no warehouse, no analytics product, no paid seat.

## A worked example on a synthetic ledger

I needed a ledger to prove the worksheet produces a number rather than a shrug, so I generated one and checked that it is reproducible. It is synthetic, and every rate in this section is hypothetical: 120 pull requests, an observation window of 84 days that closes at 2026-12-21T09:00Z, fixed seed 20261224, arrivals drawn across the whole window, days to first review drawn from a lognormal with median 1.8 days. A draw whose merge would fall past the window's end is redrawn rather than truncated, so every merge in the totals lies inside the declared window and no row is right-censored - three draws were replaced. The first open lands 0.44 days after the window start and the last merge 0.9 days before its close, which makes the observed span 82.6 days rather than the full 84. The generator's SHA-256 is `bb2628dbf22919f5c599a12c24dc745ff91d1044200ec33bce73d1d1b04fab1c`, and rerunning it reproduced the ledger and the summary byte for byte, so nothing below depends on a lucky draw.

What the fixture produced, with the planned targets shown next to it so the differences are visible rather than smoothed over: median 1.98 days to first review (target 1.8), mean 2.47, 90th percentile 5.02, mean open time 3.22 days, 386.1 open-PR-days across the 82.6-day span - 140.2 per 30-day month - 43.6 merged pull requests a month, a mean of 4.63 concurrently open PRs (target 6) and a peak of 12.

| Wait bucket | PRs | Open-PR-days |
| --- | --- | --- |
| under 0.5 d | 11 | 11.0 |
| 0.5-1 d | 16 | 29.3 |
| 1-2 d | 36 | 84.0 |
| 2-5 d | 44 | 160.5 |
| over 5 d | 13 | 101.3 |

The tail is the story. The 57 pull requests that waited two days or more hold 261.8 of the 386.1 open-PR-days, 68 percent of the total, while the 27 that merged inside a day hold 40.3. A team that halves its long-wait tail does more for this number than a team that shaves ten minutes off every fast review.

At a stated $75 an hour loaded rate - an assumption, not a benchmark - the wait costs $0 a month at zero rework minutes, about $2,628 at 15 minutes of rework per stale PR-day, and about $5,257 at 30. That is the arithmetic that never appears next to the subscription price.

## The other side of the ledger: what a bot costs

The price side is easier to look up and harder to pin down. [GitHub's Copilot billing documentation](https://docs.github.com/en/copilot/concepts/billing/organizations-and-enterprises) lists Copilot Business at $19 USD per user per month with 1,900 AI credits per user and Enterprise at $39 with 3,900, and states that each licence contributes credits to a shared pool with usage beyond the pool billed separately. The [Cursor pricing page](https://cursor.com/pricing) - served under Grok branding when I read it - lists a Premium plan at $30 a month whose AI features include code review, and the [Bugbot documentation](https://docs.grok.com/build/agents-window/bugbot) explains what happens when included usage runs out: additional reviews bill from a prepaid credit or from on-demand spend on a legacy plan. It also documents that a pull request above the default review-size limit is skipped and a skipped run records no review usage - a detail that matters when you assume every PR is reviewed.

Two consequences. First, a seat price is a floor, not a bill: the credit component can exceed the headline. Second, the billing unit differs by vendor - per seat, per review, per repository - which is why [how Bugbot and similar review tools bill](/posts/cursor-bugbot-review-2026/) belongs next to your quote rather than in a separate tab.

For the arithmetic below I use four *constructed* test prices, and it matters which parts of them are quoted and which are mine. $114 and $380 are six and twenty Copilot Business seats at the $19 list price above. $65.35 and $130.70 are not quoted on any pricing page: they are $1.50 and $3.00 applied to this ledger's 43.567 merged pull requests a month, and I am labelling them constructed because the vendors in this comparison publish seat plans, not per-review rates. The $1.50 anchor is the $1.00-$1.50 average run cost reported for Cursor's Bugbot in the review linked above - a reported average, not a list price, and it does not appear on the page I just cited. The $3.00 is that anchor doubled on purpose, a stress case for what a per-PR bill looks like if the average run costs twice as much as reported. Use them as arithmetic inputs; if a vendor quotes you a per-review rate, replace the row rather than reinterpreting it.

## The break-even, printed

The crossover is the rework rate at which the two sides tie: bot price times 60, divided by open-PR-days per month times your loaded rate. On the fixture at $75 an hour:

| Monthly bot price | Break-even rework (min/stale PR-day) | At 0 min | At 15 min | At 30 min |
| --- | --- | --- | --- | --- |
| $65.35 (constructed per-PR $1.50) | 0.37 | bot dearer | waiting dearer | waiting dearer |
| $114.00 (6 seats at $19) | 0.65 | bot dearer | waiting dearer | waiting dearer |
| $130.70 (constructed per-PR $3.00, 2x stress) | 0.75 | bot dearer | waiting dearer | waiting dearer |
| $380.00 (20 seats at $19) | 2.17 | bot dearer | waiting dearer | waiting dearer |

Read the first column honestly. The crossover is 0.37 minutes of rework per stale PR-day at the cheapest configuration and 2.17 minutes at the most expensive - both near the bottom of the 0-30 minute range, and both far below 15. So for this wait profile, the decision does not sit in the middle: it flips at a rate that any repository with non-trivial diffs and any merge cadence at all will clear. At 15 minutes the most expensive configuration is still beaten by a factor of 13.8. The honest conclusion is not "it depends" in the abstract; it is that the burden of proof sits on the assumption that waiting is free, and the burden shifts only when the queue is already short.

Volume changes which columns move, and this is the part most cost comparisons miss. Because open-PR-days scale with pull-request volume, a per-PR price cancels: at 87.1 merged PRs a month the ledger's open-PR-days double to 280.4, the per-PR bill doubles with them, and the crossover stays at 0.37 minutes. Seat pricing does not cancel. Double the volume and the seat-priced crossovers fall to 0.33 minutes for six seats and 1.08 for twenty. A team that grows its PR volume while holding a fixed headcount should expect the seat-priced bot to look better every quarter, and should re-run this rather than remember what it decided.

Two corrections keep this from becoming a sales argument. A bot does not remove the wait, it adds a pass before the human one, so charge it only against the share of waiting you believe it removes - if you think it cuts a third of the delay, compare the bot price with a third of the waiting cost. And the crossover is a property of the wait profile, not a law: with one tenth of this ledger's open-PR-days - 14.0 a month - a $380 seat bill breaks even at about 22 minutes of rework per stale PR-day, which is no longer an obvious buy.

## How to read your own result

Run the three arms and look at the shape, not the middle. If the 30-minute arm does not beat the bot price, do not buy - your queue is short enough that the waiting is cheap. If the 0-minute arm already beats it, the rework assumption is doing no work in your decision and you should check the price side instead. If the crossover lands inside your range, the pilot you run next should measure one thing: rework minutes per stale PR-day, ideally by time-tracking the rebases and re-reads on pull requests that waited more than a day, and nothing else. That is the only input your answer depends on.

Before you fund either side, spend the free options. [The size caps, review sandwich and risk routing in the review-time playbook](/posts/ai-pr-review-time-optimization-2026/) attack the same number with no licence at all: fewer long-waiting pull requests means fewer open-PR-days, and every minute of rework you prevent is a cell in the table that moves left.

## The accounting boundary

This worksheet prices idle time only. [The per-developer cost calculator](/posts/ai-coding-cost-per-developer-2026/) prices the review hours that actually happen - the seat, the reading, the comments. Those are different quantities and they do not add up to a bigger truth: adding them bills the same engineer-hour twice, once as review work and once as a hypothetical rework that review work would have prevented. Use the calculator for the cost of the reviews you run, this worksheet for the cost of the days you spend not running them, and keep them in separate lines.

## What this cannot tell you

It cannot tell you whether a bot shortens your wait at all. Nothing measured here tests a review bot: there is no trial, no vendor result, and no observation of how much delay a review pass removes. It cannot tell you whether the bot's findings are worth acting on, which is a quality question with its own evidence. It cannot tell you that your loaded rate is right - $75 an hour is an illustration, and a contractor-heavy team or a low-cost region moves every dollar figure proportionally. And it cannot tell you that a specific vendor is cheaper: the table prints thresholds for prices, not verdicts for products. On any framing that a purchase "saved" money, defer to [keeping AI coding ROI claims honest](/posts/ai-coding-roi-measurement-2026/), which is the page that insists a saving be measured against something.

## Method, artifacts, and what was not done

The fixture is mine and it is synthetic, and two files do different jobs. `gen_worksheet.py` regenerates the fixture - seed 20261224, SHA-256 `bb2628dbf22919f5c599a12c24dc745ff91d1044200ec33bce73d1d1b04fab1c` - and prints the summary; it does not read anyone's export. `worksheet.py` is the reader worksheet: it consumes your own `gh pr list` JSON and prints the same four steps as the snippet above, packaged so you do not have to copy code out of a web page. The 120-PR ledger is `pr_ledger.csv` (SHA-256 `e265036ae7ebbe4fcd6cdd2a73ad6dca4fad9d4ac36ff1f04c0b5494e91e7205`), the printed summary is `worksheet_results.json` (SHA-256 `bc99e7110800e61f67a5a21c36374bc1c0e58f492112fb1702aeed21617722f7`), and `test_worksheet.py` regenerates the fixture and asserts that the snippet's no-argument path prints 140.2 - the check exists because an earlier draft of the snippet divided by the wrong span and overstated this figure by nearly nine times. All six files sit in the repository and can be downloaded and re-run: [generator](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ai-review-delay-cost-worksheet-2026/gen_worksheet.py), [reader worksheet](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ai-review-delay-cost-worksheet-2026/worksheet.py), [ledger](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ai-review-delay-cost-worksheet-2026/pr_ledger.csv), [summary](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ai-review-delay-cost-worksheet-2026/worksheet_results.json), [checks](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ai-review-delay-cost-worksheet-2026/test_worksheet.py), with the [method note](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ai-review-delay-cost-worksheet-2026/method.md) recording the generation parameters, the window rule and the export gaps.

What was not done: no real repository was measured, so the medians and open-PR-day totals are inputs chosen to be plausible and not observations; no review bot was trialled; no search-volume, keyword-difficulty or traffic estimate was used to size the audience; and the rework rate was not estimated, only bounded. The arithmetic is deterministic and re-runnable; the plausibility of the fixture is a judgement you should treat as one.
