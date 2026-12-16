---
title: "The Memory Migration That Ran Twice: user_version, BEGIN IMMEDIATE, and the PRAGMAs That Quietly Do Nothing"
date: 2026-12-16T01:18:00+00:00
description: "A 99-record fixture with 90 trials and 380 worker processes on one SQLite file: naive startup migrations failed in 10 of 10 trials at 2, 4 and 8 concurrent starters with 'duplicate column name: confidence', BEGIN IMMEDIATE failed in 0 of 40, and PRAGMA foreign_keys=ON inside the transaction changed nothing."
draft: false
tags:
  - sqlite migration race condition
  - pragma user_version
  - begin immediate guard
  - agent memory schema migration
  - duplicate column name sqlite
  - concurrent startup migration
  - local sqlite concurrency test
schema: schema-agent-memory-migration-double-run-2026
cover:
  image: /images/agent-memory-migration-double-run-2026-presentation.png
  alt: "Grouped bar chart of 10 trials per concurrency level: at 1 starter no trial failed in either arm; at 2, 4 and 8 starters the naive check-then-act arm failed in 10 of 10 trials while the BEGIN IMMEDIATE arm failed in 0 of 10. A side panel lists the PRAGMA results: inside the transaction foreign_keys=ON returned no error but stayed 0 and journal_mode=WAL raised OperationalError; outside it foreign_keys read 1 on that connection and journal_mode returned wal and persisted to a new connection."
  caption: "Derived from the 90 trials in results.jsonl: trials with at least one failing starter out of 10, naive check-then-act versus BEGIN IMMEDIATE, one SQLite file per trial on one host. The naive arm's 50 ms read-to-write widening is injected; the PRAGMA panel is the single arm C record."
  relative: false
  hidden: false
images:
  - /images/agent-memory-migration-double-run-2026-presentation.png
lastmod: 2026-12-16T01:47:12+00:00
---

An agent keeps its memory in SQLite and ships the schema inside the process, so the schema is applied at startup: read `PRAGMA user_version`, and if the number is below the target, `ALTER TABLE facts ADD COLUMN confidence REAL`, create the index, bump the version. One replica and a clean shutdown never show the flaw. Two replicas, a rolling deploy, or a supervisor that restarts a dead child do.

Both processes read version 0 before either writes. Both issue the same `ALTER`. One commits. The other raises `sqlite3.OperationalError: duplicate column name: confidence` and exits during startup, before it ever reached its own version bump. The supervisor sees a dead process, restarts it, and the new process reads version 0 again because the winner's bump is not visible to the loser's failed branch either way — the column exists, the version says 0, and the migration is now permanently unappliable. That is the crash loop: not a slow query or a bad lock, a process that cannot start against a database that is already correct.

This article measures that sequence instead of describing it. A stdlib-only fixture starts N real OS processes against one SQLite file at a shared absolute timestamp, applies the same three statements, and records what each process observed and what the file looked like afterwards: 90 trials over four concurrency levels, 380 worker processes, plus a PRAGMA arm and a SIGKILL arm. The most useful result was not the expected one — one half of the usual warning about migration PRAGMAs is wrong on this build, and the measurement says so.

## The migration as it is usually shipped

The shape is nearly always the same, and it fails in the same place:

```python
ver = con.execute("PRAGMA user_version").fetchone()[0]
if ver < 1:
    con.execute("ALTER TABLE facts ADD COLUMN confidence REAL")
    con.execute("CREATE INDEX idx_facts_confidence ON facts(confidence)")
    con.execute("PRAGMA user_version=1")
```

With `isolation_level=None` — the autocommit setting the fixture uses — each of those statements commits on its own. SQLite's transaction page is explicit that this is what happens without an explicit `BEGIN`: "An implicit transaction (a transaction that is started automatically, not a transaction started by BEGIN) is committed automatically when the last active statement finishes" (https://www.sqlite.org/lang_transaction.html). So there are three commit points, and an exception on the first statement skips the version bump entirely. The store ends up with the column present and `user_version` still 0, which is the exact state that makes every later startup fail.

