---
title: "Deleting 90% of Your Agent's Memory Freed No Disk: The Freelist, the VACUUM and the Stall"
date: 2026-12-17T19:25:00+00:00
lastmod: 2026-12-17T19:52:00+00:00
tags:
  - sqlite vacuum freelist
  - agent memory disk space
  - database file does not shrink
  - sqlite incremental_vacuum
  - auto_vacuum conversion
  - sqlite database is locked
  - vacuum into compact copy
  - sqlite page_count freelist_count
  - agent memory storage lifecycle
  - reclaim disk space sqlite
description: "On one host, deleting 90% of a 40,000-fact SQLite store reclaimed zero bytes: the file stayed at 164 MB with 36,085 free pages. Measured: full VACUUM time and writer stall, incremental reclamation, and VACUUM INTO, with the harness published."
cover:
  image: "/images/agent-memory-vacuum-space-reclaim-2026.png"
  alt: "Three horizontal bars comparing the same SQLite memory store: 164,241,408 bytes after inserting 40,000 facts; still 164,241,408 bytes after deleting 90% of them, with 36,085 free pages of 147,804,160 bytes shaded inside the file; and 16,433,152 bytes after a full VACUUM that stalled the live writer for 3.2 seconds."
  relative: false
draft: false
schema: "schema-agent-memory-vacuum-space-reclaim-2026"
---

A memory job that deletes expired facts is easy to trust. The row count drops, the remaining rows still answer, `PRAGMA integrity_check` prints `ok`, and the nightly log line says the cleanup succeeded. Every one of those signals is true. None of them is about the file.

On SQLite with the default `auto_vacuum=0`, a delete does not give a single page back to the filesystem. The pages move to a freelist inside the same file, and the file keeps the size it reached at its high-water mark. Every backup, every image layer, every off-site upload and every restore then carries those dead pages, and the disk that filled once fills again. When it does, the failure arrives as a write error, not as a storage report — the moment described in [what survives when the disk is full](/posts/agent-memory-disk-full-partial-write-2026/).

This page is one deterministic measurement of that lifecycle on one host, and of what it costs to undo it. A 40,000-fact store with 2,048-byte payloads was built, 90% of it was deleted, the freed space was refilled with new facts, and then four reclamation paths were timed on the same file: a full `VACUUM` while idle, a full `VACUUM` with a live writer, conversion to incremental auto-vacuum followed by bounded `PRAGMA incremental_vacuum` calls, and `VACUUM INTO` as a compact copy. The harness, the exact pragmas and the per-arm raw rows are published at the paths listed under Method, so the numbers can be re-run rather than believed.

## What a 90% delete leaves in the file

The fixture seeds 40,000 rows whose payload is derived from `sha256(row_id)`, so the file is reproducible byte for byte: 164,241,408 bytes, `page_size` 4096, `page_count` 40,098, `freelist_count` 0, `auto_vacuum` 0, `journal_mode` delete, 81,920,000 bytes of live payload.

Deleting 36,000 of those rows in a single transaction took 6,780.8 ms and changed exactly one of the four quantities that matter.

| Quantity | After insert | After deleting 90% | Change |
| --- | --- | --- | --- |
| File bytes | 164,241,408 | 164,241,408 | 0 |
| `page_count` × 4096 | 40,098 pages | 40,098 pages | 0 |
| `freelist_count` | 0 | 36,085 pages | +36,085 |
| Live payload bytes | 81,920,000 | 8,192,000 | −73,728,000 |
| `PRAGMA integrity_check` | ok | ok | unchanged |

