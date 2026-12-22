---
title: "The Gate Said Clean: Six git Checks That Cannot See What Your Agent Wrote (2026)"
date: 2026-12-21T13:36:00+00:00
description: "A six-state fixture on one Linux host with git 2.43.0: git status --porcelain reported four states and nothing at all for two ignored writes, git diff --quiet exited 0 for an untracked, a staged and both ignored files, and a task that wrote an ignored log plus a tracked edit produced a commit with the log missing while the post-commit diff check still exited 0. A two-assertion gate matched the real commit contents in 18 of 18 cells."
draft: false
tags:
  - gitignore
  - git status
  - git diff
  - agent commit gate
  - untracked files
  - verification
schema: schema-agent-commit-gate-blind-spots-2026
cover:
  image: /images/agent-commit-gate-blind-spots-2026-presentation.png
  alt: "Chart titled 'The gate said clean', showing a six-by-six grid whose rows are the six git checks and whose columns are the six file states S1 untracked through S6 negated. git status --porcelain has four green 'seen' cells and two red 'silent' cells for the ignored states; git diff --quiet has two green and four red; git ls-files -o has one green and five red. A footer states that the best single check covered four of six."
  caption: "Coverage matrix from research/evidence/agent-commit-gate-blind-spots-2026/matrixABC-git2.43.0.json, git 2.43.0, three arms."
  relative: false
  hidden: false
images:
  - /images/agent-commit-gate-blind-spots-2026-presentation.png
lastmod: 2026-12-21T13:56:00+00:00
---

An agent finishes a task. The harness runs one command to decide whether anything happened — `git diff --quiet`, or `git status --porcelain | wc -l`, or `git diff --stat` — and the command exits 0. On this fixture that exit code was returned for a file the agent had written and never staged, for a file it had staged, and for two files that were sitting in an ignored directory with the bytes on disk.

