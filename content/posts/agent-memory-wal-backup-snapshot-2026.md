---
title: "Agent Memory Backup Under WAL: The Copy That Opens Clean and Restores Stale"
date: 2026-12-11T15:06:00+00:00
tags:
  - sqlite wal backup
  - agent memory backup
  - wal checkpoint copy
  - sqlite integrity_check
  - online backup api sqlite
  - vacuum into snapshot
  - agent memory restore stale
  - sqlite sidecar files
  - single writer backup job
  - agent memory durability
description: "A nightly copy of a live WAL database can pass PRAGMA integrity_check and still hold only 3 of 11 committed facts. Measured on one host: the bare copy, checkpoint-then-copy, the backup API, VACUUM INTO, and 20 live three-file trials."
draft: false
cover:
  image: "/images/agent-memory-wal-backup-snapshot-2026.png"
  alt: "Horizontal bar chart of facts readable from four copies of a live WAL database: the bare copy of memory.db reads 3 of 11 committed facts, while checkpoint-then-copy, Connection.backup() and VACUUM INTO each read 11 of 11, even though PRAGMA integrity_check returned ok for all four."
  relative: false
schema: "schema-agent-memory-wal-backup-snapshot-2026"
---

The backup job is the part of an agent's memory stack nobody watches. A cron entry copies `memory.db` to another directory, exits 0, and the dashboard turns green. Weeks later the agent answers with a fact you replaced two revisions ago, or redoes a task it already finished. You restore the backup to investigate, and it offers no explanation: the file opens, the `facts` table is there, `PRAGMA integrity_check` prints `ok`. The copy is a perfectly valid database that never contained the agent's most recent committed state.

That is not corruption, and no integrity setting will catch it. It is a copy of the wrong thing at the right moment, and on a live WAL database the wrong thing is usually just the main file.

## Which files are the database at one instant

In WAL mode the database is not one file while a writer is connected. `memory.db` holds the state as of the last checkpoint. `memory.db-wal` holds every transaction committed since that checkpoint. `memory.db-shm` is the wal-index, a transient structure SQLite rebuilds from the `-wal` when a connection opens, so it is the one member of the trio you can lose without losing rows.

The sidecar is not a scratch buffer waiting to be written back "soon". Committed frames live there until a checkpoint moves them into the main file, and SQLite's own description of the mechanism is explicit that checkpointing is a separate operation application developers have to be aware of, that it happens automatically by default when the WAL reaches a threshold of 1000 pages, and that a read-only WAL database can only be opened when the `-shm` and `-wal` already exist, can be created, or the database is immutable ([SQLite: Write-Ahead Logging](https://www.sqlite.org/wal.html)). The threshold is adjustable: `PRAGMA wal_autocheckpoint` queries or sets it, and the documentation states that autocheckpointing is enabled by default with an interval of 1000 pages ([SQLite PRAGMA reference](https://www.sqlite.org/pragma.html#pragma_wal_autocheckpoint)).

A hand-rolled `facts` table with a few hundred rows occupies a couple of pages, so it can commit for weeks without approaching 1000 pages of WAL. The consequence for a backup job is easy to state and hard to internalise: at most instants, the newest committed rows of a live WAL database exist only in the sidecar, and a copy of `memory.db` alone is a copy of the last checkpoint, not of the last commit. Nothing fails, so nothing tells you.

## The copy matrix: 11 committed facts, six ways

The fixture behind the numbers below is deliberately small and deliberately adversarial. It commits 3 rows in rollback-journal mode, switches the same database to `journal_mode=WAL`, commits 8 more, and keeps the writer connection open for the rest of the run — so no last-connection close checkpoint can quietly rescue the test. Committed total: 11 rows. At the moment of the first copy the source held an 8,192-byte main file with `page_count` 2, a 4,152-byte `-wal`, and a 32,768-byte `-shm`.

Every copy was then read back with a fresh connection: rows visible, `MAX(id)`, `PRAGMA integrity_check`, the copy's own `journal_mode`, the size of any `-wal` beside the copy, and whether an ordinary read-write open succeeds.

