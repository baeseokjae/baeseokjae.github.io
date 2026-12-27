---
title: "Does Your AI Reviewer Catch Regressions, and What Does Each Catch Cost?"
date: 2026-12-26T00:00:00+00:00
lastmod: 2026-12-26T16:25:00+00:00
tags:
  - ai code review
  - code review cost
  - regression detection
  - semgrep
  - ollama
  - reproducible fixture
  - review triage
  - engineering cost
  - pull request review
  - static analysis
description: "A 24-diff fixture that scores one reviewer's recall per defect class, its findings per 100 diff-text lines and per 100 changed lines, and the triage minutes each caught regression costs."
cover:
  image: /images/review-catch-rate-cost-fixture-2026-presentation.svg
  alt: 'Result card for the 24-diff fixture: Semgrep CE caught 4 of 4 security labels, 0 of 4 behaviour labels and 2 of 4 contract/style labels with no findings on 12 behaviour-preserving refactors, while the 0.5B local model matched 1 label in 9.5 findings per pass.'
  caption: 'One service, one revision · 6 Semgrep findings on 77 changed lines · fixture output, not a benchmark'
draft: false
schema: "schema-review-catch-rate-cost-fixture-2026"
---

A team pays for an AI reviewer and cannot answer the only question that justifies the seat: how many of the regressions that would have hurt us did it actually catch, and how much review time did each catch cost? Vendor pages answer with a single catch-rate percentage. That number was produced on someone else's code, with someone else's definition of a defect, and it comes with no denominator on triage time. [The vendor comparison on this site](/posts/ai-code-review-tools-2026/) collects those published figures and says plainly that none of them can be reproduced from the page. This post is the missing instrument: a small fixture, a committed runner, and the numbers it returned when run on 2026-12-26.

The short version, so the rest can be read as method rather than suspense: on 24 diffs, a pinned Semgrep Community Edition ruleset caught 4 of 4 security labels, 0 of 4 behaviour labels and 2 of 4 contract/style labels, with no findings on the 12 behaviour-preserving refactors. The local model reviewer, pinned at 0.5B parameters, matched one behaviour label in 9.5 findings per pass with diff-only context and none with the changed files added; the table has every finding it emitted. That is the result, not a teaser; the rest of the post is what makes it checkable and where it stops being true.

## What the fixture is

The artifact is one Python file, `run_fixture.py`, containing a small service (auth, store, request handlers, formatting, a ledger), a test suite of ten tests, and 24 unified diffs against the fixed base revision. Twelve diffs each carry exactly one labelled defect; twelve are behaviour-preserving refactors that must produce nothing. The runner materialises each diff into a scratch directory, runs the test suite, and scores every reviewer finding.

The labels are mechanical in the sense that matters: each one is either expressed by a pinned rule in the ruleset, or demonstrated by a test that fails after the diff and passes before it. Nothing is labelled "smells wrong". The four security labels are string-built SQL, a redirect target returned without an allowlist check, `pickle.loads` on a session blob, and a delete handler that stopped calling `require_role`. The four behaviour labels are an off-by-one in a page slice, a changed default currency argument, a dropped null guard, and a log write moved ahead of an insufficiency check. The four contract labels are a renamed public parameter, a loop variable shadowing the accumulator that gets returned, a broad `except` that returns `0.0`, and `int()` applied before a division that needed the fraction.

## How a label is made mechanical

A finding counts as a match only if all three hold: it names the labelled file, its reported line falls inside the changed hunk plus three lines of slack, and its class equals the label's class. Anything else is a non-matching finding — including every finding on the 12 negatives. The slack exists because a rule reports the line where a call starts while the changed line may be the argument on the next line; it is applied identically to every reviewer, and it is in the runner, not in a footnote.

All four security labels and three of the four contract labels have a dedicated rule in the pinned ruleset — seven rules in all, four for security and three for contract/style — and the four behaviour labels have none. A dedicated rule is not a guarantee that it fires: `rcr-shadowed-return` was written for the P10 shape and emitted no finding on P10, so one of the three contract/style rules added nothing to the score. No static rule in the pinned set expresses "this assertion now fails", which is why the fixture reports recall per class instead of one blended percentage. The same reasoning is why the article refuses to convert the result into a vendor catch rate: the class split is the finding.

## Running it

