---
title: "The Task That Ran Twice: Claiming Jobs From a SQLite Queue With Two Workers"
date: 2026-12-15T12:46:00+00:00
description: "A 72-trial claim matrix on one 2-vCPU host: SELECT-then-UPDATE in autocommit duplicated 19 executions in the natural arm and every job under a forced barrier, while a guarded UPDATE, BEGIN IMMEDIATE and a single UPDATE ... RETURNING ran 7,200 jobs exactly once. A unique index on status produced 2,225 IntegrityErrors and still let duplicates through."
draft: false
tags:
  - agent job queue
  - sqlite job queue
  - duplicate job execution
  - worker claim race
  - sqlite begin immediate
  - atomic claim sqlite
  - exactly once job execution
schema: schema-agent-job-queue-claim-race-2026
cover:
  image: /images/agent-job-queue-claim-race-2026-presentation.png
  alt: "Bar chart of duplicate executions in the natural arm: P1 19 and P5 24 across 12 trials each, P2, P3 and P4 at zero, with a separate note that the forced P1 barrier produced 1,200 duplicate executions over 12 trials, every job exactly twice."
  caption: "Natural-arm duplicate executions per 12 trials for the five claim patterns, with the forced-barrier P1 cell reported separately. Values read from trials_natural.jsonl and trials_forced.jsonl; P2, P3 and P4 executed 7,200 of 7,200 jobs once."
  relative: false
  hidden: false
images:
  - /images/agent-job-queue-claim-race-2026-presentation.png
lastmod: 2026-12-15T13:06:17+00:00
---

A worker pool opens two pull requests for the same issue, posts two review comments, or writes two memory rows. Nothing in either worker's log looks wrong. Both selected a job whose status said `queued`, both marked it `running`, and both did the work. With one worker the loop is correct; with two it is a duplicate-execution generator, and the duplicate is created by the gap between the SELECT and the UPDATE, not by a retry, a crash, or a lost update.

This article measures that gap. One host, a 200-row `jobs` table, five claim patterns, two and four worker processes, rollback and WAL journal modes, and an append-only `effects` ledger that decides whether a job ran once, twice, or never. Every verdict below is computed from the ledger, never from `jobs.status`.

## Two statements, two transactions

The common worker loop claims with `SELECT id FROM jobs WHERE status='queued' ORDER BY id LIMIT 1` and then `UPDATE jobs SET status='running', owner=? WHERE id=?`. That is two statements. In the fixture the connection runs with `isolation_level=None`, so neither statement is wrapped in an implicit transaction: the SELECT reads a snapshot and commits, the UPDATE writes later and commits on its own, and nothing in the write condition refers back to what the read saw. Python's sqlite3 documentation describes the same split for the default legacy mode, where transaction handling is controlled separately from the bare SELECT (https://docs.python.org/3/library/sqlite3.html).

Once the two statements are separate, the window is exactly the time between them. A second worker can run its SELECT inside that window, see the same `queued` row, and reach its own UPDATE. Neither UPDATE is conditional on the row still being queued, so both succeed. SQLite's UPDATE page is explicit that an UPDATE whose WHERE clause matches nothing is not an error, it simply affects zero rows (https://www.sqlite.org/lang_update.html) — which is why the harmless-looking second write leaves no error in the log.

## The fixture

The table is `jobs(id INTEGER PRIMARY KEY, payload TEXT, status TEXT NOT NULL DEFAULT 'queued', owner TEXT, claimed_at TEXT)` with 200 rows. A second append-only table, `effects(id INTEGER PRIMARY KEY, job_id INTEGER, worker TEXT, at TEXT)`, gets one row per executed job, and `duplicate_executions` is the sum of `count - 1` over jobs grouped in that table. The jobs table is never trusted for the verdict: both executions write `done`, so its final state is identical whether a job ran once or twice.

The claim patterns differ only in statement shape:

| id | claim |
|---|---|
| P1 | SELECT the oldest queued row in autocommit, then UPDATE it to running by id |
| P2 | the same SELECT, then `UPDATE ... WHERE id=? AND status='queued'`, check `cursor.rowcount`, loop on zero |
| P3 | `BEGIN IMMEDIATE`, SELECT, UPDATE, `COMMIT` |
| P4 | one statement: `UPDATE ... WHERE id=(SELECT id ... LIMIT 1) RETURNING id` |
| P5 | P1 plus `CREATE UNIQUE INDEX ... ON jobs(status) WHERE status='running'` |

