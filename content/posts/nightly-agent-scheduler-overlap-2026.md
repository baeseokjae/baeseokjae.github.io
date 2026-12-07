---
title: "Why Your Nightly Agent Ran Twice: Scheduler Overlap and Stale Locks (2026)"
date: 2026-12-07T00:00:00+00:00
lastmod: 2026-12-07T00:00:00+00:00
tags:
  - cron
  - systemd timer
  - GitHub Actions
  - scheduler overlap
  - stale locks
  - flock
  - idempotency
  - unattended agents
  - maintenance automation
  - reproducible fixture
description: "Why a nightly coding agent opens two PRs for one upgrade: a five-trial measurement of six lock shapes on one host, and the per-scheduler difference between overlap and repetition."
cover:
  image: /images/nightly-agent-scheduler-overlap-2026-presentation.png
  alt: "Horizontal bar chart of executions per six scheduler ticks for six guard shapes. No guard: 6 executions with 3 running at once. Blocking flock: 6 executions, always serialised. Non-blocking flock, PID file and sticky mkdir: 2 executions each. A 1.6-second TTL mkdir: 4 executions with 2 running at once. The state-keyed marker: 1 execution for a static state and 2 when the target state changed once."
  caption: "Executions per six ticks, job 2.0 s, tick 0.8 s · fixture output from five trials, not a vendor benchmark"
  relative: false
  hidden: false
draft: false
schema: "schema-nightly-agent-scheduler-overlap-2026"
---

One morning there are two pull requests for the same dependency bump, both green, both opened by the same scheduled agent, both touching the same lockfile. Nobody ran anything twice by hand. The scheduler did: the run outlived its interval, the host rebooted and caught up, or the next tick started while the previous one was still working. This post answers the narrow question that follows: which guard stops two copies running at once, which guard stops the job from doing the same work again, and why a lock alone answers only the first one. The evidence is a fixture run on one Linux host — six ticks against a job that outlives its interval, under six guard shapes — plus the documented behaviour of cron, systemd timers and GitHub Actions, which were read but not executed here.

## The direct answer

Two different failures hide behind "it ran twice". Overlap is two copies alive at the same time, which a lock prevents. Repetition is a second copy starting after the first finished and doing the same work again, which a lock does not prevent for a fixed target state. The fixture shows this split cleanly: every concurrency guard, including a correct one, still produced more than one execution per six ticks, while a marker keyed on the target state produced exactly one execution for a static state and exactly two after one state change. If the second PR exists, the guard you need is not a lock. It is a record of what state the work was already done for.

## What each scheduler actually guarantees

The word "scheduler" hides three different contracts, and only one of them is about overlap. cron matches a wall-clock minute and starts a process; it has no idea whether the previous process is still running. systemd activates a unit and will not start a second instance of an already-active unit, but its calendar arithmetic can make it fire again immediately after a long run. GitHub Actions is concurrent by default and leaves overlap control to an opt-in concurrency group. A single sentence like "scheduled jobs can double-run" is therefore true for the wrong reasons in each case, which is why the table below separates the mechanism from the consequence.

