---
title: "The Merge That Dropped a Line: What a Merge Commit Hides (2026)"
date: 2026-12-26T00:24:30+00:00
description: "A 16-cell fixture on git 2.43.0: in all eight cells where the resolution dropped a line branch B added, git diff HEAD^1 showed nothing at all, while git show --remerge-diff showed the line as a deletion in 8 of 8. What a first-parent diff cannot see, and how to review a merge as a decision."
draft: false
tags:
  - merge conflict resolution
  - git remerge-diff
  - agent merge review
  - first-parent diff
  - code review
  - git
schema: schema-agent-conflict-resolution-lost-in-merge-2026
cover:
  image: /images/agent-conflict-resolution-lost-in-merge-2026-presentation.png
  alt: "Diagram of a two-parent merge commit whose resolution dropped a line branch B added: git diff HEAD^1 shows the drop in 0 of 8 measured cells, git show --remerge-diff shows it in 8 of 8."
  caption: "Cover: the measured comparison, git 2.43.0, four conflict shapes by four resolutions."
  relative: false
  hidden: false
lastmod: 2026-12-26T01:04:28+00:00
---

A merge commit's diff can approve a resolution that silently deleted a line, because the dropped line never existed in the first parent.

This is the same genre as [agent-commit-gate-blind-spots-2026](https://baeseokjae.github.io/posts/agent-commit-gate-blind-spots-2026/), one step later in the pipeline. That post measured what `git status` and `git diff --quiet` cannot see in a working tree while a change is still uncommitted; this one measures what a merge commit's own diff cannot show after the resolution has been committed. An agent resolves a conflict, the branch merges, the pull request shows a handful of changed lines, and the reviewer approves a state that contains a decision nobody inspected.

## The diff covers the merged state, not the decision

A merge commit has two parents. `git diff HEAD^1` compares the merged tree to the first parent, and `git diff HEAD^2` compares it to the second. Neither compares the merged tree to the conflict that was resolved. If branch B added a line, branch A did not have it, and the resolution quietly kept A's version, the line is absent from the first parent — so there is nothing to delete, and nothing appears in the diff a reviewer is shown. The dropped line looks exactly like a line that was never proposed.

Git's own documentation states the two mechanical facts this depends on: a three-dot diff `git diff A...B` is `git diff $(git merge-base A B) B`, the second branch's proposal ([git-diff](https://git-scm.com/docs/git-diff)), and merges render in a combined format by default rather than a pairwise diff ([git-show](https://git-scm.com/docs/git-show)). The third fact is what the fixture adds: measured output for each way a reviewer might inspect the merged commit.

## The fixture: four shapes, four resolutions, one marker

Four fresh repositories were built under the run's scratch directory with git 2.43.0 and the `ort` strategy, each from one base commit. In every shape, a unique marker token was planted on a line branch B adds, so the question "did the resolution keep B's line" becomes a string search over each command's output and over the resolved tree.

| Shape | Branch A (first parent) | Branch B (merged in) | Conflict |
|---|---|---|---|
| same_function | adds a guard clause to `compute.py` | adds `guard = strict  # TOKEN_MARKER` and `+ 1` | both edit one function |
| two_files | edits `alpha.py` | edits `beta.py`, token on its added line | different files |
| delete_modify | deletes `legacy.py` | adds `KEEP_MARKER = 1` | delete/modify |
| rename_modify | renames `worker.py` to `worker_v2.py` and edits it | adds `RENAME_MARKER = 1` | rename/modify |

Each shape was resolved four ways: `take_a` (use A's side wholesale), `take_b` (use B's side wholesale), `union` (keep both sides, the concatenation an agent often produces), and `hand_merge` (keep A, accept B's other edits, drop B's added line — the failure mode). After `git commit --no-edit`, seven commands were recorded per cell; five are classified in the tables below — `git diff HEAD^1`, `git diff HEAD^2`, `git diff HEAD^1...HEAD^2`, `git show --remerge-diff -M`, and `git log -m --first-parent -p` — while `git diff --stat HEAD^1` and a plain `git show` are kept as diagnostics only. The marker was classified as deletion, addition, context, or absent. The whole experiment takes about two seconds and needs no network.

## The measured result: eight drops, one silent command

The token survived in 8 of the 16 cells. In the other 8 — `take_a` and `hand_merge` in all four shapes — the resolved tree did not contain B's line. That is the population the reviewer's diff is supposed to expose.

| Command | What it showed for the dropped line (8 cells) |
|---|---|
| `git diff HEAD^1` | absent in 8 of 8 — no deletion, no addition, nothing |
| `git log -m --first-parent -p` | absent in 8 of 8, the same first-parent projection |
| `git diff HEAD^2` | a deletion in 8 of 8 |
| `git diff HEAD^1...HEAD^2` | an addition in 8 of 8 — B's proposal, shown as if the resolution had kept it |
| `git show --remerge-diff` | a deletion in 8 of 8 |

The first-parent diff and the first-parent log are both views a reviewer can open on a merge commit, and both were silent in every cell where a line was lost. The three-dot diff is worse than silent for this purpose: it prints the dropped line as an addition, which reads as though the merge includes it.

In the 8 surviving cells the same methods behave as expected: the first-parent diff shows the marker as an addition in 8 of 8, so a line that was kept is visible. The failure is not that merge diffs are useless; it is that they answer "what does the merged tree have that A lacked", not "what did the resolution throw away".

## --remerge-diff: the command that shows the decision

`git show --remerge-diff` is documented as producing remerge-diff output for merge commits, a shortcut for `--diff-merges=remerge -p` ([diff-options, git 2.43.0](https://git.kernel.org/pub/scm/git/git.git/plain/Documentation/diff-options.adoc)). Mechanically it re-merges the two parents, keeps conflict markers where the automatic merge cannot decide, and prints the difference between that intermediate tree and the commit that was actually made. The output is the resolution: what the person, or the agent, chose to do where git gave up.

In the fixture it showed B's dropped line as a deletion in all eight dropping cells, including the delete/modify and rename/modify shapes. The first-parent diff hid the same line in all eight, but what else it displayed depended on the shape: in `same_function`/`hand_merge` it still showed B's surviving edit — `return sum(items)` becoming `return sum(items) + 1` — while omitting the dropped guard line; in `two_files`/`hand_merge` and `rename_modify`/`hand_merge` it printed nothing at all, because the resolved tree matched the first parent exactly; and in `delete_modify`/`hand_merge` it showed only the resurrected `legacy.py`, with none of B's edit. A diff of one surviving line is also the easiest to approve on sight.

It has a boundary that the same run makes concrete. In three surviving cells (`take_b` and `union` in delete/modify, and `take_b` in rename/modify) `--remerge-diff` printed no marker line at all. The cause is shape-specific: in the delete/modify and rename/modify shapes the remerged tree already holds B's version of the file, so the committed tree matches it and only the conflict header prints, while `same_function`/`take_b`, which also takes B wholesale, still printed the marker as context. Silence there is correct — nothing was dropped — but it means the command does not enumerate both parents' contents. It shows the commit as a deviation from the mechanical merge, not as an argument: it cannot say which side was right, and it does not reproduce what each parent proposed before the merge began. Those still have to come from the two parent diffs or from a recorded rationale.

## The decision table

Each command answers one question, and each has a cost. The cost matters because reviewing merges is not free, and a rule nobody follows is not a gate.

| Question | Command | Shows | Still misses |
|---|---|---|---|
| What did the merge add relative to A? | `git diff HEAD^1` | net change vs first parent | everything B lost |
| What did the merge lose relative to B? | `git diff HEAD^2` | net change vs second parent | everything A lost |
| What decision did the resolution make? | `git show --remerge-diff` | resolution vs re-merged conflict tree | which side was right, and each parent's full proposal |
| What did B propose? | `git diff HEAD^1...HEAD^2` | merge-base to B | the resolution entirely |
| How did it land on first-parent history? | `git log -m --first-parent -p` | first-parent projection | same as `git diff HEAD^1` |

## A review rule with a stated cost

The cheap rule is to run `git show --remerge-diff` on every merge commit an agent authored, and to read that diff instead of, or before, the pull request's first-parent diff. In the fixture it showed the drop as a deletion in 8 of 8, as did the second-parent diff; what it adds is that the comparison is against the re-merged conflict rather than against a parent, so the output is the resolution's own edits and a merge that kept everything prints no hunks. The marginal cost is a command and a glance at empty or header-only output. For a team already treating review as the gate, as [managing-ai-code-quality-practices-2026](https://baeseokjae.github.io/posts/managing-ai-code-quality-practices-2026/) does, that is close to free.

Three stronger rules cost more and are worth naming. First, review both parents when the resolution touched more than a fixed number of lines: `git diff HEAD^1` and `git diff HEAD^2` together cover both directions the single diff cannot. Second, require the agent or author to record which side it took at each conflict and why, so the merge commit carries the decision in text — the review-cost tradeoff [ai-pr-review-time-optimization-2026](https://baeseokjae.github.io/posts/ai-pr-review-time-optimization-2026/) treats as the central constraint. Third, forbid merge commits on agent branches and require a rebase, so that the diff a reviewer sees is the change itself rather than a resolution. The last is the most expensive to enforce and the only one that removes the blind spot by construction.

The frequency of real-world drops is unknown, and this fixture does not estimate it. What it gives a team is a way to measure their own: on any merge commit, compare what the resolution says with what the tree kept. A small script over `git rev-list` is enough.

```
# list merge commits, then show each resolution, skipping empty ones
for c in $(git rev-list --merges -n 50 HEAD); do
  out=$(git show --remerge-diff -M --format= "$c")
  [ -z "$out" ] || printf '%s\n%s\n' "$c" "$out"
done
```

A drop does not announce itself as one. It shows up as a deletion in a diff that no reviewer normally opens. The point of running the loop is to learn the rate on your repository, because the fixture can only show that the omission is mechanical, not how often it happens.

## Limits

The fixture is synthetic: one or two files, about four lines each, UTF-8 with LF endings, no binaries, no submodules, two-parent merges only. One git version (2.43.0) and one strategy (`ort`) were measured; recursive and older behaviour were not tested, and no claim here generalises past that. Resolution arms are single-marker probes: a resolution that drops a line while also deleting first-parent lines would be classified differently. Nothing in this measurement estimates how often agent resolutions drop a line in real repositories, and the sibling discussions of agent-authored code quality — [ai-generated-code-technical-debt-guide-2026](https://baeseokjae.github.io/posts/ai-generated-code-technical-debt-guide-2026/) and [vibe-coding-technical-debt-crisis-2026](https://baeseokjae.github.io/posts/vibe-coding-technical-debt-crisis-2026/) — describe the downstream cost, not its incidence. The coordination problem of two agents whose intentions conflict before the merge is a different, earlier question, covered by [foremerge-parallel-coding-agent-intent-conflicts-2026](https://baeseokjae.github.io/posts/foremerge-parallel-coding-agent-intent-conflicts-2026/).

The fixture builder, the method note and the per-cell record with scratch paths removed are public: [fixture_builder.py](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-conflict-resolution-lost-in-merge-2026/fixture_builder.py), [METHOD.md](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-conflict-resolution-lost-in-merge-2026/METHOD.md), [measurements.summary.json](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-conflict-resolution-lost-in-merge-2026/measurements.summary.json). The builder reads two environment variables — `FIXTURE_OUT`, where it writes `measurements.json`, and `TMPDIR`, under which it creates the throwaway repositories — and runs as `FIXTURE_OUT=$PWD/out TMPDIR=$PWD/tmp python3 fixture_builder.py`. The unredacted `measurements.json` is not offered as a downloadable artifact, though it sits beside these files in the repository, because it contains absolute scratch paths.
