---
title: "Eleven Answers, One Commit: What a Depth-1 Workspace Hides From Your Agent (2026)"
date: 2026-12-20T00:00:00+00:00
lastmod: 2026-12-20T00:00:00+00:00
tags:
  - git
  - shallow clone
  - agent workspace
  - fetch-depth
  - git blame
  - ci
  - coding agents
  - provenance
description: "One fixture repository, five clone shapes, sixteen history questions: eleven answered with exit 0 and a wrong value, four questions failed loudly across eleven rows, and one loud failure became a clean zero through a pipe. Includes the boundary-commit blame result and a measured repair recipe."
draft: false
schema: "schema-agent-workspace-shallow-clone-history-2026"
cover:
  image: /images/agent-workspace-shallow-clone-history-2026.png
  alt: 'Diagram of the measured matrix: five clone arms of one fixture repository, where the full clone counts 12 commits and all four depth-1 arms count 1; below it, 11 questions answered exit 0 with a value that differs from the full clone, 4 questions that failed loudly in 11 rows, and 1 loud failure that a pipe turned into a 0 with exit 0; at the bottom, git rev-parse --is-shallow-repository answering true in the four shallow arms and false in the full clone.'
  caption: 'One fixture, five clone shapes, 16 questions · fixture output, git 2.43.0'
---

Your agent is asked who last touched a line, and runs `git blame`. It gets exit 0, empty stderr, and a name with a date. In a depth-1 workspace that answer is the truncation point, not the author: every line in the file is attributed to the single commit the workspace actually contains. Nothing in the exit status says so. The agent reports it as a fact.

This article measures that condition directly. One synthetic repository with twelve commits, one annotated tag and one feature branch was cloned five ways, and the same sixteen history questions were asked in every copy. Each question ran three times. Eleven of the sixteen questions returned exit 0 with a value that differs from the full clone. Four questions returned a hard error — eleven rows in total, because most of them fail in every shallow arm — and piping one of those failing commands into `wc -l` turned its fatal error into a clean `0` with exit 0. All 80 rows were stable across repeats on git version 2.43.0.

The fixture is small on purpose. The point is not the size of the numbers but the shape of the failure: a truncated repository answers with the same exit code and the same output format as a complete one.

## The fixture and the five clone shapes

The source repository has twelve commits on `main`, each appending one uniquely greppable line to `app.py`, with fixed author and committer dates from 2026-01-01 to 2026-01-12. An annotated tag `v1.0` sits on the fourth commit (`69051ca`), and a `feature` branch was cut at the fifth commit (`d79afb9`) with one commit of its own (`4b95551`). The working file ends with twelve lines.

Each arm is a separate `file://` clone into its own directory:

- `full` — `git clone`, no depth flag, the baseline.
- `depth1` — `git clone --depth 1`.
- `ci` — `git clone --depth 1 --single-branch --no-tags`, the shape a CI template produces.
- `pr` — `git clone --depth 1 --single-branch --branch feature`, then an explicit depth-1 fetch of `main`, so that `origin/main` exists for a three-dot diff.
- `pr_all` — `git clone --depth 1 --no-single-branch`.

The four shallow arms were confirmed shallow before any question was asked: `git rev-parse --is-shallow-repository` returned `true` in each of them and `false` in the full clone. If any arm had reported `false`, the run would have been void, because a helper silently ignoring `--depth` would produce a table of full-clone answers labelled shallow. That check is the first thing to copy if you repeat this.