| Scheduler | Can overlap? | Can repeat for one state? | Documented basis |
|---|---|---|---|
| cron (cronie) | Yes — a new process per matching minute | Yes — and a repeated local time matches twice at DST fall-back | [crontab(5)](https://man7.org/linux/man-pages/man5/crontab.5.html) |
| systemd timer | No — an active unit is not restarted | Yes — default `DeferReactivation=false` refires immediately when the run outlasts the interval; `Persistent=true` catches up a missed run | [systemd.timer(5)](https://man.archlinux.org/man/systemd.timer.5.en) |
| GitHub Actions schedule | Yes by default | Yes — a concurrency group serialises, the default queue leaves one pending run, `queue: max` queues up to 100 | [GitHub Actions concurrency docs](https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/control-workflow-concurrency) |

Three details in that table are easy to misread. The cron page says that times occurring more than once during a daylight-saving conversion cause matching jobs to be run twice, so a local 01:30 entry is a twice-a-night entry on one night per year in zones that fall back through 01:30. The systemd page says there is no concept of spawning new service instances for an already-active unit, and separately that with the default `DeferReactivation=false` the timer's next elapse is scheduled from the previous trigger time — when the run lasts longer than the interval, that point is already in the past and the timer triggers again the moment the service exits. That is a serialised duplicate, not an overlap, and it is invisible to anything that only watches for two processes at once. GitHub's default queue policy replaces an existing pending run with the newly queued one; `queue: max` keeps up to 100 pending runs that execute one at a time. All three behaviours are documentation, not measurements from this fixture.

The practical consequence is that "check whether the previous run is still alive" is the wrong question on a systemd timer and on a queue-based CI job. Both are designed to keep one instance going. Your duplicate arrives after the first one exits, when there is nothing left to check.

## The fixture: six ticks against a job that outlasts its interval

The fixture is deliberately small and boring. `job.py` is a fake maintenance agent that sleeps 2.0 seconds and writes a PR-shaped JSON artifact whose branch name is derived from the target state and the process ID, appending `start` and `end` events with timestamps and PIDs to `events.jsonl`. `guard.py` is one scheduled tick: it takes the chosen guard, runs the job in the foreground, releases the guard, and exits 3 when it skips. `run_probe.py` fires six ticks 0.8 seconds apart, which guarantees overlap with a 2.0-second job, then repeats the series under each guard shape, runs a five-tick burst at 0.2-second spacing, SIGKILLs the tick wrapper 0.6 seconds into a run for two shapes, points a stale PID file at an unrelated live process, and runs the state-keyed control. The planning run took about 70 seconds on 2 vCPU (`started_utc` 07:44:54Z to `finished_utc` 07:46:04Z in `probe_result.json`); the five replication trials below took 70–72 seconds each, with no model and no network.

In this fixture one execution equals one artifact by construction, because the filename embeds the PID; the artifact is a stand-in for a pull request, and the count of files is not independent evidence of two PRs. The ratio that generalises is run duration to tick interval, not the absolute seconds. The scripts are first-party originals and are linked at the end so you can re-run them.

## Results: five trials, six shapes

Each shape was run five times. The table reports executions per trial, then the observed range, the maximum number of concurrent copies in any trial, and the skipped ticks that the guard itself reported. The job and tick timings are identical across trials; what varies is process scheduling.

| Guard shape | Executions per trial | Range | Max concurrent | Skips per trial | What it keeps |
|---|---|---|---|---|---|
| none (control) | 6, 6, 6, 6, 6 | 6 | 3 | 0, 0, 0, 0, 0 | overlap and repetition |
| flock -n | 2, 2, 2, 2, 2 | 2 | 1 | 4, 4, 4, 4, 4 | prevents overlap only |
| blocking flock | 6, 6, 6, 6, 6 | 6 | 1 | 0, 0, 0, 0, 0 | serialises every request |
| PID file (kill -0) | 2, 2, 2, 2, 2 | 2 | 1 | 4, 4, 4, 4, 4 | liveness guess; stalls on reuse |
| sticky mkdir | 2, 2, 2, 2, 2 | 2 | 1 | 4, 4, 4, 4, 4 | stalls after a crash |
| TTL mkdir (1.6 s) | 4, 4, 4, 4, 3 | 3–4 | 2 | 2, 2, 2, 2, 3 | lets concurrency back in |
| queued burst (5 ticks, 0.2 s) | 5, 5, 5, 5, 5 | 5 | 1 | 0, 0, 0, 0, 0 | serialised duplicates |
| state-keyed, static state | 1, 1, 1, 1, 1 | 1 | 1 | 5, 5, 5, 5, 5 | one run per state |
| state-keyed, one change | 2, 2, 2, 2, 2 | 2 | 1–2 | 4, 4, 4, 4, 4 | one run per state |

Two readings of this table matter more than the individual counts. First, the guards split into two families that are not the same thing: `flock -n`, the PID file, the sticky directory and the TTL directory all cut concurrency, and none of them produced exactly one execution across five trials for a fixed state. Second, the spread within a shape is real. The count depends on when the second tick lands relative to the first run's exit, which is exactly why a lock is not an idempotency guarantee: it changes the timing, not the number of times the work is requested.

## Overlap is not repetition

No guard is the control. Six ticks, six executions, and up to three copies alive at once, because a 2.0-second job cannot absorb a tick every 0.8 seconds. This is the shape that produces two branches and two PRs within the same minute, and it is the easiest to notice because both copies are running while you look.

`flock -n` is the shape most "just add a lock" advice produces. It caps concurrency at one and skips the overlapping ticks, and it still produced two executions per trial: the skipped ticks return immediately, the first run finishes, and a later tick in the same six-tick window finds the lock free and runs the job again. The second execution is not a bug in `flock`; it is the correct behaviour of a concurrency guard receiving a second request for work that is already done. The [flock(1) page](https://man7.org/linux/man-pages/man1/flock.1.html) is explicit that `-n` fails rather than waits, and that `flock` does not detect deadlock and has a limited implementation on NFS and CIFS — both caveats matter for where you put the lock file.

Blocking `flock` is worse for this failure mode, not better. Every tick waits its turn, so six ticks produce six sequential executions, and the five-tick burst at 0.2-second spacing produces five sequential executions with a maximum concurrency of one. Nothing overlaps, which is why a monitoring dashboard that looks for concurrent runs shows a clean bill of health while the repository accumulates five branches for one upgrade. If your CI job uses a queue that serialises runs, this is the shape you already have.

A PID file looks like it solves the liveness question, and it does for the running copy: a tick whose file names a live process skips. The fixture's PID-reuse trial, which points a stale file at an unrelated live `sleep` process, fires a single tick rather than a series: in all five trials that one tick skipped with "pid alive" and executed nothing — a stale file naming a recycled number blocks the job indefinitely. The SIGKILL trial is messier: after the wrapper was killed 0.6 seconds into a run, the file remained, two of the three following ticks skipped with "pid alive", and the third ran. An isolated re-check of the same kill sequence found the number gone immediately after reaping, so recovery is non-deterministic here rather than a rule. That is the honest description of guessing liveness from a number the kernel recycles.

Sticky `mkdir` is the classic mutual-exclusion trick: create a directory, remove it when done. It caps concurrency at one and, in the clean series, behaves like the PID file. Its crash behaviour is the opposite: after SIGKILL of the wrapper the directory stayed behind, and all three following ticks skipped because the directory existed. The job is now stalled, not duplicated, and nothing in the mechanism will clear it. A human or a watchdog has to remove the directory; a stalled nightly job that never runs again is a quieter failure than two PRs, and harder to notice.

The TTL `mkdir` shape trades the stall for a window. With a 1.6-second TTL and a 2.0-second job, a tick that finds the directory older than the TTL removes it and proceeds, so the series produced three or four executions with two running at once: the lock expires while the first copy is still working. A TTL longer than the runtime behaves like the sticky lock until the crash case; a TTL shorter than the runtime is not a lock at all through the critical section. Choosing the TTL is choosing which failure you prefer, and neither choice is idempotency.

## Crash, catch-up and the second run you did not see

The SIGKILL results are worth separating from the concurrency results because they change what the next tick observes. A killed wrapper leaves the guard's on-disk state behind, and whether that state blocks or clears depends on the guard: a directory blocks every later tick until removed, a PID file blocks only while the recorded number resolves to something alive. Neither outcome depends on whether the work actually completed, which is the part that matters. The orphaned job in this fixture finished after the wrapper was killed, so the artifact existed while the guard's state said a run was still in progress.

Schedulers add their own version of this on boot. The systemd page describes `Persistent=true` as storing the last trigger time and triggering immediately on activation if the unit would have run while the timer was inactive, and notes that a calendar timer that elapsed more than once during continuous sleep results in a single activation. That single catch-up run on boot, followed by the normal scheduled run later the same day, is where a duplicate appears in practice — and it is documented behaviour, not something this fixture exercised. The same shape exists on suspend: [crontab entries survive a VM suspend while in-flight processes do not](/posts/machine0-persistent-cpu-gpu-vms-cli/), so the next tick starts fresh against a repository whose half-finished work may or may not have landed. If you deployed a timer from [the free-tier agent setup](/posts/gemini-free-tier-ai-agents-2026/) or a launchd/systemd refresh from [the macOS session manager](/posts/wake-macos-coding-agent-session-manager/), this is the part of that setup you are hardening.

## Daylight saving: a local 01:30 that exists twice

A nightly job is usually written as a local wall-clock time, and a local wall-clock time is not a fixed instant. On 2026-11-01 in America/New_York, 01:30 occurs at 05:30 UTC and again at 06:30 UTC — two distinct instants, computed here with Python's `zoneinfo`, one hour apart. The crontab page's sentence about times that occur more than once causing matching jobs to run twice then applies to any entry that matches the repeated hour. The arithmetic is measured; the double firing is documented cron behaviour and was not observed, because no cron daemon was run for this post. Which clock times are safe therefore depends on the zone, not on the hour you picked: 02:30 is unaffected in America/New_York, which repeats 01:00–02:00, but 2026-10-25 02:30 in Europe/Berlin occurs at 00:30Z and 01:30Z, and 2026-04-05 02:30 in Australia/Sydney occurs at 15:30Z and 16:30Z on 2026-04-04. Moving the job to 03:00 does not settle it either, because Europe/Athens repeats 03:00–03:59 and its 2026-10-25 03:00 falls at 00:00Z and 01:00Z. Every one of those instants was computed with `zoneinfo` and is recorded in [dst-zones-2026-12-07.json](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/nightly-agent-scheduler-overlap-2026/raw/dst-zones-2026-12-07.json). `CRON_TZ` changes which timezone the evaluation uses rather than removing the problem. If the schedule must be exactly once per night, schedule in UTC or key the work on the target state so a second firing is harmless.

## The guard that changes the question

All six guards above answer "may this tick start now". The state-keyed marker answers a different question: "has this target state already been handled, by anyone?" The fixture's control creates a marker file named for the state digest with `O_EXCL`, runs the job, and removes the marker only if the run fails. Six ticks for a static state produced one execution and five skips with "already done for state sha-v1". Six ticks in which the state changed once, at tick three, produced two executions and four skips, one for each state. Across five trials the counts held: one per state, not one per tick.

That result is the whole argument. The marker does not care whether the previous run is alive, whether the host rebooted, whether a queue serialised the ticks, or whether DST matched the same local time twice — a second invocation for the same state finds the marker and exits. The state has to be the thing the work is actually keyed on: a lockfile digest, a commit SHA, or the hash of the files the maintenance job would touch. Two caveats belong with it. If a reviewer rejects the produced change, the marker must be invalidated, or the next state has to differ, otherwise the job will refuse to redo work that was never accepted. And two different states must not collide; deriving the branch name from the state digest rather than from a process or run ID is what makes the PR itself idempotent rather than merely the invocation. That last part is a requirement for the production job, not a property of this fixture, whose artifact name embeds the PID precisely so that every execution is visible in the count.

This is also where a lock-based mindset stops being enough in a wider sense. If two live agents can disagree about what should be done, a lock does not arbitrate the disagreement — the [measured intent conflicts between parallel agents](/posts/foremerge-parallel-coding-agent-intent-conflicts-2026/) are about that layer, not this one. Coordination through leases needs a shared coordinator such as [the cross-agent daemon measured here](/posts/succubus-cross-agent-coordination-2026/); an unattended tick has no such daemon, only the filesystem. And isolating files between agents, as the [Claude Code worktree guide](/posts/claude-code-worktrees-guide-2026/) and the [Cursor parallel-agent setup](/posts/cursor-worktrees-parallel-agents-2026/) do, is a complement to isolating runs, not a substitute.

## A reference wrapper you can drop into a tick

The fixture's control is about fifteen lines. The wrapper below is the version worth scheduling: a non-blocking `flock` so two ticks never overlap inside the critical section, a marker keyed on the target state so a repeat never redoes the work, deletion of that marker on failure so a failed run is retryable, and a consecutive-skip counter that exits 4 after three silent skips so a stalled lock is loud. It is [guarded_tick_reference.py](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/nightly-agent-scheduler-overlap-2026/raw/guarded_tick_reference.py), about forty lines, standard library only.

```python
lock = open(lock_path, "a+")
try:
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
except BlockingIOError:
    ...  # count the skip; exit 4 once it is no longer silent
fd = os.open(marker_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
os.close(fd)
rc = subprocess.run(JOB, shell=True, timeout=TIMEOUT).returncode
if rc != 0:
    os.unlink(marker_path)
```

The excerpt is the control flow, not the whole file; take the linked file for the argument handling and counter. It was checked on this host against a trivial job: the first invocation exited 0 and wrote its artifact, an immediate second invocation exited 3 with the marker present, a job exiting 7 left no marker so the next tick ran again, and a lock held by another process with the skip counter already at two exited 4. What it does not do is decide your state digest for you, and it does not clear a stale lock file — a `flock` is released by the kernel when the process dies, which is why it is preferred over a directory for the concurrency half.

## Checklist before you schedule it

- Decide what "the same work" means, and derive a digest from it: lockfile hash, commit SHA, or a hash of the files the job edits. Put that digest in the marker name.
- Put the guard inside the job entrypoint, not in the cron line or the timer unit. The scheduler will keep invoking; the job has to refuse.
- Use a non-blocking lock for overlap and treat exit 3 as normal, then alert on consecutive skips rather than on a single one.
- Do not use a TTL shorter than the job's worst-case runtime; if you need a TTL for crash recovery, measure the runtime first and keep the state marker as the real dedupe.
- On GitHub Actions, a concurrency group with `cancel-in-progress: true` removes overlap, but check the queue policy before assuming it removes repetition; on systemd, decide whether `Persistent=true` catch-up is desired.
- Schedule in UTC if "once per night" must be literal, or accept that a local time can occur twice at DST fall-back.

## What this fixture does not prove

It is one Linux host (aarch64, 2 vCPU, Python 3.12.13, util-linux 2.39.3), a synthetic 2.0-second job whose artifact is a JSON file rather than a PR, and filesystem locks local to one machine. NFS/CIFS lock semantics, a real systemd timer with `Persistent=true`, a real cron daemon at DST, a GitHub Actions concurrency group and natural kernel PID recycling were not exercised; their behaviour is cited from primary documentation and labelled as documented rather than measured. The planning run behind this article used one trial per shape; the counts above come from five fresh trials run for this article, and trial-by-trial numbers are in the replication record linked below. The PID-reuse trial simulates a recycled number by planting an unrelated live process rather than waiting for the kernel to recycle a specific one.

Where the job is idempotent by construction — branch name and PR body derived from the lockfile digest, no side effect that repeats — duplicate invocations are harmless and this whole layer is unnecessary. Where the scheduler already dedupes on the target commit, the same is true. The failure this post measures needs a job that is not idempotent yet, a run that can outlive its interval, and a guard that was chosen for overlap and then trusted to prevent repetition. That combination is common enough to be worth a marker file.

## Re-run the fixture

```bash
git clone --depth 1 https://github.com/baeseokjae/baeseokjae.github.io
cd baeseokjae.github.io/research/evidence/nightly-agent-scheduler-overlap-2026/raw
PROBE_ROOT=$(mktemp -d) PROBE_SCRIPTS=$PWD JOB_SECONDS=2.0 TICK_SECONDS=0.8 \
  python3 run_probe.py
```

The probe rewrites `probe_result.json` and `matrix.csv` in the directory you point `PROBE_ROOT` at, and takes about 70–72 seconds on the host measured here (five recorded trials at 70.2–71.7 s); a slower host takes longer, which is an estimate rather than a measurement. The bundle is first-party and every file is linked here: [job.py](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/nightly-agent-scheduler-overlap-2026/raw/job.py), [guard.py](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/nightly-agent-scheduler-overlap-2026/raw/guard.py), [run_probe.py](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/nightly-agent-scheduler-overlap-2026/raw/run_probe.py), [matrix.csv](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/nightly-agent-scheduler-overlap-2026/raw/matrix.csv), [dst_zones.py](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/nightly-agent-scheduler-overlap-2026/raw/dst_zones.py) and its output [dst-zones-2026-12-07.json](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/nightly-agent-scheduler-overlap-2026/raw/dst-zones-2026-12-07.json), and the [method note](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/nightly-agent-scheduler-overlap-2026/METHOD.md), and the planning run's per-shape event logs [none](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/nightly-agent-scheduler-overlap-2026/raw/events-none.jsonl), [flock -n](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/nightly-agent-scheduler-overlap-2026/raw/events-flock_nb.jsonl), [blocking flock](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/nightly-agent-scheduler-overlap-2026/raw/events-flock_wait.jsonl), [PID file](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/nightly-agent-scheduler-overlap-2026/raw/events-pidfile.jsonl), [sticky mkdir](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/nightly-agent-scheduler-overlap-2026/raw/events-mkdir_sticky.jsonl), [TTL mkdir](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/nightly-agent-scheduler-overlap-2026/raw/events-mkdir_ttl.jsonl), [queued burst](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/nightly-agent-scheduler-overlap-2026/raw/events-queue_burst.jsonl), [state-keyed static](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/nightly-agent-scheduler-overlap-2026/raw/events-keyed_static.jsonl), [state-keyed changed](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/nightly-agent-scheduler-overlap-2026/raw/events-keyed_changed.jsonl), [SIGKILL PID file](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/nightly-agent-scheduler-overlap-2026/raw/events-crash_pidfile.jsonl) and [SIGKILL sticky mkdir](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/nightly-agent-scheduler-overlap-2026/raw/events-crash_mkdir_sticky.jsonl). No third-party downloads or credentials are included. The planning measurement is [probe_result.json](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/nightly-agent-scheduler-overlap-2026/raw/probe_result.json), the article's five trials are [replication-2026-12-07.json](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/nightly-agent-scheduler-overlap-2026/raw/replication-2026-12-07.json), and the wrapper check is [reference-wrapper-check.json](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/nightly-agent-scheduler-overlap-2026/raw/reference-wrapper-check.json).

The command above was run once from `raw/` on 2026-12-07 with `PROBE_ROOT` set to a fresh `mktemp -d`; it exited 0 after 70 s and produced a non-zero matrix that matched the planning run: 6, 2, 6, 2, 2 and 4 executions for the six shapes, 5 for the queued burst, and 1 and 2 for the state-keyed control. The command, environment, exit code and full output are recorded in [repro-check-2026-12-07.json](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/nightly-agent-scheduler-overlap-2026/raw/repro-check-2026-12-07.json).
