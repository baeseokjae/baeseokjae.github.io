---
title: "Python PR review: What can git diff -w hide?"
description: "A rate change stayed visible while a return moved outside an if. Compare Git’s whitespace filters and decide when to split formatting from a Python fix."
date: 2027-01-01
draft: false
slug: "ai-python-pr-git-diff-whitespace"
tags: ["Python", "Git", "code review", "AI coding"]
schema: "schema-ai-python-pr-git-diff-whitespace"
cover:
  image: /images/ai-python-pr-git-diff-whitespace.png
  hidden: false
  hiddenInSingle: false
  alt: "The full Python diff shows a rate change and a dedent. Git diff -w shows only the rate, though the False case now returns 11 instead of 2."
  caption: "In this example, the missing edit is in a different function from the one Git still shows."
---

If an AI assistant reformatted a Python file while fixing a bug, use `git diff -w` to find the fix. **Read the unfiltered patch before approving it.** Check indentation and spaces inside strings even in functions the filtered view never showed you.

Suppose the requested fix is to raise a rate from 3 to 4. In a small Python example, both `-w` and `-b` showed exactly that change. Here are the two hunks Git showed without either filter:

```diff
@@ -4 +4 @@ def choose(flag):
-        return 11
+    return 11
@@ -37 +37 @@ def rate():
-    return 3
+    return 4
```

The first hunk disappeared. Opening more context around `rate()` would be a poor way to find it. Look at `choose()` **after** the edit:

```python
def choose(flag):
    if flag:
        pass
    return 11
    return 2
```

Before the edit, only `True` reached `return 11`. Now both inputs reach it. The `pass` keeps the block valid, so the file still runs. A test that checks only the rate would pass. So would a test that expects `choose(True) == 11`. The check that fails is `choose(False) == 2`.

## Which edits survive each Git view?

Each row starts from the same file. The cells name the edits Git showed as changed lines. “None” means the patch was empty.

| Edit | Full | `-b` | `-w` |
|---|---|---|---|
| `base+0` to `base + 0` | Spacing | Spacing | None |
| Move `return 11` left four spaces | Dedent | None | None |
| Double the space in `"ready now"` | Label | None | None |
| Raise the rate from 3 to 4 | Rate | Rate | Rate |
| Move the return and raise the rate | Both | Rate | Rate |

The odd choice here is `-b`. It kept the harmless spacing around `+` but hid both the change to control flow and the extra space in the label. Neither input produced the original label in the label test. The comparison used exact string equality, without trimming or collapsing spaces.

[Git’s whitespace options](https://git-scm.com/docs/git-diff/2.43.0) explain the difference. Within a line, `-b` treats one or more spaces as equivalent to another nonempty run. It also ignores trailing whitespace. Adding spaces where there were none around `+` still counts as a change under `-b`. With `-w`, even that distinction disappears.

[Python uses indentation to group statements](https://docs.python.org/release/3.12.3/reference/lexical_analysis.html). Moving the return out of the [group controlled by the if clause](https://docs.python.org/release/3.12.3/reference/compound_stmts.html) changes when it runs. Git compares the spaces the same way whether they mark that boundary or sit inside quotation marks.

## How to check the pull request

Set `BASE` to the comparison starting commit for the PR and `HEAD_SHA` to the exact revision under review. Use the same commits in both commands. Replace the example filename with your path.

```sh
git diff -w "$BASE" "$HEAD_SHA" -- review_case.py
git diff "$BASE" "$HEAD_SHA" -- review_case.py
```

Start the second pass at the top of the full patch. For every line that moved left or right, identify which block owned it before and after. Exercise both sides of any affected condition. For changed literals, compare the exact expected text. Repeat across all affected files, including any missing from the filtered view.

If you can account for every edit, keep the mixed patch. If you can’t, hold approval and ask for a split. A useful review comment for this example would be:

> Please separate the formatting from the rate fix. `choose(False)` changed from 2 to 11. If the rate is the only intended change, restore the old result and add a test for that input.

Read both commits without whitespace filters. Check that the formatting commit preserves behavior on its own, then verify the intended fix and the combined result. A commit named “formatting” deserves the same indentation check.

## Is a separate formatting commit worth the time?

Enter active person-minutes in the [review worksheet (CSV)](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ai-python-pr-git-diff-whitespace/worksheet.csv). Use the [guide to measuring PR review time and rework](/posts/ai-pr-review-time-optimization-2026/) to keep queue time separate from time people spent on the patch. Count each person’s work once, including fixes and repeat reviews.

| Route | Minutes to add |
|---|---|
| Full patch | Full review + rework |
| Filter first | Filtered pass + full unfiltered verification + rework |
| Split commits | Author prep + formatting review + fix review + rework |

Enter zero for a required step that took no time. Leave unknowns blank. Mark whether each route covered the same checks. For the rate example, a route that never checked the false branch doesn’t qualify. Split to save time only if the total beats the cheapest qualifying unsplit route. If neither unsplit route covers the changes, request the split for coverage without promising savings.

## Reproduce the comparison offline

Download the [Python runner](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ai-python-pr-git-diff-whitespace/run_fixture.py), [result checker](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ai-python-pr-git-diff-whitespace/check_results.py) and [recorded CSV](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ai-python-pr-git-diff-whitespace/fixture-results.csv) into an empty directory. Use Git 2.43.0 and CPython 3.12.3 on Linux. The runner checks both versions and creates a temporary repository.

```sh
python3 -B run_fixture.py > observed.csv
python3 -B check_results.py observed.csv
cmp fixture-results.csv observed.csv
```

The runner stages one ASCII file with LF endings and writes each variant to the same path. It uses Myers diffs with zero context and the indent heuristic off. An edit counts as visible only when the patch contains both the deleted and added lines. The mixed patch went from four changed lines to two under either filter. The CSV records the patch text and each input’s result, label and rate across all 15 comparisons.

This local Git test measures what a reviewer could see. It doesn’t test a hosting site’s whitespace toggle or measure review time. To check whether a reviewer notices a regression that *is* visible, use the [reviewer catch-rate fixture](/posts/review-catch-rate-cost-fixture-2026/).