`user_version` offers no help here, and it is worth being precise about why. It is not a schema fingerprint that SQLite validates — it is an unused integer in the file header. The pragma documentation is plain: "The user_version pragma will get or set the value of the user-version integer at offset 60 in the database header. The user-version is an integer that is available to applications to use however they want. SQLite makes no use of the user-version itself" (https://www.sqlite.org/pragma.html). Every guarantee you believe you have from that number is a guarantee your own code has to implement.

## Fixture and method

One SQLite file per trial, created fresh in a private `memmig-*` directory under `$TMPDIR` with the pre-migration schema:

```sql
CREATE TABLE facts(
    id INTEGER PRIMARY KEY,
    subject TEXT NOT NULL,
    predicate TEXT NOT NULL,
    object TEXT NOT NULL
)
```

`fixture.py` orchestrates; `worker.py` is the migration starter, one OS process each, spawned with `subprocess.Popen` and released through a barrier: every worker sleeps until the same absolute epoch timestamp 250 ms in the future, so "both processes read version 0" is scheduled rather than hoped for. The migration program is fixed at three statements — the `ALTER`, `CREATE INDEX idx_facts_confidence`, and `PRAGMA user_version=1` — with target version 1.

The environment was CPython 3.12.13 with sqlite3 library 3.53.1, `isolation_level=None` (autocommit), `PRAGMA busy_timeout=5000`, on a Linux 7.0.0-1020-oracle aarch64 container with 2 vCPU and a local disk. No model, no network, and no writes outside the temp directory and the run's own output file:

| Arm | What it runs | Concurrency | Repetitions |
| --- | --- | --- | --- |
| A | naive check-then-act, 50 ms read-to-write gap | 1, 2, 4, 8 | 10 each |
| A0 | same, no injected gap | 8 | 10 |
| B | identical statements inside `BEGIN IMMEDIATE`, version re-read inside | 1, 2, 4, 8 | 10 each |
| C | `journal_mode=WAL` and `foreign_keys=ON` inside vs outside a transaction | 1 | 1 record |
| D | SIGKILL after the `ALTER`, then restart | 1 | 3 per mode |
| Z | insert and read back a row after a 4-starter guarded migration | 4 | 1 |

The 50 ms gap in arm A is an injected widening, and arm A0 exists so the unslowed rate is on the record too. Results are 99 JSONL records, one per trial or arm, each carrying per-worker outcome, `version_read`, the exception class and message, and the final `PRAGMA table_info(facts)`, `index_list`, `user_version`, `journal_mode` and `integrity_check`.

## Arm A: what eight starters actually do

Every trial with two or more simultaneous starters produced a startup failure. Not a lock timeout, not a corrupted file — the same duplicate-column error, in the same place:

| Starters | Trials | Trials with a failing starter | Failing processes | Migrations performed |
| --- | --- | --- | --- | --- |
| 1 | 10 | 0 | 0 | 1 per trial |
| 2 | 10 | 10 | 10 | 1 per trial |
| 4 | 10 | 10 | 30 | 1 per trial |
| 8 | 10 | 10 | 70 | 1 per trial |

110 failing worker processes across the 30 multi-starter trials, all with `sqlite3.OperationalError: duplicate column name: confidence`. The "migrations performed" column is the part that makes the failure permanent: exactly one process per trial got through, and the 1, 3 or 7 that died did so before their version bump. The database was never in an ambiguous state — `PRAGMA integrity_check` returned `ok` in every trial — and every one of those dead processes would have died again on restart, because the column it trips over is still there and the version it checks is still 0.

The 50 ms gap is generous, so arm A0 asks the fairer question: what happens with no delay at all, at the highest concurrency? Seven of ten trials at 8 starters still failed, with 15 failing processes; three trials completed with every starter either migrating once or correctly skipping on a current version. So the race is frequent but not deterministic. That is exactly why it survives code review and load testing and then appears during a deploy: the schedule that kills it is common, not guaranteed, and the code has no mechanism that distinguishes the two outcomes.

## Arm D: the crash loop, photographed

Arm A shows processes dying. Arm D shows why restarting them does not help. A single worker migrates, receives `SIGKILL` immediately after the `ALTER` commits — no cleanup handler runs — and the fixture then inspects the file and launches the same migration again.

In autocommit mode, all three repetitions left the same half-migrated state: `confidence` present, `idx_facts_confidence` absent, `user_version` 0, integrity `ok`. The restart then failed in all three with `duplicate column name: confidence`, and left the schema exactly as it found it. Nothing in the restart path can make progress: the statement it needs to run is the one that already ran, and the version that would let it skip never got written. The store is unusable by that code and will stay that way across every subsequent restart, which is the operational meaning of a crash loop.

This is the part of the failure the documentation already implies. `ADD COLUMN` is a schema-text change appended to the table definition — "The ADD COLUMN syntax is used to add a new column to an existing table. The new column is always appended to the end of the list of existing columns" (https://www.sqlite.org/lang_altertable.html) — and it is durable once committed. There is no `ADD COLUMN IF NOT EXISTS` form on that page, so a second starter has no idempotent spelling of the same migration; it gets an error. Any advice that says "just make the DDL idempotent" has to mean "make it conditional in your code", by checking `PRAGMA table_info(facts)` first, not by adding a clause SQLite does not have.

## Arm B: the guard that works

Arm B runs the identical three statements inside `BEGIN IMMEDIATE` and re-reads `PRAGMA user_version` after the lock is held, not before. That single move removes the window the whole failure depends on: the version check and the DDL are now in the same serialised region, so a second starter blocks on the write lock, then reads version 1 and commits without touching the schema.

Across 40 trials at 1, 2, 4 and 8 starters, zero startup failures, and exactly one starter per trial performed the migration — the other 7, in the 8-starter trials, took the `skipped_version_current` path. The cost of the guard is documented rather than incidental: "IMMEDIATE causes the database connection to start a new write immediately, without waiting for a write statement. The BEGIN IMMEDIATE might fail with SQLITE_BUSY if another write transaction is already active on another database connection" (https://www.sqlite.org/lang_transaction.html). In this run the 5 s busy timeout absorbed every collision and no `database is locked` error appeared at any concurrency level, so what was paid was wait time, not correctness.

Arm D's guarded repetitions show the other half of the value. The same post-`ALTER` `SIGKILL` inside `BEGIN IMMEDIATE` rolled the DDL back completely in all three repetitions: column absent, no index, `user_version` 0. The restart migrated cleanly and finished with column, index and `user_version` 1. The transaction is what makes a kill survivable, because it turns "three commits" into "no commits yet".

## Arm C: one PRAGMA is silent, one is loud

The startup function usually sets connection PRAGMAs in the same block, which produces the second half of this article's story. The common warning is that these settings are silently ignored inside a transaction. On SQLite 3.53.1 that is true for one of the two tested PRAGMAs and false for the other, and the difference matters because the two failures need different handling.

| Call | Inside `BEGIN IMMEDIATE` | Outside a transaction | New connection afterwards |
| --- | --- | --- | --- |
| `PRAGMA foreign_keys=ON` | returns no rows, value stays 0, no error | returns no rows, value becomes 1 | reads 0 |
| `PRAGMA journal_mode=WAL` | `OperationalError: cannot change into wal mode from within a transaction` | returns `wal` | reads `wal` |

The `foreign_keys` result is the true silent no-op, and it is documented behaviour rather than a quirk of this build: "This pragma is a no-op within a transaction; foreign key constraint enforcement may only be enabled or disabled when there is no pending BEGIN or SAVEPOINT" (https://www.sqlite.org/pragma.html). A migration that opens its transaction, sets `foreign_keys=ON`, and commits leaves foreign key enforcement off for that connection with no exception to catch. Nothing in the code path reads the value back, so nothing notices until an orphaned child row makes it visible weeks later — and `foreign_keys` is per-connection, so the fresh connection in the table reads 0 even after a working connection had set it.

The `journal_mode` result contradicts the tidy version of the story. It does not fail silently on this build; it raises. What is quiet about it is the documented shape for the cases that do not raise: "The new journal mode is returned. If the journal mode could not be changed, the original journal mode is returned" (https://www.sqlite.org/pragma.html). Code that calls the pragma for its side effect and discards the return value cannot tell "switched to WAL" from "still in rollback-journal mode", so the failure is invisible unless you compare the string. WAL is also the one of the two that persists: "The WAL journaling mode is persistent; after being set it stays in effect across multiple database connections and after closing and reopening the database" — which is why the fresh connection reads `wal` after the outside call and `delete` before it.

The practical reading is not "PRAGMAs are dangerous" but "two calls with different lifetimes and different failure modes need two different checks": set `journal_mode` before the transaction and assert the returned string, set `foreign_keys` outside any transaction and read the value back on the connection that will use it, and never assume that a committed migration implies either setting is in force.

## The decision rule

The measurements support a short, specific procedure for a startup migration:

1. Open the migration on `BEGIN IMMEDIATE`, so the write lock is held before the first read.
2. Read `PRAGMA user_version` inside that transaction, not before it.
3. Run the DDL and the version bump in the same transaction that read the version, so no committed state exists where the column is present and the version says otherwise.
4. Make every statement conditional in your own code — check `PRAGMA table_info` and `PRAGMA index_list` before issuing DDL — because SQLite has no `IF NOT EXISTS` for columns.
5. Set `journal_mode=WAL` before the transaction and assert the returned value; set `foreign_keys=ON` outside any transaction and read it back on the connection that will run queries.
6. Treat `SQLITE_BUSY` at startup as a retryable wait, and never as a signal to give up on a migration that another process is already applying.
7. Do not make a startup migration the only path to a usable store; if it fails, the process should be able to report the version it found and the schema it observed.

The fourth point deserves emphasis because it is the one that turns a failed race into a permanent one. A conditional DDL that finds the column present and the version stale can repair the version instead of dying — which is the difference between a bad deploy and an unrecoverable one.

## What this does not measure

Single host, single build: Linux 7.0.0-1020-oracle aarch64 container, 2 vCPU, local disk, SQLite 3.53.1 through CPython 3.12.13's stdlib driver with `isolation_level=None`. SQLite locking on a network filesystem, in a container with a shared volume, or across hosts is materially different and untested here. Other drivers' implicit-transaction handling could change arm A's interleaving, since the whole failure depends on when statements commit.

The 50 ms gap in arm A is synthetic; arm A0 exists precisely so that the unslowed rate (7 of 10 trials at 8 starters) is reported next to the deterministic one. No trial produced a `database is locked` error at a 5 s timeout, so migrations that outlast the busy timeout are unmeasured — and a migration that takes longer than the timeout is the case where the guard's cost becomes a different kind of failure.

Crash injection is `SIGKILL` on one process, not power loss or a kernel panic, so nothing here speaks to filesystem-level durability or to a crash during the commit itself. The `journal_mode` finding is a correction to the premise this experiment started from, not a confirmation of it: the proposed claim was that both PRAGMAs are silently ignored inside a transaction, and the measured result is that only `foreign_keys` is.

## Reproduce it

Everything here is first-party, stdlib only, and runs with no credentials and no network. The orchestrator is https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-migration-double-run-2026/fixture.py, the per-process migration starter is https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-migration-double-run-2026/worker.py, and the recorded host, versions, driver settings and arm definitions are in https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-migration-double-run-2026/environment.json.

The 99 raw records behind every number above — one line per trial with per-worker outcomes, exception text and the final schema snapshot — are https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-migration-double-run-2026/results.jsonl, and the run's stdout is https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-migration-double-run-2026/run.log (the one line that named the run host's absolute output path has been rewritten to the repository-relative one; the status lines are unchanged).

```bash
TMPDIR=$(mktemp -d) python3 fixture.py --out run.jsonl --reps 10
```

The script creates its own `memmig-*` directory inside `$TMPDIR` and removes only that directory when it finishes, so a `$TMPDIR` you supply survives the run. `--out` defaults to a fresh `results-<UTC timestamp>.jsonl` beside the script and an existing file is never overwritten without `--force`, which is why the documented command cannot clobber the published `results.jsonl` in your clone. The 90 trials take about 30 seconds on the host used here, dominated by the 250 ms barrier per trial, and each trial writes its own database file into that private directory, so nothing touches an existing store. To see the failure mode on your own schema, keep the barrier and change the three statements — a migration that succeeds here and fails at two replicas is telling you something about where your version check sits relative to your lock, and about which PRAGMA you set without reading back.

If your concern is contention rather than a one-time schema change, https://baeseokjae.github.io/posts/agent-memory-concurrent-write-loss-2026/ measures what concurrent writers lose over a shared table, and https://baeseokjae.github.io/posts/agent-crash-restart-step-replay-2026/ covers what a restart re-runs at the job level; the store layout these migrations act on is described in https://baeseokjae.github.io/posts/agent-memory-architecture-guide-2026/.
