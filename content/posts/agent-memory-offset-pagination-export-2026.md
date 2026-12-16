---
title: "The Export That Skips Facts: OFFSET Pagination on a Moving Memory Store"
date: 2026-12-15T09:26:00+00:00
lastmod: 2026-12-15T09:26:00+00:00
description: "A 5,000-fact SQLite fixture in WAL mode: OFFSET paging with a fresh autocommit connection per page missed 100 still-live rows in 20 of 20 trials while the export exited 0 and the row count matched exactly. Keyset paging lost none, one held read transaction returned a consistent snapshot, and the same keyset scan missed a backdated insert. Exact SQL, per-arm results and a set-based verifier."
draft: false
tags:
  - offset pagination export
  - keyset pagination sqlite
  - agent memory export
  - sqlite limit offset skip
  - consistent snapshot export
  - memory compaction deletes rows
  - sqlite read transaction isolation
  - export completeness check
  - memory maintenance job
  - reindex agent memory
cover:
  image: /images/agent-memory-offset-pagination-export-2026-presentation.png
  alt: 'Bar chart from this article''s own SQLite fixture: with one 100-row delete after page 1, arm A (OFFSET paging with a fresh autocommit connection per page) left 100 live rows unexported while keyset paging and a single read transaction left 0; with a 100-row delete after every page, arm A left 1,300. Caption states 5,000 rows, page size 100, 20 trials per arm on one host with exit code 0 in every trial.'
  caption: 'Live rows the export never copied, mean per trial · local fixture, not vendor data'
schema: "schema-agent-memory-offset-pagination-export-2026"
---

A maintenance job runs at 02:00: export the memory store, re-embed every fact, write it back. It pages through `facts` with `SELECT ... ORDER BY id LIMIT 100 OFFSET k`, one query per page, autocommit on. The agent keeps writing. A compaction step deletes expired facts behind the job's cursor. The job prints a page count, exits 0, and the operator reconciles `COUNT(*)` against the source: it matches.

The new store is then missing rows that were never deleted and never expired. No error was raised, no retry was attempted, and the count that was supposed to prove completeness agreed with an export that lost 100 of them.

I ran that situation as a controlled fixture: 5,000 facts, page size 100, one SQLite file in WAL mode, three paging strategies, 20 trials per cell, Python's standard `sqlite3` only, no model and no network. The OFFSET arm lost 100 live rows in every single trial, and the loss was invisible to a row count every single time. That part is not a subtle race. It is arithmetic, and it is worth seeing once before you decide your own export is fine.

## The arithmetic behind a wrong page

