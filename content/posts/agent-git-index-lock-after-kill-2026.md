---
title: "One Killed Git Command and Every Later Commit Fails: The Lock File Your Agent Left Behind"
date: 2026-12-21T02:15:00+00:00
description: "A harness timeout kills a git write, and from then on every write in that workspace fails with 'Unable to create index.lock: File exists' while status and log still work. Measured kill matrix, the per-worktree lock path, what the usual probes do and do not show, and a probe-before-delete recovery script."
draft: false
tags:
  - git index.lock
  - agent harness timeout
  - git lock file stuck
  - killed git commit
  - git worktree lock
  - coding agent workspace recovery
  - SIGKILL cleanup
schema: schema-agent-git-index-lock-after-kill-2026
cover:
  image: /images/agent-git-index-lock-after-kill-2026-presentation.png
  alt: "Timeline of a git add: the index lock is created, a SIGKILL marker lands before the index write completes, and the file stays on disk. Below it, the next git add fails with 'Unable to create .git/index.lock: File exists' while git status and git log both exit 0."
  caption: "The lock outlives the process, and read-only commands keep working, so a health check that only reads state passes."
  relative: false
  hidden: false
images:
  - /images/agent-git-index-lock-after-kill-2026-presentation.png
lastmod: 2026-12-21T02:34:00+00:00
---

A coding harness gives a git command a time limit. The limit expires, the process is killed, and the harness records a timeout and moves on. Some minutes later the agent tries to commit and gets this:

```
fatal: Unable to create '/work/repo/.git/index.lock': File exists.

Another git process seems to be running in this repository, e.g.
an editor opened by 'git commit'. Please make sure all processes
are terminated then try again. If it still fails, a git process
may have crashed in this repository earlier:
remove the file manually to continue.
```

Every later write fails the same way. Nothing is running. `git status` and `git log` still exit 0 and print sensible output, so a health check that only reads state reports the workspace as fine while the write path is dead. The retry in the next turn fails identically, which makes it look like a property of the repository rather than the residue of an unrelated timeout twenty minutes earlier.

This is not the same failure as a lock two agents fight over. In [nightly agent scheduler overlap](/posts/nightly-agent-scheduler-overlap-2026/) the lock is a guard the operator adds — flock, a PID file, a sticky directory — and the question is whether the job ran twice. Here the lock is created by git itself, no operator asked for it, and the question is why no command can write any more. The damage is not a duplicate execution; it is a dead commit path that survives restart, retry and a fresh `git status`.

## Where the lock actually lives