That freelist is 147,804,160 bytes — 90.0% of the file — held inside a file that now stores 8,192,000 bytes of facts. The SQLite PRAGMA reference states the rule directly: with auto-vacuum disabled the database file "remains the same size" and freed pages are "reused for subsequent inserts", so "no database file space is lost. However, the database file does not shrink" ([SQLite PRAGMA reference](https://www.sqlite.org/pragma.html#pragma_auto_vacuum)).

A copy taken immediately after the delete is 164,241,408 bytes: byte-identical in size to the pre-delete original, and 20.05 times the live payload it contains. This is a size measurement, not a consistency test — whether a copy taken under live writes holds all committed rows is a separate problem, measured in [the WAL backup comparison](/posts/agent-memory-wal-backup-snapshot-2026/). Here the capture is complete and still oversized, which is the more common and quieter failure.

## The freelist is not lost space, and that is the problem

The natural next question is whether those 147 MB are wasted. They are not. Inserting 30,000 new facts — 60,000,000 bytes of payload — into the post-delete file took 6,638.9 ms and grew the file by zero bytes. The freelist absorbed the writes, falling from 36,085 pages to 6,010, and the file ended the arm at 164,241,408 bytes holding 34,000 live rows and 69,632,000 bytes of payload.

So a non-shrinking file is not automatically a problem. It is a problem in two specific situations:

* **The working set shrank permanently.** If the agent's memory moves from 40,000 active facts to 4,000 for good, the high-water mark is now pure overhead that every backup pays for.
* **The growth was a burst.** A backfill, a re-index, a bad import or a verbose tool-result table pushes the file to 10× its steady size once. Without reclamation that peak is the file's size forever, because the freelist only serves future inserts.

In this run the file stopped growing only because the new inserts fit inside the free pages; 6,010 pages (24,616,960 bytes) were still unused at the end, which is roughly 6,000 more rows of this width before growth would resume. That break-even point is arithmetic for this fixture, not a constant: it depends on row width, page fill and the delete pattern. The durable statement is the one from the docs — the file does not shrink — and the operational consequence is that capacity has to be sized on the high-water mark, not on the live row count.

## What a full VACUUM actually costs

`VACUUM` is the direct answer, and the documentation is unusually plain about its shape: it "works by copying the contents of the database into a temporary database file and then overwriting the original with the contents of the temporary file", which is why "as much as twice the size of the original database file is required in free disk space" ([SQLite VACUUM](https://www.sqlite.org/lang_vacuum.html)). The 164 MB file therefore needs a second copy's worth of room before it can be made smaller.

| Run | Wall time | File before | File after | Bytes reclaimed | `page_count` after | Peak free-space delta |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | 3,436.1 ms | 164,241,408 | 16,433,152 | 147,808,256 | 4,012 | 46,600,192 |
| 2 | 3,539.9 ms | 164,241,408 | 16,433,152 | 147,808,256 | 4,012 | 46,600,192 |
| 3 | 3,626.7 ms | 164,241,408 | 16,433,152 | 147,808,256 | 4,012 | 30,937,088 |

Median wall time 3,539.9 ms for 147,808,256 bytes reclaimed, `freelist_count` 0 afterwards, and the three repeats produced identical sizes. The peak free-space delta was sampled from `statvfs` every 10 ms on a separate thread, 336–354 samples per run, so it is a lower bound: between 30,937,088 and 46,600,192 bytes, or 0.19–0.28 of the file.

That last column contradicts the assumption most capacity plans are built on. The documented ceiling is "as much as twice the file", but this rewrite is of a database that is 90% empty, so the temporary file it writes is small. A store deleted down to 10% needs far less headroom to compact than the docs' worst case suggests — while a store that is mostly live would need close to a full second copy. The honest rule is to check free space against the live size, not against the current file size.

The other result in that table is the one operators forget to budget for. The compacted file is 16,433,152 bytes for 8,192,000 bytes of live payload: 2.0× the data, because 2,048-byte rows in 4,096-byte pages leave about half of each page unused. Comparing `length(payload)` to the file size will always show a large gap, even after a perfect compaction. The number to compare is `page_count * page_size` against what the rows actually need, which is the same arithmetic that makes a "the model got slower" investigation turn into a page-count reading in [the restore drill](/posts/agent-memory-restore-drill-2026/).

## The writer pays the whole rewrite

`VACUUM` is a write operation, and the docs say so: it is "a write operation and so if another database connection is holding a lock that prevents writes, then the VACUUM will fail". In practice a memory store's own writer is the connection holding that lock, and the question is not whether it fails but for how long it waits.

A second process inserted one 512-byte fact every 20 ms into the same file while the parent ran `VACUUM`. Three runs, varying only the writer's busy timeout:

| Run | Writer busy timeout | Writer attempts | Committed | Errors | Longest writer stall | `VACUUM` wall |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | 5.0 s | 5 | 5 | none | 3,221.8 ms | 3,570.8 ms |
| 2 | 0.0 s | 36 | 4 | 32 × `SQLITE_BUSY` | 3,208.9 ms | 3,567.6 ms |
| 3 | 5.0 s | 4 | 4 | none | 3,131.3 ms | 3,464.0 ms |

With a 5-second busy timeout, nothing failed and every attempt committed — the writer simply paid up to 3,221.8 ms of latency, essentially the whole rewrite. With no busy timeout, 32 of 36 attempts died with `SQLITE_BUSY`, which is the `database is locked` error most agent frameworks surface as a write failure. The 5-second timeout absorbed the stall here because the rewrite of a 164 MB file took under four seconds; on a larger file, or a slower disk, the same code fails, and the failure is a function of file size rather than of anything the agent did. Python's `sqlite3` connection `timeout` defaults to five seconds and is exactly the budget that decides which of the two rows above you get ([Python sqlite3 module](https://docs.python.org/3/library/sqlite3.html#sqlite3.connect)).

This is also why "VACUUM blocks writers" is too blunt to act on. The measured statement is narrower and more useful: for the duration of the rewrite, the writer's queue is paused; whether that pause becomes an error depends entirely on its retry budget, and the pause is proportional to the bytes being rewritten.

## Converting to incremental: the pragma is not the fix

The standard advice is to switch to `auto_vacuum=INCREMENTAL` and reclaim in small steps, and the documentation explains both halves: in incremental mode "the separate incremental_vacuum pragma must be invoked to cause the auto-vacuum to occur", and changing an existing file from `none` to `incremental` "can only occur when the database is new ... or by running the VACUUM command" ([SQLite PRAGMA reference](https://www.sqlite.org/pragma.html#pragma_incremental_vacuum)).

That conversion is not free, and it is the dominant cost of the whole strategy. Setting `PRAGMA auto_vacuum=INCREMENTAL` and then running `VACUUM` took 3,465.1 ms and 3,378.3 ms in two runs, reclaimed 147,787,776 bytes, moved the file from 164,241,408 to 16,453,632 bytes with `page_count` 4,017, and left `auto_vacuum` reporting 2. In other words the one-time conversion *is* the full VACUUM, with the same writer stall, and it happens before any bounded reclamation can begin.

After conversion, deleting 400 of 4,000 surviving rows took 170.1 ms and put 400 pages (1,638,400 bytes) on the freelist. Then the part that is easy to get wrong in Python:

* 40 calls to `PRAGMA incremental_vacuum(200)` without reading the returned rows moved 40 pages of page accounting in 452.17 ms (longest single call 24.99 ms) — `page_count` 4,017 → 3,977, one page per call — and the file's byte count fell by 163,840 bytes over the 40 calls. In the A/B follow-up on two identical copies the same undrained form moved the same 40 pages but released 0 bytes on disk.
* 2 calls to the same pragma with the cursor drained via `fetchall()` reclaimed all 400 pages and all 1,638,400 bytes in 78.55 ms, the longest call 42.89 ms, with `page_count` falling monotonically.

The pragma takes a page count, so 40 calls at `incremental_vacuum(200)` look as though they should be allowed to release 8,000 pages. They moved 40. The measured rule is therefore narrower than "it does nothing": an undrained call releases at most one page, whatever `N` you pass, and the bytes may not leave the file at all — 163,840 bytes in the corrected run, zero in the A/B copy. The most consistent explanation is that the work happens as the statement's result rows are stepped, so a driver that executes the pragma and throws the cursor away takes a single step and returns a single row; that is an inference that fits these rows rather than something the fixture instrumented. Either way the operational consequence is the same and it is the one that produces the "incremental auto-vacuum does nothing on my machine" report: size the call against a per-call cost of one page unless you drain the cursor, and drain it — `page_count` fell monotonically in every drained call, and one call then honoured its whole allowance, which is what makes a small `N` useful inside a write path.

The trade is therefore explicit: pay one full rewrite *once* to convert, then reclaim in bounded steps whose worst-case stall you choose. If you never convert, the incremental pragma is a no-op; if you convert on a schedule you have not measured, you have just moved the stall, not removed it.

## VACUUM INTO: a compact copy instead of a rewrite

`VACUUM INTO` is the documented non-write form — it writes the vacuumed database to a new file and leaves the source alone. The VACUUM page's exact clause is that "VACUUM (but not VACUUM INTO) is a write operation and so if another database connection is holding a lock that prevents writes, then the VACUUM will fail" ([SQLite VACUUM](https://www.sqlite.org/lang_vacuum.html)), so a write-preventing lock makes the in-place rewrite fail without making the copy fail. That is a narrower statement than "it runs while another connection holds a write lock", which this fixture did not test — a write lock can block the readers too. On the post-delete file it produced the same compact size as the in-place rewrite:

| Run | Wall time | Output bytes | Source bytes | Peak free-space delta |
| --- | --- | --- | --- | --- |
| 1 | 443.1 ms | 16,433,152 | 164,241,408 | 16,785,408 |
| 2 | 320.5 ms | 16,433,152 | 164,241,408 | 24,805,376 |
| 3 | 641.0 ms | 16,433,152 | 164,241,408 | 23,543,808 |

Between 320.5 and 641.0 ms, against 3,436.1–3,626.7 ms for the in-place rewrite of the same file: a 5–11× speed-up depending on which repeat is paired with which, with the extremes at 3,436.1/641.0 = 5.4× and 3,626.7/320.5 = 11.3×. The reason is that the result is written once instead of copied back over the source. The source file is untouched afterwards, which makes this the safe shape for a backup or export job: write the compact copy to a second path, move it into place when the writer is quiet.

It is not a drop-in replacement for reclamation. The original file keeps its high-water mark until something replaces it, so `VACUUM INTO` solves "the copies and the uploads are too big" and leaves "the live file is too big" to a swap you have to perform. And its consistency as a snapshot is out of scope here — that is the question measured in [the WAL backup comparison](/posts/agent-memory-wal-backup-snapshot-2026/), not this one.

## The arithmetic to run before the disk fills

Everything above reduces to a few queries and one decision rule.

Read the four quantities, not the row count:

```sql
SELECT page_count, freelist_count, page_size,
       page_count * page_size AS file_bytes_estimate
FROM pragma_page_count(), pragma_freelist_count(), pragma_page_size();
```

Then compare `freelist_count * page_size` with the file size. In this fixture it was 147,804,160 of 164,241,408 bytes — 90% of the file was free pages, and no row count, latency graph or integrity check would have said so. The comparison has a direct cost consequence: a nightly upload of a 164 MB file that holds 8 MB of facts is 20× the transfer it needs to be, and a restore from it is 20× the pages to read, which is why a "slow restore after cleanup" investigation belongs here rather than in the model's context window.

The decision rule that survived the measurements:

* **Assume the file never shrinks.** Size disk, backups, volume snapshots and image layers on the high-water mark, and treat `freelist_count * page_size` as bytes you are paying for.
* **Do not put a full `VACUUM` in the agent's write path.** It pauses the writer for the whole rewrite — 3,131.3–3,221.8 ms here at 164 MB — and it fails the writer outright when the retry budget is shorter than the rewrite. Run it in a maintenance window, or not at all.
* **If you must reclaim continuously, convert once and step.** The conversion costs a full rewrite (3,378.3–3,465.1 ms here), after which bounded `incremental_vacuum(N)` calls with a drained cursor reclaimed 400 pages in 2 calls of at most 42.89 ms. Pick `N` from the stall you can afford, not from the size of the freelist.
* **Use `VACUUM INTO` when the copies are the problem.** 320.5–641.0 ms for a compact 16,433,152-byte copy, with the source untouched.
* **Expect roughly 2× overhead over payload even after compaction** (16,433,152 bytes for 8,192,000 bytes here). A file that is twice its payload is not necessarily bloated.

The last point is the one that changes how the symptom is read. A memory store is not a log file that can be truncated; it is a page file whose size is set by its worst day. Row-level deletion is a correctness operation and it works — the deleted facts are gone, as the row-level test in [delete semantics](/posts/agent-memory-delete-semantics-test-2026/) asks, and no write was lost here. Reclaiming the bytes is a separate maintenance operation with its own price, and the two should never be scheduled as if they were the same job.

## Method, artifacts and limits

One host: Linux 7.0.0-1020-oracle aarch64, 2 vCPU, Python 3.12.3, `sqlite3.sqlite_version` 3.45.1 — the build linked into that Python, not the newer library noted when the experiment was planned. One page size (4096), one journal mode (`delete`, no WAL run), one table, one payload width (2,048 bytes of TEXT), `auto_vacuum=0` except in the conversion arm. The fixture seeds 40,000 rows with `created_at`, a namespace column and a `sha256(row_id)`-derived payload, inserts in batched transactions, and rebuilds identically on each run; the seed and byte totals were identical across runs.

Timed arms were repeated three times and every row is published rather than a mean; "median" here means the middle of three. Peak free space is sampled at 10 ms from a thread, so it is a lower bound on the true maximum. The live-writer arm used a 512-byte payload at a 20 ms cadence, not a real agent's mix. The incremental arm needed three passes: the first removed 100% instead of 10% of the rows, the second left the pragma's result rows unread, and a third A/B test on two identical copies established that draining is what releases the full page allowance per call. All three are kept instead of overwritten, because the intermediate results are the finding. The 164 MB fixture is larger than the "under 150 MB" the plan targeted: 2,048-byte TEXT rows occupy roughly 4,096 bytes of page each, so the file was kept and the deviation reported rather than extrapolated from a smaller store.

The harness and raw rows are published, so the measurements can be re-run rather than taken on trust: [method.py](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-vacuum-space-reclaim-2026/method.py), [raw.json](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-vacuum-space-reclaim-2026/raw.json), [method_arm_e_corrected.py](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-vacuum-space-reclaim-2026/method_arm_e_corrected.py), [arm_e_corrected.json](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-vacuum-space-reclaim-2026/arm_e_corrected.json), [method_arm_e_drain.py](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-vacuum-space-reclaim-2026/method_arm_e_drain.py) and [arm_e_drain_test.json](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-vacuum-space-reclaim-2026/arm_e_drain_test.json). The scripts are stdlib-only, use no network, and contain no credentials or personal data.

## Where this sits in the cluster

This is the storage lifecycle that ends in [the disk-full write failure](/posts/agent-memory-disk-full-partial-write-2026/), and the reason a restore can be slow while its files are [complete](/posts/agent-memory-restore-drill-2026/). It deliberately does not re-measure the five write-path quantities defined in [the write-path reliability protocol](/posts/agent-memory-write-path-reliability-2026/), which covers whether writes arrive at all rather than how many bytes they leave behind, and it says nothing about concurrent writers losing updates, measured in [the concurrent write test](/posts/agent-memory-concurrent-write-loss-2026/). For where storage sits among the other properties of a memory layer, the [agent memory architecture guide](/posts/agent-memory-architecture-guide-2026/) is the hub.
