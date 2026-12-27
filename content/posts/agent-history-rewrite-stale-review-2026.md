---
title: "The Comment That Moved: What amend and rebase do to a review (2026)"
date: 2026-12-25T21:24:00+00:00
description: "On one git 2.43.0 fixture, 24 anchor cells across six arms: rewrites that left the reviewed file untouched moved nothing, while rewrites that inserted lines in it kept every reviewed line byte-identical and shifted it by 1 to 6 lines. Under a line-index resolver, 7 of 24 anchors bound to different code with no missing text."
draft: false
tags:
  - git rebase
  - git commit amend
  - git squash
  - code review
  - review anchors
  - agent workflow
schema: schema-agent-history-rewrite-stale-review-2026
cover:
  image: /images/agent-history-rewrite-stale-review-2026-presentation.png
  alt: "Chart titled 'The comment that moved': a six-row, four-column grid. Rows are the six rewrite arms (control, amend other file, amend same file, rebase other file, rebase same file, squash four commits); columns are the anchors in-hunk, below-hunk, test file and config file. Green S cells fill the control, both other-file arms and every config-file cell; red X cells mark plus 1 on both module anchors for the same-file amend, plus 5 for the rebase that added a helper above the anchor, and plus 1, plus 1 and plus 6 across the squash. A footer reads 17 of 24 anchors unchanged, 7 bound to different code."
  caption: "Cell states from research/evidence/agent-history-rewrite-stale-review-2026/fixture-cells.json, git 2.43.0, six arms, line-index resolver."
  relative: false
  hidden: false
images:
  - /images/agent-history-rewrite-stale-review-2026-presentation.png
lastmod: 2026-12-25T21:24:00+00:00
---

A rewrite does not change the lines you reviewed. It changes their coordinates, and the text that survives can land somewhere you never read.

An agent is working inside an open pull request. A reviewer opens the diff and leaves three comments anchored to specific lines. While that review is open the agent amends the commit to fix a typo in the README, or rebases onto main because the branch fell behind, or squashes four commits before handoff. Nothing is force-pushed with ill intent and the change under review is preserved, so the team's instinct is that the review still stands.

That instinct is right about the text and wrong about the pointer. This is the in-flight companion to the process argument in [where the review cycle time actually goes](/posts/ai-pr-review-time-optimization-2026/): if review time is the bottleneck, then the cost of a rewrite is not the rebase, it is the re-reading it silently schedules.

It is also a different failure from the two nearest posts on this site. [agent-write-newline-normalization-2026](/posts/agent-write-newline-normalization-2026/) shows a one-line edit becoming a 300-insertion/300-deletion diff — the reviewer is misled about size, but every line is present and the commit does not change afterwards. [agent-commit-gate-blind-spots-2026](/posts/agent-commit-gate-blind-spots-2026/) shows six git checks reporting clean for files the gate cannot see — the reviewer is misled about presence, and again the commit is untouched. In both, the patch being reviewed is the commit that lands. Here the commit changes underneath the review, so the text a reviewer approved and the text that ships diverge with no error raised anywhere.

## What a review comment actually points at

A review anchor is a triple: a path, a line number, and the text the platform believes is on that line. The line number is not decoration. It is how the thread is stored, how "view in file" jumps, how a re-requested review decides what is new, and how any script that summarises open comments maps a remark back to code.

Git's own documentation describes what the three rewrite verbs do to commit identity, and none of them promise anything about your line numbers:

- `git commit --amend` will "Replace the tip of the current branch by creating a new commit" ([git-commit](https://git-scm.com/docs/git-commit)).
- `git rebase` will "Transplant a series of commits onto a different starting point" by replaying them one at a time, so the rewritten commits carry new hashes ([git-rebase](https://git-scm.com/docs/git-rebase)).
- `git merge --squash` produces "the working tree and index state as if a real merge happened ... but do not actually make a commit", which the next commit then captures as one change ([git-merge](https://git-scm.com/docs/git-merge)).

Three intuitions fail against that, and each fails for a different reason. "Nothing was force-pushed" is about your intent, not the repository state. "The change is preserved" is about content, and content is exactly what the anchor does not store. "The tool will tell me" is a claim about a platform whose re-anchoring rules are its own, and on which a detached thread is usually rendered as a grey "outdated" label that reviewers learn to click past.

## The fixture and what I counted

One synthetic repository: a 40-line `pricing.py` with a guard clause, a 17-line `test_pricing.py`, a 5-line `config.json`, plus a README and a CHANGELOG. One commit on branch `feat` adds a negative-price guard inside `total()`. Four comments were anchored against that commit as (path, line, exact text):

| id | file | line | anchored text |
|---|---|---|---|
| in-hunk | pricing.py | 22 | `    if any(item["price"] < 0 for item in items):` |
| below-hunk | pricing.py | 24 | `    amount = 0` |
| test-file | test_pricing.py | 11 | `    assert order["amount"] == 20.0` |
| config-file | config.json | 3 | `  "max_items": 100,` |

Six arms, each from an independent clone: no rewrite (control); amend with a README typo staged; amend with one comment line inserted at the top of `pricing.py`; rebase after main gained a CHANGELOG edit; rebase after main gained a helper function above `total()` in `pricing.py`; and a four-commit branch squashed onto main. After each rewrite the harness re-read every anchor file and recorded the resolved line, the line delta, how many occurrences of the exact text remain, and how many rewritten hunks sit within five lines of the anchor. States are assigned by a line-index resolver:

- **S** — same line number, byte-identical text.
- **R** — text still present, recorded line now blank, so the reviewer must re-locate it.
- **D** — text gone; the thread detaches as outdated.
- **X** — the recorded line now holds different code while the reviewed text still exists elsewhere in the file, so a line-index resolver binds the comment to code nobody reviewed.

## The result: 17 S, 7 X, 0 R, 0 D

The run took 0.45 s on 2026-12-25T21:16:10Z with git 2.43.0 and Python 3.12.3; the fixture's five tracked files total 1,384 bytes at the reviewed commit, and the fixture directory, its `.git` included, came to about 31 KB. Every rewrite arm changed the SHA of the reviewed tip; the control did not.

| arm | in-hunk | below-hunk | test-file | config-file |
|---|---|---|---|---|
| control | S (0) | S (0) | S (0) | S (0) |
| amend, other file | S (0) | S (0) | S (0) | S (0) |
| amend, same file | X (+1) | X (+1) | S (0) | S (0) |
| rebase, other file | S (0) | S (0) | S (0) | S (0) |
| rebase, same file | X (+5) | X (+5) | S (0) | S (0) |
| squash 4 commits | X (+1) | X (+1) | X (+6) | S (0) |

Parentheses are line deltas. Counts: 17 S, 7 X, 0 R, 0 D out of 24 cells.

Two things follow directly. The harmless rewrites are genuinely harmless here: amending with an unrelated file, or rebasing onto a base that touched a different file, left all four anchors on the same lines with the same bytes. And the moving rewrites are invisible in the diff: in all seven X cells the reviewed text was still in the file, unchanged, one occurrence, exactly as approved. Nothing was lost. Only the coordinate changed — by one line for the amend that inserted a comment at the top of the module, by five for the rebase that inserted a helper above `total()`, and by one in `pricing.py` and six in `test_pricing.py` for the squash, because that branch touched three files.

The control anchor in `config.json` is what keeps the table from being an elaborate way of saying "everything moves". No arm touched that file, and its anchor stayed S in all six arms, including the three that shifted `pricing.py`. So the positive cells are specific to files a rewrite actually edited, which is the only reason a per-verb rule can be defensible at all.

## Why a wrong fix is possible — and where it is not

State X is the interesting one. The recorded line number points at other code while the approved text sits a few lines away, so a resolver that trusts the line number attaches the comment to something the reviewer never saw. Nothing is missing, so nothing looks broken, and the fix that the comment describes can be applied at the wrong address.

That is a line-index failure mode, and it belongs to tooling that stores raw line numbers: internal review dashboards, agent-written summarisers of open comments, IDE plugins, and any "re-open the review after a rewrite" script. It is not a claim about GitHub or GitLab. Those services re-anchor by diff context rather than raw line index, they were not probed in this run, no network request to a code host was made, and how either labels a thread after an amend or a rebase is outside what this measurement can support. On such a platform the same five-line shift may surface as an outdated thread or a relocated comment instead of a wrong-line bind — the reviewer still re-decides, but the failure looks different. Anyone porting the conclusion to a specific host has to check that host.

## The two rewrites that cost nothing, and the three that do

The distinction that matters is not amend versus rebase versus squash. It is whether the rewrite inserts lines in a file that carries an open anchor.

An amend that leaves every reviewed file byte-identical — a README typo, a new file nobody commented on — leaves every anchor where it was. A rebase onto a base that changed a different file behaves the same way, even though it rewrites the commit identity and the SHA changes under the review. Those are the cheap cells in the table, and they are the reason "forbid all rewrites" is a policy with a price rather than a free safety rule.

The expensive cells are the ones where the anchor's own file grows above the anchor. One comment line at the top of `pricing.py` is enough to shift both anchors in that file by one. A helper function added to the same file before a rebase shifts them by five. A four-commit squash that touches three files shifts the module anchors by one and the test anchor by six. In each case the reviewer's job changes from "confirm this is what I read" to "find where this went and re-read it", and the diff does not say which comments are affected.

## Run it on your own history

The check is small enough to do by hand for one pull request, and it is worth doing once before you adopt any house rule about rewrites:

1. Check out the exact commit the review was anchored to. For each open comment, record `(path, line, exact_line_text)`.
2. Copy the anchors aside. Now perform the rewrite you were considering — amend, rebase, squash — and check out the result.
3. For each anchor, re-read the same path and the same recorded line. Compare the text there byte for byte. Note whether the text still exists anywhere else in the file, and where.
4. Count the rewritten hunks within five lines of the anchor; that is the surface a reviewer must re-read to re-approve.
5. Keep one anchor in a file the rewrite does not touch. If that anchor moves too, your measurement is broken, not your repository.

Two cautions from this run. A blank recorded line with the text present nearby is state R, which is a re-locate, not a wrong bind; a missing text is state D, which detaches. Neither occurred here because no arm deleted or edited the reviewed line — the fixture only inserts. If your rewrite removes the commented line, expect D, and this table tells you nothing about it.

The full harness and the per-cell record are published with the fixture: [run_fixture.py](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-history-rewrite-stale-review-2026/run_fixture.py), [fixture-cells.json](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-history-rewrite-stale-review-2026/fixture-cells.json) (24 cells, sha256 `75dd73f9…`), and [METHOD.md](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-history-rewrite-stale-review-2026/METHOD.md). The harness rebuilds that synthetic repository from the fixture files and writes `cells.json` to `$TMPDIR`; it does not operate on your repository, so step 1 above is the part you adapt.

## A policy with a price tag

If rewrites are cheap when they touch other files and expensive when they touch the anchor's file, the policy follows the measurement rather than the verb:

| option | what it costs | measured basis |
|---|---|---|
| forbid rewrites while a review is open | blocks trivial typo fixes and every rebase, including the two rewrite arms that left `pricing.py` untouched | amend/rebase on other files: no anchor moved, and the one hunk within five lines of a `pricing.py` anchor is the change already reviewed |
| allow amend, re-request review | one re-review per amend, even when nothing moved | amend other file: all S; amend same file: +1 on both module anchors |
| allow rebase only when the base did not touch reviewed files | needs a file-level check before the rebase, cheap to automate | rebase other file: all S; rebase same file: +5 on both module anchors |
| require a separate fixup commit | keeps the reviewed commit stable; adds a commit the reviewer must read | untested here — no fixup arm was run; the control is a no-rewrite baseline, not a fixup commit |

The rule I would take from the numbers: judge the rewrite by the files it touches, not by the verb that names it, and treat any insertion above an open anchor as a re-review trigger. That is a narrower rule than "no rewriting during review", and the all-S arms are what makes it affordable.

If your team is already pricing review time — the process question — then the rewrite rule is the cheapest part of the answer: it removes the re-reads that nobody scheduled. The larger argument about where review time goes is in [the review-cycle measurement post](/posts/ai-pr-review-time-optimization-2026/), and the two adjacent failures are worth reading together with this one: [the diff that inflates](/posts/agent-write-newline-normalization-2026/) and [the gate that cannot see](/posts/agent-commit-gate-blind-spots-2026/). For the broader cost picture behind all three, see [what the productivity studies actually measured](/posts/mckinsey-ai-developer-productivity-2026/).

## What this does not settle

No code host was contacted and no platform re-anchoring rule was tested; the X state is a line-index result. There is no reviewer-time measurement here — cost is expressed as line drift and hunks to re-read, not minutes. State D and state R are defined but unobserved, because no arm deleted or edited the reviewed line. The stronger version of the reader problem — the same hunk text whose meaning inverts after a base change, a guard that ends up below the early return it was meant to precede — was not reproduced in this fixture and remains a hypothesis, not a result. And one repository, one git version, one logical change is a mechanism demonstration, not a survey: the exact deltas of +1, +5 and +6 are properties of where those insertions landed, not of the verbs that made them.