`LIMIT` and `OFFSET` are defined against the result set of the statement you just ran, not against a stored position in the table (https://www.sqlite.org/lang_select.html). That distinction is the whole bug. `OFFSET k` does not mean "continue after the last row I saw"; it means "throw away the first k rows of whatever the table looks like right now."

So take a table with ids 1..5000 and a page size of 100. Page 1 runs at offset 0 and returns ids 1..100. Now the compactor deletes ids 1..100 — exactly the rows the export has already copied. Every remaining row shifts back one page. Page 2 runs at offset 100, which now addresses what used to be position 201, and returns ids 201..300. Ids 101..200 were never in a page, are still in the table, and the cursor has stepped over them.

Every subsequent page is off by exactly 100, so the export stops at 4,900 rows in 50 queries: 49 full pages and a final query at offset 4,900 that returns an empty page against a table that still holds 4,900 rows. Nothing about the control flow looks abnormal, because nothing about it is: the loop did exactly what it was told.

## The store under test

One table, one file, one host:

```sql
CREATE TABLE facts(id INTEGER PRIMARY KEY, text TEXT, created_at TEXT);
-- 5,000 rows, ids 1..5000, text 'fact-<id>', synthetic created_at
PRAGMA journal_mode=WAL;
PRAGMA synchronous=NORMAL;
```

Measured environment: Linux 7.0.0-1020-oracle aarch64, CPython 3.12.3, SQLite library 3.45.1, pysqlite module 2.6.0, page size 100, 155 trials finishing in under a minute on 2026-12-15 between 09:04:34Z and 09:05:25Z. WAL matters for the fixture and for your reasoning: readers do not block the writer, so the compactor can commit while an export connection is open (https://www.sqlite.org/wal.html).

Three arms, each paging a 5,000-row table in 100-row pages:

**Arm A — OFFSET, autocommit, connection per page.** This is the shape most maintenance scripts have:

```python
k = 0
while True:
    c = sqlite3.connect(path, timeout=10)      # fresh connection
    rows = c.execute("SELECT id,text FROM facts ORDER BY id LIMIT ? OFFSET ?",
                     (100, k)).fetchall()
    c.close()
    out.extend(r[0] for r in rows)
    if len(rows) < 100:
        break
    k += 100
```

**Arm B — keyset, connection per page.** The cursor is the last id copied, not a count:

```python
last = 0
while True:
    c = sqlite3.connect(path, timeout=10)
    rows = c.execute("SELECT id,text FROM facts WHERE id > ? ORDER BY id LIMIT 100",
                     (last,)).fetchall()
    c.close()
    out.extend(r[0] for r in rows)
    if not rows:
        break
    last = rows[-1][0]
    if len(rows) < 100:
        break
```

**Arm C — one read transaction.** Same SQL as arm A, but the pages are read inside a transaction opened before the first page:

```python
c = sqlite3.connect(path, timeout=10, isolation_level=None)
c.execute("BEGIN")                              # read transaction held across all pages
while True:
    rows = c.execute("SELECT id,text FROM facts ORDER BY id LIMIT ? OFFSET ?",
                     (100, k)).fetchall()
    out.extend(r[0] for r in rows)
    if len(rows) < 100:
        break
    k += 100
c.execute("COMMIT")
```

Arms A and B connect with the default `isolation_level`. CPython opens an implicit transaction only before `INSERT`, `UPDATE`, `DELETE` or `REPLACE`, and performs no implicit transaction handling for a bare `SELECT`, so each page in A and B is an independent autocommit read that sees the latest committed deletes, including the compactor's. Arm C sets `isolation_level=None` and wraps every page in one explicit `BEGIN`..`COMMIT`, so all of its pages read a single snapshot (https://docs.python.org/3/library/sqlite3.html).

The primary scenario fires the compactor once: after page 1 returns, a second connection deletes the 100 oldest live rows and commits. The table is then left untouched for the rest of the trial, so any row the export skips stays live until the end. That is the only condition that lets the fixture distinguish a real loss from a legitimate expiry.

## Results: the 20-trial single delete

Per-trial counts, identical in all 20 trials of each arm:

| arm | pages | rows exported | live at end | missing live rows | skipped-then-deleted | duplicates | exit code |
|---|---|---|---|---|---|---|---|
| A — OFFSET, autocommit | 50 | 4,900 | 4,900 | 100 | 0 | 0 | 0 |
| B — keyset | 51 | 5,000 | 4,900 | 0 | 0 | 0 | 0 |
| C — one read transaction | 51 | 5,000 | 4,900 | 0 | 0 | 0 | 0 |

Arm A exported 4,900 distinct ids and skipped ids 101..200 — the same 100 rows in all 20 trials, none of which the compactor touched. The set arithmetic is exact, so it is worth naming each set explicitly: the starting set is ids 1..5000; arm A's exported set is those 5,000 starting ids minus `{101..200}`, which leaves 4,900 ids; the table held 4,900 rows at the end; live-at-end minus exported is `{101..200}`; and exported minus live-at-end is `{1..100}`, the rows page 1 copied before the compactor deleted them. No duplicates, no rows that did not exist at the start, no exception. Elapsed time ran from 33 ms to 165 ms per trial, which is to say the defect appears in a job short enough that nobody would call it slow.

Arm B exported all 5,000 ids, including the 100 that the compactor deleted after they had been copied — correct behaviour for a scan, since it read them while they still existed. It ended with no live row unexported.

Arm C exported all 5,000 ids as one consistent snapshot. It also includes ids 1..100, which the compactor deleted after page 1, and that is the intended semantics rather than an error: the copy represents the database as of `BEGIN`. SQLite documents snapshot isolation for WAL readers, where a second connection's committed changes stay invisible to a reader that holds a read transaction (https://www.sqlite.org/isolation.html). On this build the documented behaviour and the measurement agree — all 20 trials returned the complete pre-delete set.

## Why the row count agreed

In all 20 arm A trials the export returned 4,900 distinct ids and the table held exactly 4,900 live rows at the end. A reconciliation that compares the export against the source *at the end of the run* passes on a file that is missing 100 facts that were alive the entire time.

The fixture records this as a boolean, `count_match_but_incomplete`, and it was true in 20 of 20 trials. A count compared against the starting 5,000 would have caught it; a count compared against the end state — which is what a nightly job naturally does, because the end state is the source it just read — cannot. Counts are a check on truncation, not on completeness.

## The compactor that fires after every page

Deleting after every page instead of once shows the magnitude, and it also forces a classification that matters more than the number. Same arms, 20 trials, compactor deletes the 100 oldest live rows after each page:

| quantity | arm A | arm B | arm C |
|---|---|---|---|
| rows exported | 2,500 | 5,000 | 5,000 |
| live at end | 2,500 | 0 | 0 |
| missing live rows (never deleted, never exported) | 1,300 | 0 | 0 |
| skipped but deleted before the run ended | 1,200 | — | — |
| pages | 26 | 51 | 51 |

Every starting row is accounted for in arm A: 2,500 exported, 1,300 live at the end and never exported, 1,200 deleted by the compactor before the export reached them. The 2,500 exported rows include 1,300 that were themselves deleted afterwards, so the numbers overlap in a way that is easy to misread — which is exactly why the verifier keeps three separate sets instead of one total.

The 1,200 rows in arm A's "skipped but deleted before the run ended" cell are not a defect. They were expired during the run, and a point-in-time copy is allowed to omit them. The 1,300 are a defect, and this scenario cannot by itself separate them from expiry in a way a defender of OFFSET paging could not argue with, because the compactor eventually consumes the table. That is why the primary claim rests on the single-delete trials, where the skipped rows were never deleted, and this one is published as magnitude.

## Keyset paging has its own gap

Keyset paging fixed the offset problem and did not fix completeness in general. The cursor in arm B is a value, so deletes behind it are irrelevant — there is no position to shift. But a value cursor is only as good as the ordering of the column it names.

The fixture's third scenario pages with `WHERE (created_at,id) > (?,?) ORDER BY created_at,id LIMIT 100` and, after page 5, inserts one new fact whose `created_at` is `2025-06-01T00:00:00` — earlier than every row in the table, so it sorts before the watermark the scan has already passed. The scan missed that row in 20 of 20 trials: 5,000 of 5,001 ids exported, the new row live at the end, never deleted, never copied.

This is a late-arrival ordering problem, not an offset problem, and the fix is different: it is not about the cursor mechanism but about what the sort key means when new rows can be dated into the past. A backdated fact is not exotic in agent memory — an extractor that derives a fact from an old conversation stamps the conversation's date, not the wall clock — and no paging strategy over a mutable sort key can promise a complete scan of rows that arrive behind it.

## Timing sensitivity

To check that the primary result was not an artifact of the exact inter-page moment, five trials per arm ran with the compactor on a 5 ms thread timer instead of a fixed page boundary, deleting 20 oldest live rows per tick:

| arm | trials | rows exported | live at end | missing live rows |
|---|---|---|---|---|
| A | 5 | 4,860–4,960 | 4,840–4,940 | 40, 120, 80, 140, 80 |
| B | 5 | 5,000 | 4,900–4,960 | 0 |
| C | 5 | 5,000 | 4,980 | 0 |

Arm A left 40 to 140 live-at-end rows unexported per trial, 460 in total, mean 92 — while the compactor had removed only 60 to 160 rows in each run. Skips were the same order of magnitude as deletes, not a rare interleaving, and every trial still exited 0. The missing ids were not at a fixed page boundary this time (701, 901, 1201, 1601, 2901 as the first of each block), which is what a moving cursor produces. Five trials with nondeterministic scheduling is a sensitivity check, not a rate estimate, and I am not quoting a failure percentage from it.

## The verifier that catches this

The reason this defect survives in production is that the obvious check is a count. The fixture's verifier never computes one. It keeps four sets and derives everything else:

```python
exported           = set(exported_ids)          # every id any page returned
live_start         = ids_at_start               # control snapshot before page 1
deleted_during_run = set()                      # ids the compactor committed
live_end           = ids_now(path)              # after the final page

missing_live          = live_end - exported                  # the defect signal
skipped_then_deleted  = deleted_during_run - exported         # legitimate; not a defect
extra_exported        = exported - live_start                 # rows that arrived mid-run
duplicates            = len(exported_ids) - len(exported)
count_matches_but_incomplete = (len(exported) == len(live_end) and bool(missing_live))
```

`missing_live` is the number to alert on: rows that exist at the end, were never deleted during the run, and were never exported. `skipped_then_deleted` is a different set and must not be added to it; mixing the two is how a real loss gets explained away as expiry. `extra_exported` catches the opposite direction, and `duplicates` catches a cursor that fails to advance on a non-unique key.

Run that against your own export and the false-positive rate is near zero on a quiescent store: with no writes and no deletes during the run, all four sets collapse to zero and the check passes vacuously. It only has teeth when the store is moving, which is when you need it.

## A decision rule for memory maintenance

- **Point-in-time copy** — open one read transaction before the first page, page inside it, commit at the end. Arm C returned a complete, self-consistent set in 20 of 20 trials, including rows deleted after the snapshot began, which is what a restore or an archive should contain. Cost: a checkpoint can run concurrently with readers, but it must stop when it reaches a page in the WAL past the end mark of any current reader, so frames committed after `BEGIN` are not reclaimed while the transaction stays open and a multi-minute export grows the WAL for its duration (https://www.sqlite.org/wal.html). This fixture's runs were under 100 ms and did not measure that growth.
- **Resumable scan with a watermark** — keyset paging on a key you can prove monotonic. Arm B lost nothing here because its cursor was a value. It is the right choice when the job may be interrupted and resumed, and the wrong choice when the sort key can be backdated.
- **Never OFFSET on a table another process mutates.** Not with a big page size, not with a count check at the end, not because the row count happened to agree. The offset is a claim about a table that has already changed.

And whichever you pick, verify by set difference against a start snapshot and an end snapshot, keeping deleted ids in their own set, because that is the only check that distinguishes "this row expired" from "this row was never copied" after the fact.

## Limitations

- One host, one SQLite build (3.45.1, pysqlite 2.6.0), one local file, one process per connection. WAL does not work over a network filesystem, so nothing here transfers to a network-mounted or server-based store.
- Contiguous integer primary keys with no gaps. A real store that has already deleted rows has gaps, and a delete of d rows behind the cursor skips up to d rows at the next boundary — the ratio, not the absolute page, is what generalises.
- A 1:1 ratio of delete size to page size was used in the primary scenario. A 20-row delete with a 100-row page shifts the next window by 20 and skips 20.
- `created_at` in the fixture is synthetic and not strictly monotonic; the backdated-insert scenario tests a row sorting before the whole table, not the harder case of an insert landing inside the remaining page range, which was not measured.
- No production store, no vector store, no embedding step. The re-embedding job in the opening is the motivation, not a component of the test.
- The 5 ms timer runs are nondeterministic by design and reported as a range for five trials, with no confidence interval.
- Arm C's WAL-growth cost is unmeasured; the runs were far too short to show it.

The result is falsifiable in public: rerun the fixture and read the `missing_live` column. If arm A does not lose live rows in your environment, if arm B loses the same rows, or if arm C is not a consistent snapshot on your SQLite build, your numbers beat this table and the decision rule above should be rewritten rather than trusted.

## Files

Everything behind the numbers above, standard library only, no network:

- [fixture.py](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-offset-pagination-export-2026/fixture.py) — the four arms, four scenarios and the set-based verifier
- [results.json](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-offset-pagination-export-2026/results.json) — all 155 per-trial records plus the per-arm summary
- [run.log](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-offset-pagination-export-2026/run.log) — the 2026-12-15 console output of the run above
- [method.md](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-offset-pagination-export-2026/method.md) — schema, arms, scenarios, definitions and the rerun command
- [cover.py](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-offset-pagination-export-2026/cover.py) — the chart above, drawn with PIL from the same `results.json` so it cannot drift from the table

Reproduce with `python3 fixture.py <scratch-dir> 20 5`, which writes `results.json` into the scratch directory. The table is rebuilt from scratch on every trial, so a rerun is a clean measurement rather than a continuation.

If the export is the step *before* your rebuild, [the restore drill](https://baeseokjae.github.io/posts/agent-memory-restore-drill-2026/) picks up at the point this page ends: what a rebuild does with the rows that did arrive. If you are chasing write-side loss instead, [the concurrent-write test](https://baeseokjae.github.io/posts/agent-memory-concurrent-write-loss-2026/) covers updates that overwrite each other, which is a different failure from a reader that never saw the row. [The delete-semantics test](https://baeseokjae.github.io/posts/agent-memory-delete-semantics-test-2026/) asks what a delete means inside the store's history, which is not the same question as what an export sees. And [the disk-full partial write](https://baeseokjae.github.io/posts/agent-memory-disk-full-partial-write-2026/) is the failure mode that at least leaves a signal in the exit code — the one described here leaves none.

For where the store itself belongs, [the agent memory architecture guide](https://baeseokjae.github.io/posts/agent-memory-architecture-guide-2026/) is the hub for this cluster.