Git builds the error string in `lockfile.c` — "Unable to create '%s.lock'" — which is why the message names only a path. The lock itself is taken by the tempfile layer: `tempfile.c` opens it with `O_RDWR | O_CREAT | O_EXCL | O_CLOEXEC`, registers `atexit(remove_tempfiles_on_exit)` and `sigchain_push_common(remove_tempfiles_on_signal)`, and rolls the file back on that cleanup path when the owning process exits. Removal therefore depends on an exit the process controls: [lockfile.c](https://raw.githubusercontent.com/git/git/v2.43.0/lockfile.c), [tempfile.c](https://raw.githubusercontent.com/git/git/v2.43.0/tempfile.c), and [signal(7)](https://man7.org/linux/man-pages/man7/signal.7.html) for the fact that SIGKILL and SIGSTOP cannot be caught, blocked or ignored.

That last sentence is what the [crash-restart write-up](/posts/agent-crash-restart-step-replay-2026/) establishes for the loop: SIGKILL skips cleanup handlers, so the restart replays a step. It never inspects what git left on disk. This article is that residue.

One correction to the usual story, and it matters for where you put the timeout: the index lock is not held while a `pre-commit` hook runs. In a 40-file fixture (baseline `ls-files` 41) with a hook that slept 6 seconds, ten kills across five signal variants (two repetitions each) never found a lock on disk, and the next `add` and `commit` succeeded in all ten. That is a negative result on a small repository, so it says the hook is not where the lock is held, not that a commit killed in a hook is safe at any size. The window that hurts is the index write itself — `git add`, and the index-refresh step inside `git commit` — where the lock is taken before the index is rewritten and released after.

## The kill matrix, as measured

All of this ran on git 2.43.0, Linux 7.0.0-1020-oracle, a filesystem that `stat -f` reported as ext2/ext3, in a fresh `git init` inside a scratch directory. The window was widened by giving the repository a large index, so the index write takes milliseconds instead of microseconds. Every record that captured a size recorded zero bytes; the worktree catch recorded only a path and its timestamp, no size. The lock appeared within single-digit milliseconds of process start: the 6,000-file kill sampled it at 1.2 ms and fired at 3.7 ms, the 2,500-file poll-then-signal trials caught it between 1.63 and 4.49 ms, and the worktree kill caught it at 2 ms.

| Arm | Fixture | Result |
| --- | --- | --- |
| SIGKILL while the index lock is held | 6,000 tracked files, 1 trial | killed process exit -9; `index.lock` still present (0 bytes) after exit; `HEAD` unmoved; next `git add` exit 128 naming the path; next `git commit` exit 128 naming the path; `git status --porcelain` exit 0; `git log` exit 0 |
| `timeout -s KILL 0.05 git add -A` | 2,500 tracked files, 2 trials | wrapper exit -9 both times; `index.lock` still present both times; next `git add` exit 128 both times |
| SIGTERM, SIGINT, SIGTERM-then-SIGKILL at the index write, poll-then-signal | 2,500 tracked files, 8 trials | the signal landed after the write finished in all 8: add exit 0, `HEAD` moved, no lock left — cleanup behaviour in the write is unmeasured (note below) |
| SIGKILL while a `pre-commit` hook sleeps 6 s | 40 files (baseline `ls-files` 41), 10 trials | no lock after exit, 10 of 10; next add and commit succeeded, 10 of 10 |

That third row is the honest gap. Poll-then-signal — watching for the lock and calling `kill` the moment it appears — was tried eight times at 2,500 tracked files, two trials for each of SIGKILL, SIGTERM, SIGINT and SIGTERM-then-SIGKILL. Every trial ended with the add completing and exiting 0, `HEAD` moved and no lock left behind: the signal arrived after the write had already finished. The window measured under five milliseconds, and a supervisor that has to observe the file, decide and call `kill` is slower than that, so these trials say nothing about what SIGTERM or SIGINT do inside the write. The arm that does work arms the timer before `exec`, which is exactly what `timeout -s KILL` does; it left the lock both times.

The practical reading: polling for the lock and killing on sight does not reproduce the failure reliably, because you cannot win that race. A harness timeout kills the process at an arbitrary point and leaves the lock whenever the deadline lands inside the index write. On a small repository that window is short, so the failure is intermittent — which is why it reads as mysterious rather than as a bug you can schedule.

## Which command leaves which file, and where

`git add` and `git commit` take the index lock. `git gc` takes `gc.pid` in the git directory plus a ref lock, so a workspace sweep for `*.lock` alone misses it. The location is the part that breaks recovery by recipe, because it is not where most people look.

In a normal repository the path is `.git/index.lock` under the worktree. In a linked worktree created with `git worktree add`, the worktree's own `.git` is a file containing a pointer — `gitdir: /work/repo/.git/worktrees/wt1` — and the index lock is written under the common directory at `/work/repo/.git/worktrees/wt1/index.lock`. The [git-worktree documentation](https://raw.githubusercontent.com/git/git/v2.43.0/Documentation/git-worktree.txt) describes that layout: per-worktree administrative files including HEAD and the index live under `$GIT_COMMON_DIR/worktrees/<id>/`, and `git worktree` is documented at [git-scm.com/docs/git-worktree](https://git-scm.com/docs/git-worktree).

The consequence was measured directly. After a SIGKILL inside the index write in that worktree, the lock was present at `.../worktrees/wt1/index.lock`, and the main repository also carried its own `.git/index.lock` from an earlier arm. Running `rm -f .git/index.lock` from inside the worktree exited 0 — `rm -f` on a path that resolves to a regular file named `.git` does nothing useful — and the next `git add` still failed with exit 128, naming the worktree path. A `find` rooted at the worktree's working directory will not reach the common directory either, because the common directory is outside it.

This is why the failure shows up so often around parallel agents. The [Claude Code worktrees guide](/posts/claude-code-worktrees-guide-2026/) and the [Cursor worktrees guide](/posts/cursor-worktrees-parallel-agents-2026/) both recommend worktrees for parallel work; their text mentions locks once and three times respectively, and never `index.lock`. The layout they recommend is the one where the lock is hardest to find.

## Telling a stale lock from a live one

The message gives you a path and nothing else — no PID, no age, no owner. What a harness can inspect is thin:

- `ls -l` shows a zero-length file. The age you compute from its mtime is the age of the lock, not the age of the crash, and it will not tell you whether a writer is inside it right now.
- `lsof <path>` and `fuser <path>` are the obvious probes. The detection block sampled the lock at 1.8 ms — zero bytes, no `/proc` fd holder — and `lsof` then took 103.9 ms to return, with `fuser` 8.3 ms after that, so by the time either command produced output the 33.8 ms write had finished: lsof exited 1 with `No such file or directory`, fuser with `does not exist`. Those runs are evidence about timing, not about liveness, and I have no clean run of either tool against a write that was verifiably still in progress. The descriptor scan is the one liveness signal that did land: empty at 1.8 ms on the short write, and it returned the holder PID on the longer write in the force-removal trial below. Absence of a visible fd is not proof that the lock is stale.
- `/proc/<pid>/fd` scanning finds a holder only while the descriptor is open, which is a sub-window of the whole lock lifetime.
- `git status` and `git log` succeed either way, so they cannot serve as the liveness check.

The only sound signal is process-level and belongs to the harness: is any git process still alive with this repository as its working directory, and is it inside its deadline. Anything read from the file itself is a guess.

## The dangerous shortcut: deleting a live holder's lock

Deleting the file is safe when nobody holds it and unsafe when somebody does, and the difference was measured. In a 5,000-file fixture, a first `git add -A` was caught inside the index write, its PID confirmed through `/proc/<pid>/fd`, its lock unlinked, and a second writer started:

| Step | Result |
| --- | --- |
| second `git add fnew_live.txt` | exit 0 — admitted, because the lock was gone |
| second `git commit -m second` | exit 128, `fatal: unable to write new index file` |
| first writer | exit 0 |
| `git status --porcelain` afterwards | both `M  f00001.txt` and `A  fnew_live.txt` staged |
| `git log --oneline` | one commit, the baseline |
| `git fsck` | exit 0 |

Two writers ended up interleaved into one index with no commit, and the repository still passed `git fsck`. That is the shape of the hazard: not a crash, an inconsistent index that looks healthy until somebody stages against it. So "delete the lock and retry" is correct only when the lock is dead, and it cannot be applied blindly as the first move by a retry loop — which is what an agent does by default. A retry here also cannot duplicate a side effect the way [retry handling](/posts/agent-tool-retry-duplicate-side-effects-2026/) warns about, because it never reaches the index; the failure mode is a blocked path, not a repeated write. It is also not an exit-code problem in the sense of [false-success reporting](/posts/agent-tool-exit-status-false-success-2026/): the killed command's status is honest, and the lie is in the command after it.

## A recovery step that probes first

The protocol the measurements support has three steps: refuse if a holder exists, delete only when none does, then assert that the repository is usable. The first version of this script trusted the `/proc/<pid>/fd` scan alone. Run against a lock recorded under `while_held` — the state where a write is expected to be in progress — it deleted the file instead of refusing, and the canary `git status` then exited 0. The record's `ls-files` output tail held 132 path lines against 137 before the crash, but both numbers are line counts of the last 1,200 characters of a 2,500-file listing — the same truncation that makes the recorded entry counts invalid elsewhere in these runs — so they are artefacts and say nothing about lost index entries. That record does not capture the holder PID, a second writer or the index contents, so it is not a second measurement of the interleaving in the force-removal table above — but it is a deletion that happened during a write, followed by a canary that passed anyway. The process check is the load-bearing part; the descriptor scan is a bonus that is often empty, so a script without the process check is a faster way to damage the index, not a safer one.

```bash
#!/usr/bin/env bash
# recover-index-lock.sh <worktree-or-repo-path>
set -u
repo=$(git -C "$1" rev-parse --absolute-git-dir) || exit 1
lock="$repo/index.lock"
[ -e "$lock" ] || { echo "no lock"; exit 0; }

# 1. Refuse while any git process is still working in this repository.
holders=$(for p in /proc/[0-9]*; do
  for fd in "$p"/fd/*; do
    [ "$(readlink -f "$fd" 2>/dev/null)" = "$lock" ] && echo "${p#/proc/}"
  done
done | sort -u)
busy=$(pgrep -af "git .*$1" | grep -v recover-index-lock | wc -l)
if [ -n "$holders" ] || [ "$busy" -gt 0 ]; then
  echo "REFUSING: live holder ${holders:-pid(s) matching git in $1}"; exit 2
fi

# 2. Delete a dead artifact, and say what was removed.
before=$(stat -c '%s bytes, mtime %y' "$lock")
rm -f "$lock"
echo "removed $lock ($before)"

# 3. Assert usability, not just absence.
git -C "$1" status --porcelain >/dev/null || exit 3
echo "ls-files: $(git -C "$1" ls-files | wc -l)"
```

Step 3 matters more than it looks: on a linked worktree, `git -C <worktree> rev-parse --absolute-git-dir` resolves the worktree's own git dir — the private sub-directory under the common dir, `.git/worktrees/<id>`, which is where git puts the index and its lock — and that is how the script finds a lock that `rm .git/index.lock` misses. `--git-common-dir` answers a different question and returns the shared directory, so it would send the check to the wrong path; the flag meanings are in the [git-rev-parse documentation](https://raw.githubusercontent.com/git/git/v2.43.0/Documentation/git-rev-parse.txt). Compare the `ls-files` count against what you expect before the crash; a mismatch means you are looking at a partially written index, and the next move is a re-add rather than a commit.

## What the harness should do instead

- Arm the deadline before `exec`, never poll and kill. `timeout -s KILL` reproduced the failure 2 of 2 times at 2,500 files; poll-then-signal landed no signal inside the write in 8 of 8 attempts at the same fixture size. If your runner implements timeouts by watching the process from Python, your effective deadline is the write duration plus your polling latency, and the kill lands after the lock is already gone.
- Treat the workspace lock as start-of-run state, not an error to retry. Sweep `<git-dir>/index.lock` and `<git-dir>/*.lock` once when the workspace is claimed, before the agent's first command, and log what was removed.
- Do not treat a passing `git status` as proof the workspace works. A canary commit on a throwaway branch, or a `git add` of a scratch file followed by `git reset` of that path, exercises the write path the harness depends on.
- If you must escalate signals, escalate on evidence: SIGTERM is catchable and is the only variant here that could plausibly let git clean up, but none of the eight poll-then-signal attempts delivered it inside the write, so its cleanup behaviour there is unobserved rather than safe. Treat "SIGTERM then SIGKILL is safe" as unverified on your git build rather than as advice from this table.

## What this does not establish

The measurements on one filesystem with git 2.43.0 are thinner than the tables look. The 6,000-file kill, the worktree kill and the force-removal arm are one trial each; the repeated arms are the hook kills (ten trials), the poll-then-signal attempts (eight) and the `timeout -s KILL` wrapper (two). The bare-repository layout, `git update-ref` and `git config` were run, but no lock was captured at 5 ms polling, so their lock placement is inconclusive rather than measured. `lsof` and `fuser` were never run against a lock that was verifiably still being written. Index entry counts from the force-removal arm are not quoted because the recorded field was truncated and is not trustworthy.

The claim that survives all of that is narrow, and it is the one worth acting on: a SIGKILL inside git's index write leaves a zero-length lock file that blocks every subsequent write while read-only commands keep working, the message names no owner, and in a worktree the file sits outside the directory the reader is standing in. The [shared-workspace collision case](/posts/agent-scratch-dir-collision-2026/) is the other way to get two writers into one index; this is the way to get one dead one. And the [timeout orphan-process write-up](/posts/agent-tool-timeout-orphan-process-2026/) covers the cases where something survives the kill — here nothing survives, the file is the entire failure, and "find the surviving process" finds nothing to kill.