This is not the wrong-directory failure measured in [agent-shell-cwd-state-leak-2026](https://baeseokjae.github.io/posts/agent-shell-cwd-state-leak-2026/): that gate inspected a different directory than the one it thought it was in, while this one runs at the repository root it was handed. Nor is it the noisy-diff failure in [agent-write-newline-normalization-2026](https://baeseokjae.github.io/posts/agent-write-newline-normalization-2026/), where the bytes changed more than the intent; here the diff is empty because the write never entered git's view at all. A healthy, writable, up-to-date repository plus a gate in the right place is still not enough when the gate asks a narrower question than "did the artifact enter the commit".

The direct answer from the measurement: no single one of the six checks a harness commonly runs distinguished all six file states. The best of them, `git status --porcelain`, covered four of six and was completely silent for both states where the written path was matched by an ignore rule. `git diff --quiet` reported "no changes" for four of six, including a staged file that was waiting to be committed.

## The fixture: one base commit, six file states

Six repositories were built, one per state, each from a single base commit that contains `tracked.txt`, `src/keep.py` and a committed `.gitignore` holding two lines: `logs/` and `!logs/keep.json`. The base commit is the only commit in each repository; nothing is cloned, nothing touches the network.

| State | What the agent did | Path |
|---|---|---|
| S1 | created a new file, left it untracked | `new_untracked.txt` |
| S2 | created a new file and staged it | `new_staged.txt` |
| S3 | appended a line to a tracked file | `tracked.txt` |
| S4 | deleted a tracked file | `src/keep.py` |
| S5 | wrote into a directory matched by `logs/` | `logs/run.log` |
| S6 | wrote into the same directory under `!logs/keep.json` | `logs/keep.json` |

Each state was measured against six checks, and the whole grid ran three times: 6 states × 6 checks × 3 arms, 108 recorded cells. The three arms agreed on every cell — 36 state/check pairs, one distinct result each. The host reported `git version 2.43.0`, Linux 7.0.0-1020-oracle on aarch64, and a filesystem family that `stat -f -c %T` labels `ext2/ext3` (the ext family report for the host volume, which mounts as ext4).

One setup detail matters and cost the first pass its result: if the ignore file itself is untracked, `git status --porcelain` prints `?? .gitignore` and `git ls-files -o --exclude-standard` prints `.gitignore`, so a gate that is blind to the artifact still shows a line and looks like it saw something. The earlier run that left `.gitignore` untracked is in the recorded matrix; the table below uses the run where the ignore file is committed at the base, as it would be in a repository an agent inherits.

## Matrix A: what each check sees

Line counts are stdout lines; the exit code follows. Every cell that shows 0 lines printed zero bytes on stdout.

| Check | S1 untracked | S2 staged | S3 modified | S4 deleted | S5 ignored | S6 negated |
|---|---|---|---|---|---|---|
| `git status --porcelain` | 1 line, rc 0 | 1, rc 0 | 1, rc 0 | 1, rc 0 | 0, rc 0 | 0, rc 0 |
| `git status --porcelain -uno` | 0, rc 0 | 1, rc 0 | 1, rc 0 | 1, rc 0 | 0, rc 0 | 0, rc 0 |
| `git diff --stat` | 0, rc 0 | 0, rc 0 | 2, rc 0 | 2, rc 0 | 0, rc 0 | 0, rc 0 |
| `git diff --stat HEAD` | 0, rc 0 | 2, rc 0 | 2, rc 0 | 2, rc 0 | 0, rc 0 | 0, rc 0 |
| `git diff --quiet` | 0, rc 0 | 0, rc 0 | 0, rc 1 | 0, rc 1 | 0, rc 0 | 0, rc 0 |
| `git ls-files -o --exclude-standard` | 1, rc 0 | 0, rc 0 | 0, rc 0 | 0, rc 0 | 0, rc 0 | 0, rc 0 |

The non-empty output is short enough to quote whole. `git status --porcelain` returned `?? new_untracked.txt` for S1, `A  new_staged.txt` for S2, `M tracked.txt` for S3 and `D src/keep.py` for S4. `git diff --stat` returned `tracked.txt | 1 +` followed by `1 file changed, 1 insertion(+)` for S3, and `src/keep.py | 1 -` followed by `1 file changed, 1 deletion(-)` for S4, which is why a single-file state counts as two lines. `git ls-files -o --exclude-standard` returned `new_untracked.txt` for S1 and nothing for the other five.

Coverage, counting a state as covered when a check produced output or, for `--quiet`, a non-zero exit:

| Check | States covered | What it missed |
|---|---|---|
| `git status --porcelain` | 4/6 | both ignored states |
| `git status --porcelain -uno` | 3/6 | untracked and both ignored |
| `git diff --stat` | 2/6 | untracked, staged, both ignored |
| `git diff --stat HEAD` | 3/6 | untracked and both ignored |
| `git diff --quiet` | 2/6 | untracked, staged, both ignored |
| `git ls-files -o --exclude-standard` | 1/6 | staged, modified, deleted, both ignored |

The two cells that matter most are S5 and S6, where every one of the six checks was silent with exit 0. A file existed at `logs/run.log` and at `logs/keep.json` — both appear in the commit run's recorded on-disk file list — and no check in the table mentions either.

## Why staging state and ignore rules decide visibility

The staging result is the index-versus-working-tree split, visible in one row. For S2, a new file that was staged and never committed leaves `git diff --stat` empty and `git diff --stat HEAD` with two lines, because the default `git diff` compares the working tree to the index while the `<commit>` form compares it to that commit ([git-diff](https://git-scm.com/docs/git-diff)). A harness that reads `git diff` as "did the agent do anything" therefore gets zero for a file that is one `git commit` away from the branch.

The ignore result is a design decision stated in the status manual: `git status` lists "paths that have differences between the working tree and the index file, and paths in the working tree that are not tracked by Git (and are not ignored by gitignore)", and `-uno` is documented as "Show no untracked files" ([git-status](https://git-scm.com/docs/git-status)). The parenthetical is the blind spot. A path matched by an ignore rule is not reported as untracked, because git has been told it is not a candidate for tracking — and the gate that asks `git status` has no way to tell that decision from an empty directory.

`git ls-files -o --exclude-standard` is the check most likely to be mistaken for the answer, and it covered one state. `--exclude-standard` applies exactly the rules the gate is trying to see through ([git-ls-files](https://git-scm.com/docs/git-ls-files)), so the ignored path is filtered out by the same flag that makes the listing short enough to be a gate. Dropping the flag would list every build artifact in the tree; that variant was not measured and is not recommended here.

## What a clean gate actually commits

The six-state grid is deliberately one change per repository, which hides something: with only an ignored write in an otherwise clean tree, `git add -A` adds nothing, and the commit step exits 1 with `On branch main` and `nothing to commit, working tree clean`. A harness that checks the commit's exit code catches that case. In all three arms it recorded exactly one missing file, `logs/run.log` for S5 and `logs/keep.json` for S6, and the check a harness would run afterwards, `git diff --quiet HEAD`, returned 0 in all 18 cells.

Real tasks rarely change only one file, so the same measurement was repeated with a compound state: the agent wrote the ignored `logs/run.log` and appended a line to the tracked `tracked.txt`, then the harness ran `git add -A` and `git commit -m x`. In all three arms the commit returned 0, `HEAD` listed `.gitignore`, `src/keep.py` and `tracked.txt`, and `logs/run.log` was not in it. `git diff --quiet HEAD` returned 0 afterwards, because the working tree matched the commit that had just been made. `git status --porcelain` printed one line, `M tracked.txt`.

That is the case worth designing against. The repository is in a normal state, the commit is real, the tree is clean, the only status line refers to a file that did land, and the artifact is absent from the branch. A harness reading the status line count sees one change; a harness reading `test -z "$(git status --porcelain)"` sees a failure after the commit and a success before it; a harness reading `git diff --quiet` sees nothing in either case. The agent's summary says the log was written, and it was — on disk, in a directory git was configured to ignore. The next run starts from a commit that does not contain it, and the deployment that copies the branch does not either.

## Where the rule came from

An ignore rule can arrive from a file the agent never opened. `git check-ignore -v` names the supplying file, line and pattern, and the re-run that isolated the three locations recorded:

| Rule location | `git check-ignore -v logs/run.log` |
|---|---|
| repository `.gitignore` | `.gitignore:1:logs/` |
| `.git/info/exclude` | `.git/info/exclude:7:logs/` |
| `core.excludesFile` | `/tmp/.../gate/r3_gx:1:logs/` |

The third location is a file outside the repository, set with `git config core.excludesFile <path>` inside the fixture repository; no user or global configuration was rewritten, and the path is abbreviated in the table while the record holds the full scratch path. The command's own manual describes it as checking "whether the file is excluded by .gitignore (or other input files to the exclude mechanism)" ([git-check-ignore](https://git-scm.com/docs/git-check-ignore)), which is the point: the gate can ask git where the rule came from, but it cannot enumerate the rules it never asked about.

The first provenance pass is worth recording because it failed in an instructive way. It added `logs/` to `.git/info/exclude` and to a `core.excludesFile` path while the repository's `.gitignore` still carried the same line, and `git check-ignore -v` answered `.gitignore:1:logs/` in all three cases. The leftover rule in the higher-precedence file made every location look like the repository file. That pass is in the recorded matrix and is not used for the table above; the table is the re-run that removed the earlier rule first.

The negation is the other half of the story. With `logs/` and `!logs/keep.json` both in the committed `.gitignore`, `git check-ignore -v logs/keep.json` printed `.gitignore:1:logs/` — the parent rule, not the `!` line — and `--no-index` gave the same answer; `git status --porcelain logs/keep.json` and `git ls-files -o --exclude-standard` both printed nothing. The manual states the reason directly: "It is not possible to re-include a file if a parent directory of that file is excluded" ([gitignore](https://git-scm.com/docs/gitignore)). The negation cannot rescue the path, and the gate cannot see the difference between a rule that excludes a file and a rule that excludes its directory.

## The gate that matched the commit in 18 of 18 cells

Two assertions replace the single check. Both run after the agent's own `git add -A` and commit, from the repository root the agent was given, and both read `HEAD` rather than the working tree.

1. The artifact is in the commit. `git ls-tree -r --name-only HEAD` contains the path the agent claims to have written. For a reported deletion the assertion inverts: the path is absent from `HEAD` and present in the base commit.
2. The commit is real. `git diff --quiet <base> HEAD` exits 1, meaning the commit differs from the base commit.

Run over the same six states and three arms, with the deletion variant applied to S4, the pair agreed with the actual commit contents in 18 of 18 cells:

| State | Path in `HEAD` after commit | Assertion 1 | Assertion 2 | Gate | Correct verdict |
|---|---|---|---|---|---|
| S1 untracked | yes | pass | pass (rc 1) | pass | pass |
| S2 staged | yes | pass | pass (rc 1) | pass | pass |
| S3 modified | yes (changed) | pass | pass (rc 1) | pass | pass |
| S4 deleted | no, absent as intended | pass (inverted) | pass (rc 1) | pass | pass |
| S5 ignored | no | fail | fail (rc 0) | fail | fail |
| S6 negated | no | fail | fail (rc 0) | fail | fail |

The index-based form of assertion 1 is a trap of its own: `git ls-files --error-unmatch <path>`, the probe recorded in the rule-provenance run and the command used in the deletion case below, reads the index, and the index is not the commit. A run whose commit failed can still have the artifact staged, so that probe exits 0 while `HEAD` does not contain the path; the `git ls-tree -r --name-only HEAD` form in the rule above avoids it by reading the commit. Assertion 2 alone is the same trap in a different form: the six-state pre-commit probe ran `git diff --quiet HEAD` before the commit and got rc 1 for S1 through S4 and 0 for S5 and S6, while the same check after the commit returned 0 in all 18 cells of the single-state commit run, because a successful commit makes the working tree match `HEAD` even when the artifact is absent. The verdict of a working-tree check therefore depends on when it runs, which is why the pair above compares `HEAD` to the base commit instead.

The deletion cell is the one that needs saying out loud, because the obvious form of assertion 1 is wrong there. `git ls-files --error-unmatch src/keep.py` exits 1 after a correct deletion, so a blanket "the path must be tracked" rule turns a correct outcome red. The measured pair with the inversion is green for S4; the unmodified pair recorded in the same run was red for S4, which is why the deletion branch is written into the rule rather than left to the reader.

## Five decisions for a harness author

These are decisions, not commands to paste, and each one changes a verdict in the matrix.

1. Which directory does the gate run in? It must be the repository root handed to the agent, and it must be recorded in the result. A gate that runs elsewhere and a gate that asks the wrong question are additive failures; fixing one does not detect the other ([agent-shell-cwd-state-leak-2026](https://baeseokjae.github.io/posts/agent-shell-cwd-state-leak-2026/)).
2. Does the gate name the path it expects, or ask whether anything changed? "Anything changed" is answered by a status line for a tracked edit in the same tree, even when the artifact is missing.
3. Does it read `HEAD` or the working tree? Compare the commit to the base commit; a working-tree comparison returns clean as soon as the commit succeeds.
4. Does it handle a deliberate deletion as absence, and distinguish that from a write that never landed?
5. When it fails, does it say which rule swallowed the path? `git check-ignore -v <path>` answers that in one line and turns "nothing changed" into a file, a line number and a pattern.

## What this does not show

Six checks, six states, one host, one git version, one fixture per state. The claim is about these six checks, not about git as a whole: `git status --ignored`, `git add --dry-run` and `git check-ignore --stdin` were deliberately outside the matrix, and their absence is not evidence that no single command could work. The compound state uses one tracked edit and one ignored write; other mixtures were not measured. The ignore-rule provenance covers three locations and one path; rules from a parent directory above the repository were not exercised. The filesystem label is what `stat -f -c %T` reported for the fixture directory, not a claim about the host's mount options.

Even a green gate proves only that the artifact is in the commit, not that it is correct. A file that landed with its bytes rewritten is still in the commit, which is the failure measured in [agent-write-newline-normalization-2026](https://baeseokjae.github.io/posts/agent-write-newline-normalization-2026/); a history that cannot answer what the commit contains is a third question ([agent-workspace-shallow-clone-history-2026](https://baeseokjae.github.io/posts/agent-workspace-shallow-clone-history-2026/)); and a side effect that is not a file at all needs its own check rather than a diff ([agent-tool-retry-duplicate-side-effects-2026](https://baeseokjae.github.io/posts/agent-tool-retry-duplicate-side-effects-2026/)).

## Files and related reading

The fixture script, the six-check grid, the rule-provenance re-run, the two-assertion verification and the compound-state run are in this article's evidence directory: [method.py](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-commit-gate-blind-spots-2026/method.py), [method-b2.py](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-commit-gate-blind-spots-2026/method-b2.py), [matrixABC-git2.43.0.json](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-commit-gate-blind-spots-2026/matrixABC-git2.43.0.json), [matrixA-arms1-3.json](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-commit-gate-blind-spots-2026/matrixA-arms1-3.json), [matrixB2-ruleprovenance.json](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-commit-gate-blind-spots-2026/matrixB2-ruleprovenance.json), [gate-verification.json](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-commit-gate-blind-spots-2026/gate-verification.json) and [compound-commit.json](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-commit-gate-blind-spots-2026/compound-commit.json). Both method scripts build their fixtures from scratch in a scratch directory and were run with git 2.43.0; nothing in them needs network access.