| Copy method | Rows readable | MAX(id) | integrity_check | journal_mode of copy | -wal beside copy |
| --- | --- | --- | --- | --- | --- |
| A: `shutil.copy2(memory.db)` while the writer was connected, no checkpoint | 3 of 11 | 3 | ok | wal | 0 bytes |
| B: bare copy after `PRAGMA wal_checkpoint(TRUNCATE)` | 11 of 11 | 11 | ok | wal | 0 bytes |
| D: `sqlite3.Connection.backup()` against the live writer | 11 of 11 | 11 | ok | wal | 0 bytes |
| E: `VACUUM INTO` from a second connection | 11 of 11 | 11 | ok | delete | 0 bytes |
| F: `file:…?immutable=1` and `?mode=ro` opens of copy A | 3 of 11 | 3 | ok | wal | 0 bytes |

Row A is the nightly job almost everyone writes, and it is the row that matters. The copy lost 8 of 11 committed rows, opened cleanly, reported `journal_mode=wal` while carrying no `-wal` of its own — so it had nothing to replay even if SQLite had wanted to — and passed `integrity_check` without a murmur. Reading it back did not change the source: the original `-wal` was still 4,152 bytes and the `-shm` still 32,768 bytes afterwards.

## What integrity_check actually answers

`PRAGMA integrity_check` walks the b-tree pages of the file it was handed and reports structural problems in that file: out-of-order pages, broken freelists, malformed cells, index entries that do not match their table. The pragma's own description is that it "does a low-level formatting and consistency check of the database" and looks for out-of-sequence table or index entries, misformatted records, missing pages, missing or surplus index entries, and freelist damage ([SQLite PRAGMA reference: integrity_check](https://www.sqlite.org/pragma.html#pragma_integrity_check)). It is a good answer to "is this file a sound database". It has no way to know that 8 committed rows were never written into this file, because from inside the copy they do not exist and nothing refers to them.

In this run it returned `ok` for the 3-of-11 copy, for the 11-of-11 copies, and for every method in the table. A passing `integrity_check` certifies internal consistency; it says nothing about completeness relative to the live database. The two properties are independent, and a backup cares about the second one. This is the whole trap: monitoring built on `integrity_check` monitors the property that cannot fail in this scenario.

## The restore step you will actually run

The query a person types after restoring a memory database is not an integrity check. It is "what is the newest thing the agent knew": `SELECT text FROM facts ORDER BY id DESC LIMIT 1`. Against copy A that query returned `team timezone Asia/Seoul` — fact 3 — while the live database's newest fact was `incident channel is #oncall` (id 11). No exception, no warning, no partial-result marker: an older, individually plausible answer presented as current. That is what a stale-memory incident looks like from the inside, and it is why the failure surfaces as the agent being wrong rather than the backup being broken.

## What does work while the writer is live

Three methods recovered all 11 rows with the writer still connected, and they differ in what they cost you.

Checkpoint, then copy (B) is the least invasive change to an existing `cp` job: `PRAGMA wal_checkpoint(TRUNCATE)` returned `(0, 0, 0)` and shrank the `-wal` from 4,152 bytes to 0, after which the bare copy read 11 of 11. The tuple matters — `busy=0` means the checkpoint was not blocked. A checkpoint can return busy on a store with other readers or a long-running write, and a truncated WAL means every frame was moved into the main file, so this is not free: it serialises against active transactions and rewrites the main database. It also leaves the database still in `journal_mode=wal`, which is fine for the copy but means the next commit puts rows back in the sidecar.