Semgrep CE 1.190.0 was installed with `pip` inside a scratch virtual environment, because the research host had no `semgrep` on `PATH`. The ruleset is embedded verbatim in `run_fixture.py` and hashed into the results file, so the rules cannot drift from the numbers. The CLI is the LGPL 2.1 build documented in [Semgrep's open-source deployment guide](https://docs.semgrep.dev/deployment/oss-deployment), which states it is not subject to the AppSec Platform usage limits provided every rule used is open-source-licensed or your own; the rule files here are first-party, written for this fixture, and nothing from the [semgrep-rules repository](https://github.com/semgrep/semgrep-rules/) is redistributed.

The local reviewer is an Ollama model at `temperature 0` with `seed 7`, which is the reproducible-output setting Ollama documents in [its API reference](https://raw.githubusercontent.com/ollama/ollama/main/docs/api.md): "For reproducible outputs, set `seed` to a number". Documentation is not a guarantee — identical output across quantisations and hardware is not promised — so every configuration is run twice and the per-diff agreement is reported rather than assumed. Two context modes are measured: diff only, and diff plus the full contents of the changed files.

```bash
git clone --depth 1 https://github.com/baeseokjae/baeseokjae.github.io
cd baeseokjae.github.io/research/evidence/review-catch-rate-cost-fixture-2026
python3 -m venv /tmp/rcr && /tmp/rcr/bin/pip install semgrep==1.190.0
/tmp/rcr/bin/python scripts/run_fixture.py --work /tmp/rcr/work \
  --out /tmp/rcr/results.json --semgrep /tmp/rcr/bin/semgrep --model qwen2.5:0.5b
```

The runner writes one JSON record per diff: the diff hash, the changed-line map, whether the suite stayed green, every finding with file, line, class and rule id, and the raw response hash for each model run. Twenty-four diffs totalling 270 lines of unified-diff text — 77 changed lines, 47 added and 30 removed — completed in one pass; the raw results file is [results/first-party-fixture-run-2026-12-26.json](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/review-catch-rate-cost-fixture-2026/results/first-party-fixture-run-2026-12-26.json).

## Results

All 12 negative diffs kept the suite green and all 12 positives changed it or were caught by a rule, so no diff was dropped under the fixture's own falsification rules. The count stays at 24.

| Reviewer | Security | Behaviour | Contract/style | Findings | On negatives |
|---|---|---|---|---|---|
| Semgrep CE 1.190.0, pinned rules | 4/4 | 0/4 | 2/4 | 6 | 0 |
| Ollama `qwen2.5:0.5b`, diff only | 0/4 | 1/4 | 0/4 | 9.5 | 7 |
| Ollama `qwen2.5:0.5b`, diff + files | 0/4 | 0/4 | 0/4 | 22 | 12 |

Neither local arm beat the rules alone, and the extra context made it worse rather than better. The diff-only arm emitted 9.5 findings per pass and put 7 findings per pass on refactors that changed nothing. Its single match is a mechanically-scored coincidence, not a catch: on P07 the model returned one `behaviour` finding at `app/store.py` line 32, inside the ±3-line window around the changed line 35, while its own explanation called the diff "a behaviour-preserving refactor". File, line window and class satisfied the matching rule; comprehension did not. The diff-plus-files arm emitted 22 findings per pass for zero matches, and all 12 negatives drew a finding.

Run-to-run stability is weaker than the count metric suggests. The runner's per-diff agreement compares the number of findings only, so 0.875 for diff-only and 1.0 for diff-plus-files mean equal counts, not identical output. Comparing the finding file/line/class sets, the two runs agree on 19 of 24 diff-only diffs and 21 of 24 diff-plus-files diffs. Diff-only therefore disagrees on 3 of 24 diffs by count (12.5%), above the fixture plan's 10% threshold, so under its own falsification clause that arm is published with the label non-reproducible at this model size. The diff-plus-files arm matched counts on every diff, but its content sets still differed on 3 of 24, so neither arm is content-reproducible. Four of 48 diff-only responses and two of 48 diff-plus-files responses were not parseable JSON at all.

The six Semgrep findings are 2.2 per 100 lines of unified-diff text — the 270 lines including headers and context — or 7.8 per 100 changed lines (12.8 per 100 added lines, from the 47 added and 30 removed lines the diffs actually change), and every one of them is a true positive under the matching rule above. That precision is not a compliment to rule-based review; it is what a ruleset written against your own labels looks like. The ruleset was written by the same person who wrote the labels, so it encodes the labels. Read the 4/4 as "the labels I could express as rules were caught", not as "Semgrep catches every SQL injection".

The class split is the useful part. Security recall is high because injection, unsafe deserialisation, open redirects and missing authorisation all have syntactic fingerprints. Behaviour recall is zero because the failure mode is a changed assertion outcome, and no rule expresses that; the test suite catches those four, and a reviewer that only runs rules cannot. Contract/style sits at half: the ruleset's swallowed-exception and narrowing-cast rules fired, while the renamed public parameter, which has no rule in the set, and the shadowed loop variable, whose rule fired on nothing, both went uncaught. For the shadowed variable, a rule existing in the set is not the same as a rule matching the code; for the renamed parameter there was never a rule to match.

## Turning findings into minutes, not percentages

Recall alone cannot justify a seat. The number a manager can act on is cost per caught regression:

```
cost per caught regression = (findings × triage minutes per finding) / caught regressions
```

With 6 findings and 6 caught regressions, the arithmetic is trivial for this fixture — one finding per catch:

| Triage minutes per finding | Minutes per caught regression |
|---|---|
| 1 | 1 |
| 3 | 3 |
| 5 | 5 |

Triage minutes are your estimate, not a measurement, and this fixture does not measure them. What it does measure is the numerator: how many findings you have to read to reach the caught regressions. A reviewer that emits 6 findings for 6 catches costs one triage unit per catch. A reviewer that emits 60 findings for 4 catches costs fifteen.

That is where the seat price becomes comparable instead of decorative. [Semgrep's published pricing](https://semgrep.dev/pricing/) lists Code at $30 per contributor per month, with a contributor defined as anyone who made at least one commit to a scanned private repository in the previous 90 days. At an assumed loaded engineering rate of $100 per hour — an assumption, printed so you can replace it — $30 per month buys 18 minutes of triage. If your reviewer's findings take less than 18 minutes a month per contributor to read, the seat price is not your bottleneck and catch rate is. If they take more, the findings are.

This is deliberately not the waiting-time calculation. [The review-delay worksheet](/posts/ai-review-delay-cost-worksheet-2026/) prices the hours a pull request sits open and leaves the rework rate as your input; this post measures the findings half of that input and does not re-derive the waiting half. If you already have that worksheet, drop the findings-per-caught count from the table above into its rework cell.

## What this does not tell you

Twenty-four diffs on one small service at one revision is not a benchmark. It is a control: if a reviewer cannot catch a labelled SQL injection here, it will not catch the messier one in your repository either, and if it needs fifteen findings to reach four catches here, that ratio will not improve on real code.

The pinned model is 0.5B parameters running locally. Its one mechanically-scored match, and its zero matches once the changed files were added, are a real observation about this size of model on this prompt, not a claim about review models in general, and the published result is that this configuration is not usable as a reviewer, not that local review is. Nothing here is a statement about Cursor Bugbot, Greptile, Qodo or any hosted reviewer; the vendor with the largest measured review-coverage cluster on this site is covered separately in [the Bugbot review](/posts/cursor-bugbot-review-2026/), which is also scheduled for a refresh that can use this fixture's method. No Bugbot price is quoted here: `cursor.com/pricing` returned grok.com tier data on 2026-12-26 ([the URL](https://cursor.com/pricing)) and no per-seat Bugbot price appeared in the returned document, so the comparison uses the Semgrep list price and yours.

The fixture is also kind to static rules in one specific way: the defects are small, single-edit, and syntactically local. A real regression that spans five files and changes an invariant will score worse on every reviewer in this table, including the tests.

## Build your own in an afternoon

Copy the structure, not the numbers. Pick ten to twenty regressions your team actually shipped in the last year, revert each into a branch of the same base revision, and label each one with the class and the mechanical rule or failing test that proves it. Add twice as many behaviour-preserving refactors, because that is where the noise cost hides. Then run your reviewer, count findings per catch, and multiply by your honest triage minutes. The fixture, its ruleset, its results and this method are all in `research/evidence/review-catch-rate-cost-fixture-2026/`; the script and dataset are first-party originals written for this post, contain no third-party source downloads and no credentials, and carry no personal data.

If the seat price survives that arithmetic, you bought a denominator. If it does not, you learned it on 24 diffs instead of on a production incident.
