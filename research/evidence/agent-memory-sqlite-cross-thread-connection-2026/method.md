# Method: sqlite3 connection sharing across threads

Environment: Python 3.12.3 (GCC 13.3.0), SQLite 3.45.1, sqlite3.threadsafety=3, Linux 7.0.0-1020-oracle.
Scratch: assigned TMPDIR only. No network, no model, no GPU. Total synthetic data < 2 MiB.

Fixture: one file per trial; tables memory(id, fact UNIQUE, created_at) and edge(id, fact_id, kind);
journal_mode DELETE for arms A-D, WAL for the per-thread repair arm; synchronous default (FULL).
Interleavings are forced by threading.Event / threading.Barrier at named points; no sleep is used to create a race.

Run: `python3 fixture.py` from a copy of this directory (~12 s). Raw per-trial records: results.jsonl.

Arms as executed:
A  affinity default: INSERT executed from a second thread on a connection created in the main thread (N=10).
B  shared connection, check_same_thread=False, default legacy isolation:
   natural_commit (both distinct inserts in either order -> B commit -> A commit) and
   peer_rollback (A insert -> B duplicate insert -> IntegrityError -> B rollback -> A commit), both N=10.
C  torn pair: A fact -> ordered gap -> B commit -> A edge -> A commit, reader counts facts without edges (N=10).
D  reconciliation: writer success log vs SELECT COUNT(*) vs PRAGMA data_version on writer and monitor connections (N=5).
E  repairs, same 10-pair workload, 2 trials each: thread-local connection + WAL + busy_timeout 5000 and 0;
   one shared connection under a threading.Lock covering the whole transaction; one writer thread behind queue.Queue.

Scope limits: forced interleavings prove a window, not a frequency; N is small; results are functional, not a
throughput benchmark. The isolation_level=None + explicit BEGIN and autocommit=True cells were attempted but did not
complete inside the bounded run and are not reported. Do not quote a loss rate from this fixture.

## Write-stage addendum: in-gap probe (2026-12-18T06:48Z)

Arm C as recorded counted facts without edges *after* both threads joined, which cannot separate a torn group
from the peer writer's own edge-less fact (that fact has no edge by design). `torn_gap_probe.py` observes the gap
instead: writer B commits the shared transaction, then a separate connection reads the file before writer A has
inserted its edge row. Recorded in `torn_gap_probe.jsonl`, N=10, same host and versions as above.
Result: 10/10 trials showed writer A's fact visible on the separate connection with 0 edges present,
and 0 rows in any edge table at that moment. Run: `python3 torn_gap_probe.py <scratch-dir>`.

## Correction addendum (2026-12-18T06:55Z): B's failure is now a real statement

The first version of this fixture produced the losing arm B interleaving by calling
`conn.rollback()` in writer B unconditionally, so the record contained no exception for B and the article
described an error path that the script did not actually execute.

Changed in `fixture.py`: in `peer_rollback`, writer B now waits for A's fact to be inside the open
transaction and then inserts *the same fact*, which raises a real
`IntegrityError: UNIQUE constraint failed: memory.fact` inside that transaction; B's handler then calls
`rollback()`. Arm D's peer does the same. Ordering is still produced by `threading.Event` only.

Re-run on the same host (Python 3.12.3, SQLite 3.45.1, threadsafety 3), 53 records, all cells unchanged
except that B's exception is now recorded:

* A: `ProgrammingError` at `execute`, 0 rows, 10/10.
* B natural_commit: 2 rows, lost_rows 0, 10/10, no exception.
* B peer_rollback: 0 rows, lost_rows 2, `b_exc = IntegrityError: UNIQUE constraint failed: memory.fact`,
  `b_rollback = ok`, `a_commit = ok`, `a_in_transaction_after = false`, 10/10.
* C: rows 2, edges 1, fact_without_edge 1, 10/10 (the caveat in the article still applies; the in-gap probe
  carries the torn-write claim).
* D: rows 0, `data_version` [1,1] on writer and monitor, 5/5, now with a real B exception.
* E: busy5000 10/0, busy0 5 committed + 5 `OperationalError: database is locked`, shared_lock 10/0,
  queue 10/0, `fact_without_edge` 0 in every cell, 2 trials each.

Historical raw evidence is preserved unchanged and is *not* what the article reports:
`fixture-scripted-rollback-v1.py` and `results-scripted-rollback-v1.jsonl` are the pre-correction script and
its 53 records (scripted `rollback()`, no B exception). `torn_gap_probe.py` is unchanged; its records were
re-generated on this run and still show `a_fact_visible_without_edge = true` in 10/10.

Scope note this correction adds: the failing statement is one specific, deliberately injected failure
(a duplicate `UNIQUE` insert). The mechanism — a peer's handler rolling back a transaction it shares with
another thread — is the same for any error that reaches a `rollback()`, but only this error class is measured.

## Counting acknowledgements and comparing ownership (2026-12-28 08:35:56 UTC)

Use `results.jsonl` (December 18, 06:54:49–51 UTC) for A–E and `torn_gap_probe.jsonl`
(06:54:56–57 UTC) for the gap. The earlier scripted records are historical only.
In B the constant expected_rows=2 counts attempts. In the duplicate case lost_rows=2
is arithmetic against that constant, not two acknowledgements. Only A inserted and
reported success. D logs saved before commit. E opens a connection per worker in
the WAL cases without using the declared threading.local object. It samples at most
three errors per trial, does not observe the gap and does not exercise the lock's
exception path. Its rollback is outside the lock. The queue consumer does not forward
exceptions. Treat these as workload observations, not production implementations.

Run `python3 retry.py > retry.jsonl` separately. A holds a pending unique fact while
a pool worker tries the same SQL, either on A's connection or its own, with zero
lock wait on both. A waits for the worker's error handling before checking transaction
state and committing. Only after commit returns does it acknowledge f00. Compare that
key with the fresh reader's stored list. Ten trials per setup, alternating setups,
one fresh local file per trial. This test measures the direction of the difference,
not a loss rate. The ordered wait is a test device, not a recommended service pattern.
