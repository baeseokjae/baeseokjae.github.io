---
title: "AI refactor: when to split file moves from edits"
description: "Git showed 120 fewer changed lines by pairing a file with the wrong predecessor. Check the paths locally before asking the author for a move-only commit."
date: 2026-12-31
draft: false
slug: "ai-refactor-git-rename-review-2026"
tags: ["AI coding", "Git", "code review", "refactoring"]
schema: "schema-ai-refactor-git-rename-review-2026"
cover:
  image: /images/ai-refactor-git-rename-review-2026.png
  hidden: false
  hiddenInSingle: false
  alt: "Git paired decoy.txt with anchor.txt, but the script moved alpha.txt to anchor.txt."
  caption: "In the heaviest edit, Git chose a file the script deleted."
---

Check which files Git paired before trusting a shorter diff. If an AI agent moved and edited files and you can verify each pair, review the edits in place. If you can't tell which old file belongs on the left side of the patch, ask the author to commit the moves first and review the commits separately.

In a small Git test, the shorter diff showed 380 changed lines instead of 500. It compared `new/anchor.txt` with `old/decoy.txt`. The script had deleted the decoy. The file you needed to read was `old/alpha.txt`.

## Check the paths before opening the patch

Start with the author's move list or the agent's recorded file operations. Write down any deliberate deletions, too. Here, knowing that the decoy should disappear is enough to challenge Git's version of the move.

Use the same base and tip throughout. For a committed change checked out locally against `origin/main`, this example starts at the merge base:

```sh
tip=$(git rev-parse HEAD)
base=$(git merge-base origin/main "$tip")
git diff --no-renames --name-status "$base" "$tip" --
git diff -M50% --name-status "$base" "$tip" --
git diff -M90% --name-status "$base" "$tip" --
```

Leave the path list empty. [Git filters paths before it looks for renames](https://git-scm.com/docs/gitdiffcore/2.43.0), so asking only for the destination directory can exclude the old files you need.

The first diff lists additions and deletions without trying to pair them. Compare each `R` row in the next two lists with the intended move. [Git's similarity threshold](https://git-scm.com/docs/git-diff/2.43.0) rises from 50% to 90%. An `R060` reports similarity, not a 60% chance that Git got the history right. Even if the author used `git mv`, [Git doesn't store a rename record](https://git-scm.com/book/en/v2/Git-Basics-Recording-Changes-to-the-Repository).

If you know the intended pair, compare those two files directly, even when neither list shows the move:

```sh
git diff "$base:old/alpha.txt" "$tip:new/anchor.txt"
```

That answers “What changed if alpha became anchor?” It can't establish that alpha was the source. For one confirmed pair, this may be all you need to recover the patch locally. Still check the other deletions, the callers that use the new path and the tests that exercise them.

## When the shorter diff uses the wrong file

The [offline script](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ai-refactor-git-rename-review-2026/run_fixture.py) moves three 100-line text files: alpha to anchor, beta to beacon and gamma to gauge. A fourth file, decoy, shares 50 lines with alpha. The pure move leaves decoy alone. Each edited case deletes it and replaces the first 5, 25 or 60 lines in both alpha and beta after moving them. Gamma stays intact.

The trap is deliberate. At the heaviest setting, lines 11 through 30 of the new anchor match the decoy's text. Git sees a plausible source that the script never moved.

Each cell gives **correct / missing / wrong** moves, then added and deleted lines from `--numstat`. A wrong guess also leaves the intended pair missing. These are base-to-tip comparisons with Git 2.43.0.

| Edits per file | `-M50%` | `-M90%` |
|---|---|---|
| Pure move | 3 / 0 / 0 (+0 −0) | 3 / 0 / 0 (+0 −0) |
| 5 | 3 / 0 / 0 (+10 −110) | 3 / 0 / 0 (+10 −110) |
| 25 | 3 / 0 / 0 (+50 −150) | 1 / 2 / 0 (+200 −300) |
| 60 | 1 / 2 / 1 (+140 −240) | 1 / 2 / 0 (+200 −300) |

With `--no-renames`, all three moves appear as separate additions and deletions: +300 −300 for the pure move and +300 −400 in every edited case.

At 25 replacements, I'd keep the single commit. The lower threshold finds all three moves, and the 150 deleted lines account for 50 replacements and the entire 100-line decoy.

At 60, the same setting gives `R060 old/decoy.txt new/anchor.txt`. Only gamma lands in the right place. Raising the threshold removes the false pair but still leaves alpha and beta unmatched.

## What to ask the author for

> Could you put the moves in the first commit and the edits and decoy deletion in the second? I want to compare anchor with alpha. Git is showing me the deleted file instead.

For each edited case the script checks that both histories end at the same Git tree. Comparing the base directly with either tip gives the same path pairs and line counts. **Splitting helps only if you open the intermediate commit.** Here's how to read the 60-line case:

1. Compare the base with the move commit. Both thresholds show three exact renames and no changed lines. Check the destinations. In a real project, review any import changes needed to keep that commit usable, too.
2. Compare the move commit with the tip. Anchor and beacon now have stable names. The patch shows 120 additions and 220 deletions, including the separate 100-line deletion. Check that removing the decoy was intentional.

If the branch is shared or the review tool only shows endpoints, ask for an explicit path map or a separate series you can inspect locally rather than rewriting shared history. Check the whole change once more for broken references.

## Reproduce the comparison

Save the script alongside the [39-row CSV](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ai-refactor-git-rename-review-2026/fixture-results.csv) and [independent results checker](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ai-refactor-git-rename-review-2026/check_results.py). With Git 2.43.0 and Python 3, run these commands in that directory. The script creates a temporary repository and needs no network access.

```sh
python3 -B run_fixture.py > rerun.csv
cmp fixture-results.csv rerun.csv
python3 -B check_results.py rerun.csv
```

The script uses numbered, fixed-width lines and the Myers diff algorithm. It removes the rename search limit for this tiny set of files. Keep your usual limits on a large repository. The example shows how a bad pairing can happen, not how often it happens or how many lines you can safely edit. It tests local Git output, not an AI model or a hosting service.

## Is splitting worth the author's time?

The line counts tell you what the patch displays. They don't tell you how long anyone spent reading it. As in [measuring AI coding productivity beyond writing speed](/posts/mckinsey-ai-developer-productivity-2026/), keep the author's work separate from review. Use this worksheet only when both routes let you verify the same change.

| Review route | Author prep (min) | All reviewers (min) | Total person-minutes |
|---|---:|---:|---:|
| One commit plus path check | A | B | A + B |
| Move first, review by commit | C | D | C + D |

Start once the code exists. Count active time spent preparing the map or split, checking tests and reviewing revisions. Exclude queue time and unattended test runs. Stop at the same verification point. The split saves labor if the extra prep (C − A) costs less than the review time saved (B − D). If the reviewer still can't identify the old file, resolve that first.