The run covers 72 trials: 60 natural trials (5 patterns x 2 worker counts x 2 journal modes x 3 trials) and 12 forced trials (P1 only, a barrier between SELECT and UPDATE, 6 trials in each journal mode). Host and build: 2 vCPU, Python 3.12.3, SQLite 3.45.1, `PRAGMA synchronous=OFF`, `busy_timeout=3000` ms. The work unit is a fixed 5000-iteration integer loop, calibrated at the start of each pass: 0.7672 ms per call before the forced trials and 0.5936 ms before the natural trials, so no job is long enough to widen the race artificially. No network, no model, no paid service.

## The forced barrier: the gap is sufficient

The forced arm makes the interleaving deterministic. Both workers run the SELECT, then wait on a `multiprocessing.Barrier`, and only then proceed to the UPDATE. The barrier is an injected schedule, not a frequency estimate; it answers whether the gap can produce a second execution at all, not how often it does.

| arm | journal | trials | trials with a duplicate | duplicate executions | ledger rows | wall mean |
|---|---|---|---|---|---|---|
| P1 forced | DELETE | 6 | 6 | 1,200 | 2,400 | 6,856 ms |
| P1 forced | WAL | 6 | 6 | 1,200 | 2,400 | 3,215 ms |

Every job in both cells ran exactly twice: 200 jobs per trial, 400 ledger rows per trial and 2,400 across the six trials of each cell, zero jobs executed once, zero jobs never executed. No exception was raised in any of the 12 trials. The mechanism is not a lost update in disguise — both workers insert their own effects row and both count as executions — and it is not a lock error: with the two UPDATEs each autocommitting, the second write waits for the first to finish and then succeeds because it carries no status condition. That also means the failure is silent. Nothing needs to fail for the job to run twice.

The rollback journal did not convert the race into `database is locked` here, which is the outcome the reader might expect. A lock error needs an open write transaction (or a busy timeout short enough to expire); this code path holds no transaction across the pair, so the second write only waits out the first commit. Across all 72 trials the fixture recorded zero `OperationalError` exceptions, so a locked error is a different symptom of a different implementation, not something this measurement produced.

## The natural arm: 19 duplicate executions with no injection

Removing the barrier leaves the same code and the same tiny work unit. Duplicates still appear, unevenly:

| pattern | workers | journal | duplicates per trial | total |
|---|---|---|---|---|
| P1 | 2 | DELETE | 1, 1, 1 | 3 |
| P1 | 2 | WAL | 1, 1, 1 | 3 |
| P1 | 4 | DELETE | 0, 0, 2 | 2 |
| P1 | 4 | WAL | 4, 4, 3 | 11 |

That is 19 duplicate executions across 12 trials, with at least one duplicate in 10 of the 12. These are counts, not rates. Three trials per cell cannot establish a probability, and the difference between the 4-worker WAL cell and the rest is a difference between small counts, not a measured effect of worker count or journal mode. What the table does establish is that no injected delay is required: the gap between an autocommitted SELECT and the following UPDATE is enough on this host, with a work unit under a millisecond.

## The three safe patterns

P2, P3 and P4 all bind the write to the state that was read, either with a status condition and a rowcount check, with a write lock taken before the read, or by making the read a subquery of the write. SQLite's transaction page describes the lock difference: `BEGIN IMMEDIATE` starts the write immediately instead of waiting for the first write statement (https://www.sqlite.org/lang_transaction.html). With WAL, readers do not block the writer and the writer does not block readers (https://www.sqlite.org/wal.html), but writers still serialize against each other, so WAL changes which conflicts are visible, not whether the claim is atomic.

Across 36 trials — 3 patterns x 2 worker counts x 2 journal modes x 3 trials — the three patterns produced 0 duplicate executions, 7,200 of 7,200 jobs executed exactly once, 0 jobs never executed, 0 jobs left stuck in `running`, and 0 worker processes hung. Every trial recorded 200 grants for 200 jobs. What those rows establish is the guard, not the retry: with `AND status='queued'` in the UPDATE, a claim that loses the race affects zero rows and returns no job id, so the loser's next SELECT sees the updated row. How often P2's retry loop actually iterated is not in this data set: the harness increments its attempt counter only after a claim returns a job id, and the zero-rowcount retry happens inside the claim, so `claim_attempts` and `claims_granted` are both 200 in every P2 row whether the loop ran or not. Retry iterations were not instrumented, and this article makes no claim about how often they were needed.

