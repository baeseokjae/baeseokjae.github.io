---
title: "How a Shared SQLite Connection Can Lose an Agent Memory"
date: 2026-12-28T08:37:28+00:00
lastmod: 2026-12-28T08:37:28+00:00
description: "A Python worker's commit() returned normally, but its fact was missing. A duplicate retry shows how another thread can roll it back and how to isolate writes."
draft: false
tags: ["Python", "SQLite", "agent memory", "check_same_thread", "threading"]
cover:
  image: /images/agent-memory-sqlite-cross-thread-connection-2026-presentation.png
  alt: "After a peer rollback, zero facts remained with a shared connection and one remained with separate connections. A's commit returned normally in both cases."
  caption: "Local SQLite test: the same duplicate retry with zero lock wait, 10 ordered trials per setup. Counts are rows per trial."
schema: "schema-agent-memory-sqlite-cross-thread-connection-2026"
---

Writer A inserted `f00`, called `commit()` and reported the memory saved. A fresh connection found an empty table. The only exception went to writer B, which had tried to save the same fact.

If you pass a startup connection to `asyncio.to_thread`, setting `check_same_thread=False` lets the worker use it. **Both workers now control the same transaction.** B can undo A's insert while handling its own error. Open the connection inside the worker instead, and keep the entire write in that one call.

## What happened between insert and commit

I ran the same retry with and without a shared connection. A inserts `f00` into an empty table with a unique constraint on `fact`. While A waits, B tries to insert `f00` and rolls back on a database error. A then checks `in_transaction`, calls `commit()` and acknowledges `f00`. A new reader lists the stored facts.

| B uses | B's error | A still in a transaction before commit? | Reader finds |
|---|---|---|---|
| A's connection | `IntegrityError` (unique constraint) | No | Nothing |
| Its own connection | `OperationalError` (`SQLITE_BUSY`) | Yes | `f00` |

Each row describes all 10 trials in that setup. I set `timeout=0` on both writers so B couldn't spend time waiting for A while A was waiting for B. Both setups ran on Python 3.12.3 with SQLite 3.45.1 and legacy transaction control. The test forces that order. It doesn't estimate how often requests overlap.

