---
title: "Backport an AI patch or rewrite it for each branch?"
description: "A clean cherry-pick showed a timeline marker half a second early. Use the editable worksheet to see how much repair and repeat review each release can afford."
date: 2026-12-30
draft: false
slug: "ai-patch-backport-review-cost-2026"
tags: ["AI coding", "Git", "backports", "code review", "release engineering"]
schema: "schema-ai-patch-backport-review-cost-2026"
cover:
  image: /images/ai-patch-backport-review-cost-2026.png
  hidden: false
  hiddenInSingle: false
  alt: "On the whole-second release, a clean cherry-pick shows the playback marker at 2,000 ms instead of 2,500 ms, half a second early."
  caption: "The release rounds both timestamps down to two seconds before comparing them."
---

Git applied the patch without a conflict. The playback marker appeared half a second early.

If you maintain two releases and already have a reviewed AI-assisted fix, **decide branch by branch**. Run the same regression test on each release before and after the change. Once you know what a correct fix requires, compare the cost of repairing and reviewing the cherry-pick with the cost of writing and reviewing a direct edit. In the example below, nine minutes of repair puts the two routes at equal cost. Two more minutes of review cut that allowance to six.

Those minutes are assumptions. The early marker came from a local Git experiment with a synthetic patch and two deliberately different releases. No developer was timed and no AI tool competed against a human.

## The clean pick that fixed the failing test case

The player should show a marker at 2,500 milliseconds and keep it visible thereafter. On the source branch, changing `>` to `>=` fixed the exact instant the old code missed. The patched function compared `display_ticks(elapsed_ms) >= display_ticks(2500)`. On that branch a tick was a millisecond.

One release had changed the display helper to return whole seconds. At 2,499 ms, the player compared `2 >= 2` and showed the marker. At 2,500 ms it made the same comparison and correctly showed the marker. **Retesting only the original failing input would have cleared the patch.** The check one millisecond earlier caught it.

The other release moved the implementation to `placement.py` and left an import in `marker.py`. Git flagged that conflict. The repair kept the import and changed the comparison in the new file. On the whole-second release the repair bypassed the display helper and compared milliseconds directly.

| Branch | Failing inputs before (ms) | Conflicted paths | Failing inputs after raw pick (ms) |
|---|---|---:|---|
| Unchanged control | 2,500 | 0 | None |
| Moved code | 2,500 | 1 | Could not run until resolved |
| Whole seconds | 2,500, 2,501, 2,999 | 0 | 2,000, 2,499 |

Each route started from the same revision for that branch. One replayed the source commit and repaired it as needed. The other applied a prepared direct edit independently. All six final candidates passed the same eight checks. Within each branch the two final diffs were identical, one hunk apiece. A reviewer looking only at those diffs couldn't tell which route had required a repair.

## How much repeat review can you afford?

Suppose an author costs $80 an hour and a reviewer costs $120. A direct edit takes 15 author minutes and eight review minutes, or $36. Applying the patch and preparing it for tests takes three author minutes. Give the pick ten minutes of review including any second look, and it costs $24 before repair.

That leaves $12 for diagnosis, repair and hands-on retesting. At the author's rate, that's nine minutes. Each extra minute of reviewer time uses up a minute and a half of that allowance.

| Assumed repair time | Pick with review | Direct with review | Lower labor cost |
|---|---:|---:|---|
| 6 minutes | $32 | $36 | Pick |
| 9 minutes | $36 | $36 | Tie |
| 12 minutes | $40 | $36 | Direct |

Give the moved code 12 repair minutes and the whole-second release six. Picking both costs $72. Editing both directly also costs $72. **Edit the moved code directly and repair the clean pick on the other release for $68.** The unchanged branch is a control, not a third release. These totals assume independent work. If one fix helps with the next, count the shared work once and revise the second estimate.

To use your own numbers, subtract pick preparation minutes from direct author minutes. Then add the difference in review minutes (direct minus pick), converted to author time:

```text
repair minutes at equal cost =
    direct author minutes − pick preparation minutes
    + (reviewer hourly rate / author hourly rate)
      × (direct review minutes − pick review minutes)
```

Below that limit the pick costs less. A negative limit favors the direct edit even with no repair. If you're already halfway through a conflict, compare only the work still ahead on each route. Switching won't recover the minutes you've spent.

Keep the first fix out of both columns. [RockB's discussion of routine coding and AI productivity](/posts/mckinsey-ai-developer-productivity-2026/) concerns the work that came before this decision. [McKinsey's 2023 study](https://www.mckinsey.com/capabilities/tech-and-ai/our-insights/unleashing-developer-productivity-with-generative-ai) examined code generation, refactoring and documentation. It doesn't tell you how long a second release review will take.

Keep the reviewers and queue time fixed. Count the minutes someone spends reading a revision, even if they reviewed the source patch yesterday. For the time the patch sits untouched, use the [review-delay cost worksheet](/posts/ai-review-delay-cost-worksheet-2026/).

## Run the worksheet or reproduce the failure

Save the [editable CSV](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ai-patch-backport-review-cost-2026/worksheet-inputs.csv) and [Python calculator](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ai-patch-backport-review-cost-2026/worksheet.py) together. Change the rates and minutes in the CSV, keeping its headers and branch names. Include routine test work in each route's author time and extra work after a failed pick in repair. The CSV holds inputs only. Run this command in that folder to recalculate:

```sh
python3 worksheet.py worksheet-inputs.csv --portfolio release-moved release-units
```

Compare the defaults with the [sample output](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ai-patch-backport-review-cost-2026/worksheet-results.txt) or run the [calculator tests](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ai-patch-backport-review-cost-2026/test_worksheet.py). To replay the Git experiment, save the [runner](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ai-patch-backport-review-cost-2026/run_fixture.py), [branch definitions](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ai-patch-backport-review-cost-2026/scenario.py), [prepared fixes](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ai-patch-backport-review-cost-2026/fixes.py) and [eight expected results](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ai-patch-backport-review-cost-2026/oracle.py) in one directory. With Git and Python 3 installed, run these commands there in a POSIX shell:

```sh
export TMPDIR="$(mktemp -d)"
PYTHONPATH="$PWD" python3 -B run_fixture.py > rerun.json
PYTHONPATH="$PWD" python3 -B test_worksheet.py
```

The [recorded results](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ai-patch-backport-review-cost-2026/fixture-results.json) include the unresolved conflict and the staged diffs. The [method notes](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ai-patch-backport-review-cost-2026/method.md) describe the Git 2.43.0 setup with rename detection and recorded conflict resolution reuse disabled. The runner uses [cherry-pick without committing](https://git-scm.com/docs/git-cherry-pick/2.39.3) to apply the change to the working tree and index. It counts distinct [unmerged paths](https://git-scm.com/docs/git-ls-files) separately from hunks in the [staged diff with three lines of context](https://git-scm.com/docs/git-diff/2.43.0).

These branches show how a clean pick can fail, not how often it happens. For your next backport, put the last input that must still return false in the review request alongside the first one that must return true. Here, the reviewer needed to see both 2,499 and 2,500.