Wall time did not rank the patterns cleanly:

| pattern | 2w DELETE | 2w WAL | 4w DELETE | 4w WAL |
|---|---|---|---|---|
| P2 | 1,847 ms | 1,065 ms | 1,913 ms | 1,320 ms |
| P3 | 2,809 ms | 1,763 ms | 2,878 ms | 1,753 ms |
| P4 | 2,992 ms | 1,706 ms | 2,981 ms | 1,636 ms |

Each figure is the mean of three trials, and the total includes process start-up and the fixed work unit. Two- and four-worker ranges overlap in five of the six pattern/journal cells; the exception is P2 in WAL, where 2 workers ran 1,024-1,114 ms and 4 workers 1,188-1,575 ms. No rollback-journal cell's range overlaps its WAL neighbour, so journal mode separates these cells more cleanly than worker count does. The single statement in P4 did not produce the lowest wall time in this fixture — in WAL at 4 workers it was 1,636 ms against 1,320 ms for P2 — and query plans were not instrumented, so the reason is not established here. What the fixture does support is narrower: P3's DELETE-mode means (2,809 and 2,878 ms) are higher than P2's (1,847 and 1,913 ms), which fits the write lock being held across the read and the update, though P4's DELETE means are higher still (2,992 and 2,981 ms).

## The unique index constrains a column, not an execution