The online backup API (D) is what the documentation recommends for exactly this situation, and the description is worth quoting because it names the property the bare copy lacks: "The effect of completing the backup call sequence is to make the destination a bit-wise identical copy of the source database as it was when the copying commenced. (The destination becomes a 'snapshot.')" ([SQLite Online Backup API](https://www.sqlite.org/backup.html)). In the fixture, `sqlite3.Connection.backup()` with `pages=-1` produced one file that read all 11 rows, passed `integrity_check`, and carried no sidecar — no `-wal` to forget, nothing to replay.

`VACUUM INTO` (E) is the same idea through SQL syntax and is available from a second connection: "The VACUUM INTO command is transactional in the sense that the generated output database is a consistent snapshot of the original database" ([SQLite VACUUM](https://www.sqlite.org/lang_vacuum.html)). The output read 11 of 11 and came back in `journal_mode=delete`, so the restored file is a self-contained rollback-journal database rather than a WAL database with a missing sidecar. The trade-off is disk space: it writes a complete second copy of the database, and per the same documentation it fails if the connection running it has an open transaction.

## Two results that did not support the hypothesis

A useful fixture has to be able to disagree with its author, and this one did, twice.

The planned hazard was the multi-file copy: copy `memory.db`, then `memory.db-wal`, then `memory.db-shm`, and a writer committing between the first and third file produces a snapshot that never existed. With `wal_autocheckpoint=4` to force checkpoints inside the window, 20 trials at randomised instants during 176 live commits over 4.13 seconds, and 1–4 ms of jitter between the three file copies, all 20 trials restored completely with `integrity_check=ok`. No stale copy, no malformed one. On this build, at this sample size, on a local filesystem, the three-file copy was not observed to be racy — so this article does not claim it is. Twenty trials with a millisecond-scale copy window is evidence that the fixture did not catch the failure, not proof that a slower copy on a network filesystem would be safe.

The second cut was the read-only angle. Opening copy A through `file:…?immutable=1` and through `?mode=ro` — the URI parameters documented for signalling that a database cannot change or must not be written ([SQLite URI filenames](https://www.sqlite.org/uri.html)) — returned the same 3 rows and the same `ok`. Both behaved exactly like an ordinary open, adding no information, so the section planned around them is gone rather than stretched to fill space.

## A decision rule for backup jobs

1. Do not copy `memory.db` out of a live WAL database and call it a backup. That is the 3-of-11 row, and it looks fine.
2. Snapshot through the online backup API ([documentation](https://www.sqlite.org/backup.html)) or `VACUUM INTO` ([documentation](https://www.sqlite.org/lang_vacuum.html)). Both produce one self-contained file while the writer keeps running.
3. If you must keep the `cp`, run `PRAGMA wal_checkpoint(TRUNCATE)` first and check the returned tuple. A non-zero `busy` means the copy is not safe yet.
4. Verify the restore by measurement, not by exit code: compare row count and `MAX(id)` against the source, and read the newest row. `integrity_check` is the wrong instrument for completeness.
5. Record the verification result beside the backup. "The backup restored" is a number you compared, or it is a hope.

The verification, in full, is short enough to live in the backup job itself:

```python
import sqlite3

src = sqlite3.connect("memory.db")
dst = sqlite3.connect("backup/memory.db")
with dst:
    src.backup(dst)          # consistent snapshot while the writer stays open
dst.close()

live = src.execute("SELECT COUNT(*), MAX(id) FROM facts").fetchone()
copy = sqlite3.connect("backup/memory.db")
saved = copy.execute("SELECT COUNT(*), MAX(id) FROM facts").fetchone()
assert saved == live, f"backup has {saved}, source has {live}"
```

## Method and limits

One host, one run, one SQLite build. Python 3.12.3 with the standard-library `sqlite3` module, SQLite 3.45.1, a local filesystem, a two-page main file and 11 rows. Each copy method ran against a freshly built database so no scenario perturbed another, and every copy was read back with a separate connection. The three-file series ran separately with its own writer thread. This was a private local author verification: the fixture scripts and the run record are not published as downloads, and the figures above are the recorded values from that run.

What the run cannot show: a network filesystem where a multi-file copy window is tens of milliseconds rather than a few, crash or power-loss recovery, page-cache pressure, databases large enough to make checkpoints expensive, WAL2, or any vendor's backup feature — none of that was exercised, and nothing here is a claim about a specific product's tooling, including the two SQLite-backed agent memory paths that make the single-file copy tempting ([sqlite-vec](https://github.com/asg017/sqlite-vec), [LangGraph persistence](https://docs.langchain.com/oss/python/langgraph/persistence)). The 3-of-11 loss depends on the writer staying open and no checkpoint running, which is the condition under test and not every deployment's timeline; an agent that closes its connection nightly checkpoints on last-connection close and loses less.

## Where this sits in the cluster

The step after this one is [the restore drill](/posts/agent-memory-restore-drill-2026/): once the files are a consistent database, what survives a rebuild and what silently does not. For the row-level race a single backup writer does not have, see [concurrent write loss](/posts/agent-memory-concurrent-write-loss-2026/). For a durability failure that lives inside one file rather than in a missing sidecar, see [the disk-full partial write test](/posts/agent-memory-disk-full-partial-write-2026/). For a lag the store knows about, as opposed to committed state a copy never received, see [the write-visibility window](/posts/agent-memory-write-visibility-window-2026/). The cluster hub is the [agent memory architecture guide](/posts/agent-memory-architecture-guide-2026/).