On the shared connection, B encountered A's pending fact. B's error handler rolled back the transaction containing it. By the time A called [`commit()`](https://docs.python.org/3/library/sqlite3.html#sqlite3.Connection.commit), there was nothing to commit, so the call did nothing. On separate connections, B couldn't acquire the write lock. Its rollback left A's transaction alone.

### Why the thread error disappears

With Python's default affinity check, the worker stopped at `execute()` in all 10 baseline trials. The creator could still query the connection and counted zero rows. The worker never reached `commit()`. This is the first recorded exception, with the thread IDs from that run:

```text
ProgrammingError: SQLite objects created in a thread can only be used in that same thread. The object was created in thread id 256547763713824 and this is thread id 256547751195008.
```

[Python's connection documentation](https://docs.python.org/3/library/sqlite3.html#sqlite3.connect) warns that callers may need to serialize writes if they disable the check. This build reported `sqlite3.threadsafety = 3`. [SQLite's serialized mode](https://www.sqlite.org/threadsafe.html) orders individual calls. It can faithfully execute A's insert, B's rollback and A's commit in exactly that order. Under [legacy transaction control](https://docs.python.org/3/library/sqlite3.html#sqlite3-transaction-control-isolation-level), the first insert implicitly opens a transaction on the connection. Using a different cursor doesn't give B a separate transaction.

## What if both workers commit?

The original two-worker test used one shared connection with the default timeout. In the control, the workers inserted different facts and B waited for A's insert before committing. Either insert could run first. In the retry case, B waited for A's insert before attempting the duplicate.

| Shared connection, 10 trials each | B's outcome | A's commit | Final rows per trial |
|---|---|---|---|
| Distinct facts | Commit returned normally | Returned normally | 2 |
| Same fact | `IntegrityError: UNIQUE constraint failed: memory.fact`, then rollback | Returned normally | 0 |

Only **one acknowledged fact** went missing in each retry trial. The original records set `expected_rows=2` for both cases and subtract the final count to get `lost_rows`. That gives `lost_rows=2` even when B's insert failed. B never saved a second fact. The success flag tracks A's commit alone. The follow-up test above checks the actual fact by name and samples transaction state *before* commit, since a successful commit would also leave the connection idle afterward.

### A peer can publish half a memory

Suppose A writes a fact and then an edge linking it to another record. B writes its own fact without an edge and commits between A's statements. After both workers finished, the main test found two facts and one edge in all 10 trials. That final count looks right.

To see what a reader could have seen earlier, I opened a separate connection after B committed but before A added its edge. In all 10 observations the reader saw both `fact-00` and `fact-01` and zero edges. A's `fact-00` was already visible. By the final read there was one edge. A check that runs only at the end misses the gap.

## Check the acknowledgement against the store

A separate detector test logged “saved” immediately after A's insert, **before** its commit. In all 5 trials B hit the duplicate and rolled back, A's later commit returned normally, and a fresh `SELECT COUNT(*)` returned zero. Both the writer and a monitor read `PRAGMA data_version` as 1 before and 1 after.

[SQLite documents `data_version`](https://www.sqlite.org/pragma.html#pragma_data_version) as a way to notice commits by other connections. The writer doesn't see its own commits through that counter, and the monitor had no committed change to detect. Neither reading can tell you whether a particular fact survived.

A count worked because the table started empty. In a live store, compare acknowledged IDs with the IDs a fresh reader returns for that batch. Another insert can hide a missing fact in the total. The [moving OFFSET export](https://baeseokjae.github.io/posts/agent-memory-offset-pagination-export-2026/) shows a different way to get the right count with the wrong IDs. If the row exists but retrieval still returns an older fact, check [read visibility](https://baeseokjae.github.io/posts/agent-memory-write-visibility-window-2026/) before retrying the write.

## Give the transaction one owner

For occasional writes, pass the file path and the finished fact into a worker. Do the embedding first, outside the transaction. This example uses the main fixture's schema and Python 3.12's `autocommit` argument:

```python
import sqlite3
from contextlib import closing

def save(path, fact):
    with closing(sqlite3.connect(path, autocommit=False)) as db:
        with db:
            row = db.execute("INSERT INTO memory(fact) VALUES (?)", (fact,))
            db.execute("INSERT INTO edge(fact_id, kind) VALUES (?, ?)",
                       (row.lastrowid, "derived"))
        return row.lastrowid
```

Call `await asyncio.to_thread(save, path, fact)` once for the pair. The [connection context manager](https://docs.python.org/3/library/sqlite3.html#how-to-use-the-connection-context-manager) commits on normal exit and rolls back on failure. The caller gets the ID only after the transaction succeeds. For a long-lived worker, you can reuse a connection it owns. Don't pass its cursor to the next worker.

The repair test used a different workload: two producers, five distinct fact-and-edge pairs each, and `BEGIN IMMEDIATE` for each pair. It didn't inject duplicates. These are the per-trial counts in both trials of each setup.

| Setup | Facts / edges | Recorded errors | Facts missing edges at last check |
|---|---|---|---|
| One connection per worker, WAL, 5,000 ms wait | 10 / 10 | 0 | 0 |
| One connection per worker, WAL, zero wait | 5 / 5 | 5 | 0 |
| Shared connection with a lock | 10 / 10 | 0 | 0 |
| One writer draining a queue | 10 / 10 | 0 | 0 |

The zero-wait test explicitly set `busy_timeout=0`. The recorded error samples read `OperationalError: database is locked`. The split depends on scheduling. A longer wait helped here, but it can't stop a peer from rolling back a shared transaction. For contention between independent writers, see the [multi-process write test](https://baeseokjae.github.io/posts/agent-memory-concurrent-write-loss-2026/).

If you must share a connection, keep every user of it under the same lock through commit **or rollback**. The lock test exercised success only. Its exception handler runs after releasing the lock, so don't copy that part: put `with db:` inside `with lock:` on a connection configured for transactional writes. With a queue, send the result or exception back to the producer. Enqueuing a fact is too early to tell the user it's saved.

## Reproduce the checks

The [method notes](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-sqlite-cross-thread-connection-2026/method.md) distinguish the duplicate retry from an earlier [scripted rollback](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-sqlite-cross-thread-connection-2026/fixture-scripted-rollback-v1.py). That script rolled back without a failed insert, so I excluded its [records](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-sqlite-cross-thread-connection-2026/results-scripted-rollback-v1.jsonl) from the comparison.

Download the [retry script](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-sqlite-cross-thread-connection-2026/retry.py) and compare its output with the [matched records](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-sqlite-cross-thread-connection-2026/retry.jsonl). For the other checks, use the [main script](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-sqlite-cross-thread-connection-2026/fixture.py), [trial records](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-sqlite-cross-thread-connection-2026/results.jsonl), [gap probe](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-sqlite-cross-thread-connection-2026/torn_gap_probe.py) and [gap observations](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-sqlite-cross-thread-connection-2026/torn_gap_probe.jsonl). Run the scripts in a new scratch directory without the downloaded records: the main script and gap probe overwrite their output files beside the scripts.

```bash
python3 retry.py > retry.jsonl
python3 fixture.py
python3 torn_gap_probe.py ./gap
```

These local tests use the standard library and temporary database files, without an agent framework or model. The main script writes 53 records. Its event waits have a ten-second limit but it ignores their return values. Check the logs and counts, and reject gap observations with `a_timeout` or `b_timeout`. The main comparison didn't complete the planned `isolation_level=None` plus explicit `BEGIN` or `autocommit=True` cases. Changing transaction mode alone doesn't give two callers separate connections.
