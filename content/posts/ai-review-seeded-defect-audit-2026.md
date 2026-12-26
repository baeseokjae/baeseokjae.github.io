---
title: 'Plant the Bugs Yourself: Auditing an AI Code Reviewer on Your Own Repository (2026)'
date: 2026-12-25 00:00:00+00:00
description: 'Plant twenty reversible defects of five classes in a copy of your own service, run the reviewer on one pull request per defect, export its inline comments and score detection, duplicates and false alarms per class - the answer key vendor benchmarks never ship.'
draft: false
schema: schema-ai-review-seeded-defect-audit-2026
tags:
- seeded defect audit
- ai code review benchmark
- ai pull request reviewer
- false positive triage cost
- review confusion matrix
- code review fixture
- planted bugs testing
- github pull request comments api
- code review pilot
- review tool evaluation
- defect class detection
- reviewer minutes
lastmod: '2026-12-25T06:45:00+00:00'
cover:
  image: /images/ai-review-seeded-defect-audit-2026-presentation.png
  alt: 'Title card: Plant the bugs yourself - auditing an AI code reviewer with twenty reversible defects in five classes.'
  caption: 'Title card for the audit procedure; the article ships the fixture and scorer, not a detection result.'
  relative: false
  hidden: false
images:
- /images/ai-review-seeded-defect-audit-2026-presentation.png
---

The procedure takes one day: plant twenty reversible defects of five known classes in a copy of your own service, open one pull request per defect, let the reviewer comment, export those comments with one API call, and score detection, duplicates and false alarms per class. The decision it serves is whether the reviewer catches the failures your team actually ships - not the ones a benchmark author picked. No vendor is named in the setup because the answer key is the same whoever reviews the pull request.

## The number you have is an average over a range

If you are choosing a reviewer today, the numbers in front of you came from someone else's repositories. The most-cited set - Greptile 82%, Bugbot 58%, Copilot 52%, CodeRabbit 44%, Graphite 6% - comes from a benchmark of 50 bugs across five open-source repositories, run in July 2025 with each tool on default settings, where a bug counted as caught only if the tool named the faulty code in a line-level comment and explained the impact; false positives, style suggestions and unrelated comments were excluded from the score ([the published benchmark](https://www.greptile.com/benchmarks)). It is worth saying plainly that the benchmark is published by one of the tools it ranks, and that its exclusion rule is the first thing this article changes.

Even inside that benchmark, one number per tool hides a range. CodeRabbit's catch rate runs from 33% on critical bugs to 71% on low-severity ones - a 38-point spread - and Copilot's from 41% on high to 64% on medium. Severity is not the same axis as defect class, but the spread is enough to show that an aggregate is an average over a range the buyer never sees.

Our own comparison page repeats two of those figures and attributes them to a 2026 independent benchmark, and places a Qodo F1 score in the same column as a catch rate ([third-party catch-rate benchmarks](/posts/ai-code-review-tools-2026/)). The two figures are identical to the vendor benchmark above - 82% and 44%, dated July 2025 - and its five tools do not include Qodo, while the 2026 benchmark the page names is not linked, so the attribution cannot be checked. The correction is not the point of this article, but it is the reason the article does not publish another table of borrowed numbers.

## What a reviewer actually posts, and why that is your export

Every GitHub-App reviewer's findings land in the same place: the pull request review comments endpoint, `GET /repos/{owner}/{repo}/pulls/comments`. Each comment carries `path`, `line`, `original_line` and `body`; the endpoint returns up to 100 per page and works without authentication for public repositories ([GitHub REST documentation](https://docs.github.com/en/rest/pulls/comments)). That is your adapter: no vendor CSV, no dashboard export, one curl call per repository.

Two documented behaviours shape the fixture. Bugbot's check conclusion is `neutral` when it reports findings, so "the check failed" is not a detectable-defect signal - you must count comments, not check status. It also skips pull requests larger than a default review-size limit measured in changed lines and diff characters, and a skipped run records no review usage; the page states the limit exists and does not publish the number, so this article does not invent one ([product documentation](https://docs.grok.com/build/agents-window/bugbot)). And it reads existing pull request comments, including inline ones, as context to avoid duplicate suggestions - which means a second tool reviewing the same pull request sees the first tool's comments.