P5 is P1 with an added `CREATE UNIQUE INDEX uniq_running ON jobs(status) WHERE status='running'`. SQLite documents that a unique partial index requires every entry in the index to be unique, which is a way to enforce uniqueness over a subset of rows (https://www.sqlite.org/partialindex.html). On a status column that subset is "at most one running row in the whole table", and that is not the same property as "at most one execution per job".

| pattern | workers | journal | duplicates per trial | IntegrityErrors | wall mean |
|---|---|---|---|---|---|
| P5 | 2 | DELETE | 1, 0, 1 | 442 | 2,660 ms |
| P5 | 2 | WAL | 1, 1, 1 | 30 | 1,578 ms |
| P5 | 4 | DELETE | 1, 3, 3 | 746 | 2,849 ms |
| P5 | 4 | WAL | 6, 3, 3 | 1,007 | 1,937 ms |

The index did not prevent duplicate execution: 24 duplicate executions appeared in 11 of the 12 trials, more than under bare P1, and the pool also paid 2,225 `IntegrityError` exceptions: 4,649 claim attempts yielded 2,424 granted claims, one execution each, about 1.9 attempts per grant. The 2,225 refusals and the 2,225 errors are the same events counted from the two sides. Two effects explain the shape.

First, the index makes `running` a singleton for the entire table. While any job is being worked, a claim of any other queued row attempts to insert a second `running` entry and is refused. Most of the 2,225 errors are therefore different jobs colliding on the status value, not the same job being claimed twice, and the pool is serialized to one running job at a time. That is why every P5 cell is slower than its P1 counterpart and why the error count rises with worker count.

Second, the duplicates that survive come from a stale claim. A worker that selected a row while it was queued can apply its UPDATE after another worker has already set that row to `done`; no other row is `running` at that moment, so the index accepts the transition back to `running` and the job is executed again. This reading follows the harness code path — the claim UPDATE has no status condition in P5 — and was not separately instrumented. The measured fact is the outcome: a unique index on `status` did not stop the second execution.

## Count side effects, not statuses

A queue row cannot testify about how many times it was executed, because every execution writes the same terminal status. The property the operator wants is one effect per job, and the only place that can be counted is the effect store. An append-only table with one row per attempt, grouped by job id, turns a silent duplicate into a number. Adding a unique key per job — or a per-attempt idempotency key carried into the effect row — also protects the case this article did not measure, where a crash between the effect and the done record makes the same job run again after a restart, a failure mode measured separately in [agent-crash-restart-step-replay-2026](https://baeseokjae.github.io/posts/agent-crash-restart-step-replay-2026/). The retry-side version of the same problem is in [agent-tool-retry-duplicate-side-effects-2026](https://baeseokjae.github.io/posts/agent-tool-retry-duplicate-side-effects-2026/).

A practical decision rule from these measurements:

- Claim in one statement, or hold `BEGIN IMMEDIATE` across the SELECT and the UPDATE. Never let two autocommitted statements stand between the read and the write.
- If the SELECT stays, add `AND status='queued'` to the UPDATE and check `cursor.rowcount`; that is P2, and it produced no duplicates here. Keep the retry loop for the zero-rowcount case, but treat it as untested by this fixture: retry iterations were not counted, so these rows show the guard holding, not the loop firing.
- Do not reach for a unique index on `status`. It constrains one column value across the table, throws under normal concurrency, and still admits a stale claim.
- Record every execution in an append-only effect table and count there. Read the queue's `status` column only for scheduling, never for the correctness verdict.
- Set `busy_timeout` deliberately and treat a locked error as a retry signal. No `OperationalError` appeared in this fixture because each write was short and the timeout was 3,000 ms; a transaction held across a longer section can surface the same race as a lock error instead.
- Keep the effect itself idempotent. A correct claim gives at most one execution per live claim, not exactly one effect across crashes.

The neighbouring storage race — two writers reading and inserting memory rows — is a different fix, a guard clause plus a unique constraint on the data being written, and is measured in [agent-memory-concurrent-write-loss-2026](https://baeseokjae.github.io/posts/agent-memory-concurrent-write-loss-2026/). The outer scheduler that decides when a pool starts is upstream of this protocol; overlap there is covered in [nightly-agent-scheduler-overlap-2026](https://baeseokjae.github.io/posts/nightly-agent-scheduler-overlap-2026/), and where a queue sits in a larger split is in [multi-agent-coding-workflow-2026](https://baeseokjae.github.io/posts/multi-agent-coding-workflow-2026/).

## Limits

One host, 2 vCPU, one Python and SQLite build (3.12.3 and 3.45.1), a local file, 200 synthetic jobs, and a work unit under 0.8 ms per call (0.7672 ms measured before the forced pass, 0.5936 ms before the natural pass). The natural arm is 3 trials per cell; the forced arm is P1 only, 6 trials per journal mode, with an injected barrier, so it demonstrates a mechanism and estimates no frequency. P5 was not run under the barrier, and its stale-claim explanation is an interpretation of the harness path rather than a separate instrument. `synchronous=OFF` means durability is not under test; commit and locking behaviour are. Claim latency was not instrumented separately, so the wall times include process start-up and are not a ranking of claim cost. P2's retry iterations were not instrumented either; its `claim_attempts` equals its `claims_granted` by construction. A pilot pass at `synchronous=NORMAL`, one trial per cell, is kept in the evidence directory but excluded from every number above. No search volume, traffic, revenue, or monetary cost is claimed.

## Evidence

The harness, the aggregation script, the method, the raw per-trial rows, and the two per-pass calibrations are first-party and require no credentials. They are in the repository's public evidence tree: [harness.py](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-job-queue-claim-race-2026/harness.py), [aggregate.py](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-job-queue-claim-race-2026/aggregate.py), [method.md](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-job-queue-claim-race-2026/method.md), [trials_natural.jsonl](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-job-queue-claim-race-2026/trials_natural.jsonl), [trials_forced.jsonl](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-job-queue-claim-race-2026/trials_forced.jsonl), [trials.jsonl](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-job-queue-claim-race-2026/trials.jsonl) (the 72-row concatenation), [summary.json](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-job-queue-claim-race-2026/summary.json), [trials_forced.jsonl.meta.json](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-job-queue-claim-race-2026/trials_forced.jsonl.meta.json) and [trials_natural.jsonl.meta.json](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-job-queue-claim-race-2026/trials_natural.jsonl.meta.json), plus the excluded [pilot_1trial_synchronous_NORMAL.jsonl](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-job-queue-claim-race-2026/pilot_1trial_synchronous_NORMAL.jsonl). `aggregate.py` rebuilds `summary.json` from the two arm files, so the aggregation is reproducible from published rows alone. The trial rows carry the per-worker execution counts, attempt counts, exception counts, wall times, and the Python and SQLite versions for every one of the 72 runs, so the tables above can be recomputed without trusting the prose.
