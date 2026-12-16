# Method: SQLite job-claim race matrix

Date: 2026-12-15 (UTC). Host: 2 vCPU Linux, Python 3.12.3 (system), SQLite as reported
in the trial rows. No network, no model, no external service.

## Question
When two or more worker processes claim jobs from one SQLite table, which claim
patterns execute each job exactly once, and what does a unique index on the work
table actually prevent?

## Fixture
* `jobs(id INTEGER PRIMARY KEY, payload TEXT, status TEXT NOT NULL DEFAULT 'queued',
  owner TEXT, claimed_at TEXT)`, 200 rows, all `queued`.
* `effects(id INTEGER PRIMARY KEY, job_id INTEGER, worker TEXT, at TEXT)`, append-only,
  one row per executed job. All verdicts are computed from `effects`, never from
  `jobs.status`.
* Every trial gets a fresh database file in the run's scratch directory, deleted
  afterwards. `PRAGMA journal_mode` is set per trial; `PRAGMA synchronous=OFF` in both
  arms so that commit durability is not a confound (see deviations).
* Work unit: a fixed 5000-iteration integer loop, calibrated once at the start of each
  harness pass over 1,000 calls. The forced pass measured 0.7672 ms per call
  (`trials_forced.jsonl.meta.json`, started 2026-12-15T12:37:30Z); the natural pass measured
  0.5936 ms per call (`trials_natural.jsonl.meta.json`, started 12:39:04Z). Both
  calibrations are published; neither single figure stands for the whole matrix.

## Patterns
| id | claim |
|----|-------|
| P1 | `SELECT id ... WHERE status='queued' ORDER BY id LIMIT 1` in autocommit, then `UPDATE jobs SET status='running' ... WHERE id=?` |
| P2 | `SELECT` then `UPDATE ... WHERE id=? AND status='queued'`, `cursor.rowcount` check, retry loop |
| P3 | `BEGIN IMMEDIATE`, `SELECT`, `UPDATE`, `COMMIT` |
| P4 | one statement: `UPDATE ... WHERE id=(SELECT id ... LIMIT 1) RETURNING id` |
| P5 | P1 plus `CREATE UNIQUE INDEX uniq_running ON jobs(status) WHERE status='running'` |

All patterns then execute the work unit, insert one `effects` row, and set
`status='done'`. The `effects` insert and the `done` update are wrapped in a retried
`BEGIN IMMEDIATE` block so that a lock error cannot silently drop a side-effect record;
residual failures are counted as `sideeffect:*`.

## Arms
* natural: no injected delay; 3 trials per cell (60 trials).
* forced (P1 only): a `multiprocessing.Barrier` between the `SELECT` and the `UPDATE`,
  so both workers hold the same id before either writes. 6 trials per journal mode
  (12 trials). This is an injected schedule that demonstrates the mechanism; it is not
  a frequency estimate. P5 was not run under the barrier.

Cells: 5 patterns x {DELETE, WAL} x {2, 4} worker processes, plus the forced P1 cells.
Workers exit when a claim returns no queued row.

## Recorded per trial
`jobs_executed_once`, `jobs_executed_twice_plus`, `duplicate_executions`,
`jobs_never_executed`, `ledger_rows`, `jobs_marked_done`, `jobs_stuck_running`,
`claim_attempts`, `claims_granted`, per-worker executed counts, exception counts by
type (`OperationalError`, `IntegrityError`, `sideeffect:OperationalError`), wall time
in ms, Python and SQLite versions.

`claim_attempts` increments once per `claim()` call that either returned a job id or
raised an exception. It does **not** count iterations of P2's internal retry loop: a
zero-rowcount claim loops inside `claim()` and the counter only advances after the call
returns an id. That is why `claim_attempts` equals `claims_granted` in every P2 row, and
why retry iterations were not instrumented. For P5 the two differ because each refused
claim raises `IntegrityError` and is counted on the exception path.

## Run
Two passes of the same harness, then one aggregation:

```
export SCRATCH=<run scratch dir>
# pass 1: forced P1 cells only -> 12 rows, preserved as trials_forced.jsonl
TRIALS=6 PATTERNS=P1 OUT=<dir>/<forced pass out> python3 harness.py
# pass 2: natural cells for all five patterns -> 60 rows
TRIALS=3 PATTERNS=P1,P2,P3,P4,P5 OUT=<dir>/trials_natural.jsonl python3 harness.py
# aggregate the two arm files into summary.json
python3 aggregate.py
```

The two output paths differed between passes, so the calibration files kept here are
`trials_forced.jsonl.meta.json` (forced pass) and `trials_natural.jsonl.meta.json` (natural
pass). `trials.jsonl` is the 72-row concatenation of both passes, forced rows first;
`trials_forced.jsonl` and `trials_natural.jsonl` are the per-arm files and are what
`aggregate.py` reads. `aggregate.py` groups rows by
`arm|pattern|workers|journal_mode` and reproduces `summary.json` byte for byte from the
published rows; count means keep one decimal when fractional, wall-time means are the
integer part of the mean.

## Deviations and known weaknesses
* After a 1-trial-per-cell pilot with `synchronous=NORMAL`
  (`pilot_1trial_synchronous_NORMAL.jsonl`, started 2026-12-15T12:36:10Z), per-trial cost
  was dominated by commit fsync, so durability was set to OFF and the matrix was rerun.
  The pilot is kept for transparency and is not pooled with the reported rows.
* The trial count per cell is 3 natural (plus 6 forced for P1), not the 20 in the planning note,
  because the stage time limit allowed about 70 trials. Each cell reports its actual `n`; no cell is
  extrapolated and duplicate counts are not converted to rates.
* P2's retry loop was not instrumented, so no count of retry iterations exists in these
  rows. Do not read `claim_attempts` in a P2 row as a retry-cost proxy.
* Claim latency was not instrumented; wall time includes process start-up and the fixed
  work unit.