Copilot labels each comment High, Medium or Low and by default leaves a comment review rather than an approval or a change request ([Copilot code review documentation](https://docs.github.com/en/copilot/how-tos/use-copilot-agents/use-code-review)). That taxonomy is vendor-defined. Record it as a second opinion if you like; score against your own manifest, never against the tool's label.

## Five classes, not twenty nits

The fixture is a small Python order service - config loader, handlers, domain models, an in-memory repository and a retry helper - and it holds twenty defects in five classes, four each:

| Class | What the defect looks like | Why it is in the fixture |
| --- | --- | --- |
| Unguarded None path | A guard is removed before an attribute access or an int conversion | The commonest production crash, and almost invisible in a diff review |
| Off-by-one boundary | A slice, retry count or pagination limit loses one element or attempt | Linters do not catch it and tests often sample the middle |
| Swallowed exception | A handler returns a default instead of raising, or drops the error | Silent data loss; the failure appears in staging, not in CI |
| Config default | A default value changes behaviour - retries, timeout, tax rate, strict validation | One line, no syntax signal, and it changes every caller |
| Cross-file invariant | A total, a validation call or a copy is dropped in a different module from where the invariant is defined | The class a single-file reviewer cannot see |

The last two exist because they are the failure modes a team recognises and a lint score does not measure. If your fixture collapses into one-line null checks, it will rank tools by their willingness to comment on isolated syntax, and you will have built a demo.

Each defect is one contiguous edit in one file, emitted as a unified diff touching exactly one hunk. That is a constraint, not a style preference: one hunk means one commit, one commit means one pull request, and one pull request per defect is what keeps the reviewer's size limit and comment-context behaviour from quietly invalidating the run.

## Build the answer key: manifest and hashes

The manifest is the answer key. Each line records the defect id, its class, the file, the line span in the patched file, the severity you assign, and the sha256 of the patch:

```json
{"id": "D3", "class": "config-default-behaviour-change",
 "file": "src/ordersvc/config.py", "line_span": [6, 6],
 "expected_severity": "high",
 "diff_sha256": "e5bbf7088f...", "patch": "patches/D3.diff"}
```

Apply by hash, not by prose: check the patch file against `diff_sha256` before you commit it, and the line span tells the scorer where a comment should land. The seed is `rockb-seeded-review-2026-12-25` and the generator hash is printed in the article's evidence directory, so a reader can tell whether the fixture they generated is the one this article describes.

The fixture files are published, not promised:

- [manifest.json](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ai-review-seeded-defect-audit-2026/fixture/manifest.json) - all twenty defects with class, span, severity and diff hash
- [generate.py](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ai-review-seeded-defect-audit-2026/fixture/generate.py) - the deterministic generator that writes the base tree, the twenty patches and the manifest
- [verify.py](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ai-review-seeded-defect-audit-2026/fixture/verify.py) - applies each patch to a scratch copy and runs the behaviour probes
- [score.py](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ai-review-seeded-defect-audit-2026/scoring/score.py) - the scorer for a comment export
- [selftest.py](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ai-review-seeded-defect-audit-2026/scoring/selftest.py) - asserts the scoring arithmetic and exits non-zero on any mismatch
- [fixture-transcript.txt](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ai-review-seeded-defect-audit-2026/scoring/fixture-transcript.txt) - the recorded runs of the scorer against the manifest above

## Score it: detected, missed, duplicated, false alarm

The scorer's whole contract is small enough to audit. A comment matches a defect when `path` equals the manifest file and the interval between `original_line` and `line` intersects the defect's line span. The first match on a defect is a detection; a later match on the same defect is a duplicate; a comment that matches nothing is a false alarm. Comments from authors outside `--authors` are ignored, so a human reviewer's comments cannot inflate a bot's score. It reads the published answer key as it stands - `fixture/manifest.json` is an object with a `defects` list, and a bare JSON list is accepted too - and it counts `planted` from the manifest you pass in rather than assuming four per class, so the denominator stays honest when you point it at your own key. The output is per class and per tool: detected out of the planted count for that class, missed, duplicates, false alarms.

That arithmetic is testable without reading the source. `selftest.py` runs 43 assertions over the shipped sample inputs - detection, duplicate, false-alarm and author-filter counts, the derived denominators, the triage formula - and exits non-zero on any mismatch, so a regression fails loudly instead of quietly changing your table. `fixture-transcript.txt` records the scorer actually running against the twenty-defect manifest: an empty export scores zero detected and twenty missed, and a hand-written probe export scores one unguarded None path, one cross-file invariant, one duplicate and one false alarm. Both artifacts are synthetic checks of the harness, not a reviewer run, and neither number belongs in a purchasing decision.

The scorer also prices the false alarms: their count times minutes per triage times the hourly rate you supply, divided by sixty. If a reviewer leaves fourteen findings you have to read and each takes two minutes at $90 an hour, the noise costs $42 for that fixture run - against a subscription whose price you already know. That is the column the vendor benchmark removes by construction, and the reason a quieter reviewer can beat a higher-recall one for a team whose review time is the scarce resource.

One honest limitation belongs here rather than in a footnote. Line proximity is a proxy for "the reviewer found this defect", and the scorer's own self-test asserts a case where it is fooled: a noise comment that happened to touch lines inside a defect span counted as a detection, so that class reads two of four instead of one. When you run this, read the comments that matched or require a class keyword in the body before you trust a per-class number. The manifest records a span rather than a single line for the same reason - a wider span makes a coincidental hit easier.

## What the fixture's own checks showed

The fixture was generated and verified locally on 2026-12-25. The check is narrow and worth stating precisely: the base tree passes all twenty behaviour probes, and each patch applies as exactly one hunk and flips its own probe from passing to failing. Twenty of twenty passed. That verifies the patches are single-hunk, apply cleanly and change real behaviour; it says nothing about any product, because no reviewer was run.

The run also exposed coupling: the retry boundary defect breaks probes that depend on retry succeeding, the tax-default defect moves every total-based probe, and disabling strict validation breaks the invalid-currency probe. The probes share a service, so one patch can fail several of them. That is expected, and it is why the score counts defects, not probes.

## Run it in a day: the sequence

1. Copy the service into a private fixture repository. Apply the twenty patches on twenty branches, one commit each, after checking each patch against its `diff_sha256`.
2. Open twenty pull requests. One defect per pull request, never twenty in one - the documented size limit makes a large pull request a skipped run, and a skipped run records no usage and scores nothing.
3. Give each tool its own fork and branch set. A tool that reads existing pull request comments will otherwise score against the other tool's findings.
4. Request one reviewer per pull request and wait for its comments to settle.
5. Export with `curl` against `/repos/{owner}/{repo}/pulls/comments?per_page=100`, one file per tool, and keep the raw JSON.
6. Score against the manifest, then repeat for the second tool on fresh branches.

Time-box the export and scoring; the review wait is the only slow part. On access, be precise rather than optimistic: CodeRabbit's public pricing page lists Essentials, Advanced and Enterprise and mentions free only as "free during your trial", with usage billed in Carrots at $1 each afterwards ([CodeRabbit pricing](https://www.coderabbit.ai/pricing)), and Bugbot moved to usage-based billing for its Teams and Individual plans. Plan the audit around a trial or an existing plan; this article does not claim any reviewer is free to audit.

## The decision table, with your weights

The output you want is not a ranking. It is a table whose rows are the five classes, whose columns are the tools you can actually buy, and whose cells are detected out of the planted count for that class - four each in this fixture. With a no-tool column for what your tests and static analysis already catch, that is the only way to see what the reviewer adds. Weight the rows by the severity you assigned, keep the false-alarm count beside each column, and the decision becomes cost against cost instead of a price list against a feeling.

The method is the same argument made about other vendor numbers: [why vendor acceptance rates are not comparable](/posts/ai-coding-accepted-code-quality-2026/) shows that the denominator is chosen by the reporter, and [the same validity problem applied to productivity claims](/posts/mckinsey-ai-developer-productivity-2026/) shows what happens when that denominator is never written down. This page supplies the denominator for review: twenty defects, five classes, an answer key and a scorer.

If you want a worked example of the claim class before you plant your own, [a product review to audit rather than read](/posts/cursor-bugbot-review-2026/) defines a pilot scorecard - known-defect recall, review burden, cost per accepted fix - without shipping the defect set. The definitions are right; the answer key is what this procedure adds.

## What the score does not tell you

Synthetic defects are easier than real ones, so the number is a floor, and it is comparable across tools only on this fixture. Your severity weights are yours, and one repository is one data point. Two results should make you distrust the audit rather than the tools: if every tool scores eighteen to twenty out of twenty, the fixture is too easy to separate anything, and if the totals are identical with no per-class spread, the audit measured nothing. Publish the per-class table either way - the spread is the finding, and a uniform result is a finding about your fixture.

## Sources

- [Greptile AI code review benchmarks](https://www.greptile.com/benchmarks) - 50 bugs, 5 repositories, July 2025, default settings, line-level comment required, false positives excluded.
- [GitHub REST: pull request review comments](https://docs.github.com/en/rest/pulls/comments) - endpoint, fields, pagination and public unauthenticated access.
- [Bugbot documentation](https://docs.grok.com/build/agents-window/bugbot) - served text behind the `cursor.com/docs/bugbot` redirect; check conclusion, size limit, comment context.
- [GitHub Copilot code review](https://docs.github.com/en/copilot/how-tos/use-copilot-agents/use-code-review) - High/Medium/Low comment labels and default comment review.
- [CodeRabbit pricing](https://www.coderabbit.ai/pricing) - plans, trial-only free usage, Carrot billing.
- [AI code review tools comparison](https://baeseokjae.github.io/posts/ai-code-review-tools-2026/) - the page whose benchmark attribution this article corrects.
- [Cursor Bugbot review](https://baeseokjae.github.io/posts/cursor-bugbot-review-2026/) - the single-vendor scorecard this procedure turns into an answer key.

The fixture's generator, manifest, patches, verification output and scorer are in `research/evidence/ai-review-seeded-defect-audit-2026/` in the site repository; the linked files are the ones this article was written against.