`--depth` is defined by git as a *shallow* clone whose history is truncated to the specified number of commits, and `--single-branch` and `--no-tags` decide which refs and tags are carried alongside it ([git-clone documentation](https://git-scm.com/docs/git-clone)). On the CI side, `actions/checkout` states that only a single commit is fetched by default and that `fetch-depth: 0` is what fetches all history for all branches and tags ([actions/checkout](https://github.com/actions/checkout)). A depth-1 workspace is the default, not an edge case — and the setting also appears as a bare knob in tooling setup guides such as the [Continue CLI cloud agents guide](https://baeseokjae.github.io/posts/continue-cli-cloud-agents-guide-2026/), which shows the value without stating what it costs.

## What the full clone answered

These are the baseline values every shallow arm was compared against:

| Question | Command | Full clone |
|---|---|---|
| Commit count | `git rev-list --count HEAD` | `12` |
| Log lines | `git log --oneline \| wc -l` | `12` |
| All refs | `git log --all --oneline \| wc -l` | `13` |
| File history | `git log --follow -- app.py` | 12 commits |
| Message search | `git log --grep=MARKER06` | `8cc361f commit 06` |
| Pickaxe | `git log -S MARKER03` | `5925832 commit 03` |
| Blame line 1 | `git blame -L 1,1 -- app.py` | `^0357815 2026-01-01` |
| Blame line 9 | `git blame -L 9,9 -- app.py` | `51c57ba8 2026-01-09` |
| Tag list | `git tag` | `v1.0` |
| Describe | `git describe --tags --always` | `v1.0-8-g7d665ce` |
| Old object | `git cat-file -t 0357815` | `commit` |
| Previous commit diff | `git diff HEAD~1 --stat` | 1 file changed, 1 insertion |
| Piped diff | `git diff HEAD~1 --stat \| wc -l` | `2` |
| Three-dot diff | `git diff origin/main...HEAD --stat` | empty, exit 0 |
| Merge base | `git merge-base origin/main HEAD` | `7d665ce…` |
| Shallowness | `git rev-parse --is-shallow-repository` | `false` |

The three-dot row is empty in the full clone for a smaller reason than it first looks: `HEAD` and `origin/main` are the same commit there (`7d665ce`), so the diff compares that commit with itself. `feature` is *not* merged — `git log --all` counts 13 commits against the 12 reachable from `main`, which is the feature commit sitting outside `main`'s history — so this row says nothing about the branch at all. What matters is that the same command exits 0 here and fails in the PR arm below.

## Eleven answers that are wrong and look fine

The table below is the core result; each cell is the value that shallow arm returned. Nine of the eleven rows exited 0 in every arm and wrote nothing to stderr. One more row, the piped diff, also exited 0 but still wrote its `fatal:` line to stderr, so exit status and stderr have to be read separately rather than as one signal. The remaining row contains the only cell in the table that is not exit 0: the `pr` arm's blame on line 9, shown for completeness and footnoted below as a branch-content artefact rather than a twelfth silent answer.

| Question | `depth1` | `ci` | `pr` | `pr_all` |
|---|---|---|---|---|
| `rev-list --count HEAD` | 1 | 1 | 1 | 1 |
| `log --oneline \| wc -l` | 1 | 1 | 1 | 1 |
| `log --all --oneline \| wc -l` | 1 | 1 | 2 | 3 |
| `log --follow -- app.py` | 1 commit | 1 commit | 1 commit | 1 commit |
| `log --grep=MARKER06` | empty | empty | empty | empty |
| `log -S MARKER03` | `7d665ce` (commit 12) | `7d665ce` | `4b95551` | `7d665ce` |
| `blame -L 1,1` | `^7d665ce 2026-01-12` | `^7d665ce 2026-01-12` | `^4b95551 2026-01-20` | `^7d665ce 2026-01-12` |
| `blame -L 9,9` | `^7d665ce 2026-01-12` | `^7d665ce 2026-01-12` | exit 128 | `^7d665ce 2026-01-12` |
| `git tag` | empty | empty | empty | `v1.0` |
| `git describe --tags --always` | `7d665ce` | `7d665ce` | `4b95551` | `7d665ce` |
| `diff HEAD~1 --stat \| wc -l` | `0` | `0` | `0` | `0` |

Read the first two rows as an agent would. "How many commits does this branch carry?" gets `1`. "Did this file change recently?" gets one commit from `--follow`, which reads as *the file was added once and never touched*. "When was this behaviour introduced?" gets `7d665ce`, a real commit with a real message, and the pickaxe exit code is 0. "Which release is this?" gets a bare hash where the full clone says `v1.0-8-g7d665ce`.

The `git tag` row is the one place the arms disagree for a reason other than depth: `pr_all` was cloned without `--no-tags`, so it carries the tag while the others do not. The `--all` counts differ for the same kind of reason — each arm holds a different set of refs (1, 1, 2, 3) — so the number is not a single "depth effect", it is the visible ref census of that particular clone. Both are reported as measured rather than collapsed into one delta.

The `pr` arm's blame failure on line 9 is not a depth effect either: the `feature` branch's `app.py` has five lines, so asking for line 9 is an out-of-range request and git says so. It is excluded from the silent count and footnoted here so the row is not counted as a twelfth silently wrong question.

## Why blame names the truncation commit

Boundary attribution is the sharpest form of the problem because the answer is not merely incomplete, it is confidently misattributed. Git documents the marker: in blame output, commits marked with a caret are boundary commits, and lines that have not changed since the range boundary are blamed for that boundary commit ([git-blame documentation](https://git-scm.com/docs/git-blame)). The caret is right there in the output:

```
^7d665ce (Fixture Author 2026-01-12 1) line_01 = 'MARKER01'
```

Against `0357815` (2026-01-01) in the full clone. Nothing is hidden — but nothing flags it either. The distinguishing character is one `^` at the start of a line, inside stdout, while exit status is 0 and stderr is empty. A human scanning a blame view tends to notice that every line shares one commit and grows suspicious. A model reading a tool result has no reason to: the string has the shape of an answer. That asymmetry is the whole argument for treating this as an agent-operations problem rather than a git curiosity, and it is why a provenance workflow that consumes blame output — like the one in [trace-file-lineage-agent-provenance-2026](https://baeseokjae.github.io/posts/trace-file-lineage-agent-provenance-2026/) — can run end to end inside a depth-1 workspace and return a complete, wrong lineage.

## Four loud failures, one of them piped away

Not everything is silent. Four questions returned a non-zero exit in at least one arm — eleven question/arm cells in total, because the first two fail in every shallow arm:

- `git cat-file -t <old sha>` — exit 128, `fatal: git cat-file: could not get object info`, in all four shallow arms.
- `git diff HEAD~1 --stat` — exit 128, `fatal: ambiguous argument 'HEAD~1': unknown revision or path`, in all four shallow arms.
- `git diff origin/main...HEAD --stat` — exit 128, `fatal: origin/main...HEAD: no merge base`, in the `pr` arm only.
- `git merge-base origin/main HEAD` — exit 1 with empty output, in the `pr` arm only.

Those are ten cells across four questions. The eleventh loud cell is the `pr` arm's `git blame -L 9,9` at exit 128 (`fatal: file app.py has only 5 lines`), the branch-content artefact footnoted above — it counts toward the loud total even though it is not a depth effect.

The first two are honest. The second two are the interesting pair, because the PR arm is the shape a review agent runs: a branch cloned at depth 1 plus `main` fetched at depth 1. The two tips share no reachable ancestor in the truncated graph, so the three-dot form — the form git documents as diffing from the merge base of the two commits ([git-diff documentation](https://git-scm.com/docs/git-diff)) — has no base to diff from. The command is correct, the repository is not, and the error names the repository rather than the configuration.

Only one of these four was measured in piped form, and it is the one that matters least on its own: `git diff HEAD~1 --stat | wc -l` printed `0` and exited 0 in every shallow arm, while the `fatal:` line still went to stderr. A harness that records the pipeline's exit status — the ordinary shell behaviour, where the status belongs to the last command — sees a successful step with an empty diff and concludes that nothing changed. The three-dot command was recorded unpiped, where it fails loudly; the pipeline hazard it shares is the same one this row demonstrates, but the matrix does not claim a second piped measurement. This is the general exit-status failure class measured in [agent-tool-exit-status-false-success-2026](https://baeseokjae.github.io/posts/agent-tool-exit-status-false-success-2026/), applied to one specific question whose answer changes shape under truncation: "no files changed" and "I cannot see the parent commit" produce identical bytes.

## The one question that tells the truth

`git rev-parse --is-shallow-repository` answered `true` in all four shallow arms and `false` in the full clone, with exit 0 everywhere. It was the only question in the matrix that reported the workspace's actual condition rather than a plausible value derived from it.

That is a real signal, and it is also the reason this problem is cheap to fix and easy to miss. The truthful question exists, is one command long, and is already installed. But it is truthful only when asked, and nothing in the eleven wrong answers advertises that it should be asked. An agent that opens with `git log --oneline` and sees one commit has no in-band reason to run a second command to check whether one is the whole story.

## Repair, measured on the fixture

The repair sequence was run on the `ci` arm, with `.git` byte counts taken before and after each step. Starting state: shallow `true`, count `1`, blame line 9 attributed to `^7d665ce`, no tags, `describe` a bare hash, `origin/feature` absent, `.git` at 28,951 bytes.

| Step | Restored | `.git` growth |
|---|---|---|
| `git fetch --unshallow` | shallow `false`, count `12`, blame line 9 → `51c57ba8 2026-01-09` | 3,230 bytes |
| `git fetch --tags --depth 1 origin` | tag `v1.0`, `describe` → `v1.0-8-g7d665ce` | 338 bytes |
| `git fetch origin '+refs/heads/*:refs/remotes/origin/*'` | `origin/feature` → `4b95551` | 540 bytes |

Three things are worth separating here. First, `--unshallow` restores commit history and nothing else: after it ran, the tag was still missing, `describe` still printed `7d665ce`, and `origin/feature` was still absent because the arm was cloned with `--single-branch`. Git's own documentation describes `--unshallow` as converting a shallow repository to a complete one and removing the limitations of shallow repositories ([git-fetch documentation](https://git-scm.com/docs/git-fetch)); what it does not do is widen the refspec you cloned with. Second, tags need their own fetch. Third, a single-branch clone stays single-branch until you fetch another refspec explicitly.

The byte figures are fixture-scale — a 12-commit repository with one small text file — and they are not an estimate for a real repository. They are also a single-run measurement: an independent rerun of the same script on the same host and git version produced 3,242, 350 and 540 bytes for the same three steps, so read the deltas as varying by a few dozen bytes with object packing and index writes rather than as fixed constants. A production history is larger by orders of magnitude, and the honest statement is that unshallowing costs whatever the missing history weighs and nothing here predicts that number. What transfers is the ordering and the gaps, not the arithmetic.

The full repair also has a cheaper cousin: if a workspace only needs history for the questions being asked, `--deepen` fetches a bounded number of commits from the current boundary rather than all of it. That was not measured here, and the matrix covers only the two extremes: one commit, or everything.

If the workspace is created by a worktree tool rather than a clone — the setup described in [claude-code-worktrees-guide-2026](https://baeseokjae.github.io/posts/claude-code-worktrees-guide-2026/) — the same question applies one level earlier, because a worktree shares the object database of the repository it was created from, and that repository may itself have been cloned shallow. The exposure argument in [zcode-glm-coding-agent-git-history-leak-2026](https://baeseokjae.github.io/posts/zcode-glm-coding-agent-git-history-leak-2026/) asks what a vendor can take out of a workspace; this article asks the inverse, what the workspace can answer at all, and the two failures are complementary rather than the same.

## Four assertions for your own harness

Each of these is one command or one code path, and each is checkable in a minute:

1. **The agent can tell whether its workspace is shallow.** Run `git rev-parse --is-shallow-repository` at session start and put the result in the tool context. A `true` is not an error; it is a limit the model should know about before it starts asking historical questions.
2. **A history answer is never accepted from a pipeline exit code.** `git log --oneline | wc -l`, `git diff … | wc -l` and every other piped form report the filter's status. Either read the producer's status explicitly or refuse to treat a pipeline as a success signal for git.
3. **Blame and pickaxe are checked against the boundary commit.** If blame returns the same commit for every line, or the commit it returns is the oldest commit the workspace has, treat the attribution as unresolved rather than as an answer. The caret prefix is the machine-readable form of the same evidence.
4. **The diff base is a merge base, not a fetched branch tip.** A three-dot diff in a depth-1 PR workspace can fail with `no merge base`; a two-dot diff against a depth-1 `origin/main` silently compares against the wrong commit. Fetch enough of both sides to have a real ancestor, or state in the result that the base is a tip.

## Limits, and what this does not say

One fixture: twelve commits, one file, one tag, one branch, no merges, no renames. `--follow` across a rename was not exercised, and real repositories have both. Everything was measured on git version 2.43.0, and error text and exit codes are version-specific; do not generalise the exact strings beyond it. The byte costs are fixture-scale and explicitly not a real-repository estimate. The `pr` arm's blame row is a branch-content artefact, not a depth effect, and is excluded from the count. The `pr_all` arm retained its tag because it was cloned without `--no-tags`, which shows that tag visibility depends on clone flags as well as depth.

No agent harness was instrumented and no model was run. The evidence is what git returns to a subprocess — exit code, stdout, stderr — not what a particular model then concluded from it. The claim that an agent is worse off than a human is an argument about how each reads the same bytes, not a measured difference in outcomes.

The fixture, the matrix and the run manifest are published so the matrix can be repeated:

- [shallow_workspace_matrix.py](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-workspace-shallow-clone-history-2026/shallow_workspace_matrix.py) — stdlib only, no network, no model, no service.
- [matrix_raw.json](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-workspace-shallow-clone-history-2026/matrix_raw.json) — all 80 rows with per-repeat exit codes, stdout and stderr, plus the repair byte counts.
- [manifest.json](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-workspace-shallow-clone-history-2026/manifest.json) — hashes, git version and the shallow-confirmation record.

The run took 6.47 seconds from clone to repair on one host, and the whole matrix is small enough to run in a pre-commit check on your own harness.
