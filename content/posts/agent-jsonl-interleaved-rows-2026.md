---
title: "Interleaved Trace Rows: Why an Agent's JSONL Log Loses Lines Nobody Noticed Dropping (2026)"
date: 2026-12-23T06:58:00+00:00
description: "A fixture on one Linux host with 4 writers x 2,000 records: json.dump to an append handle with write_through=True and no per-record flush produced 14-36 malformed lines out of 8,000 in all eight trials, including records spliced inside another record's pad field, while json.dumps plus one write, one os.write per record, and a single-writer control produced zero; flock around json.dump did not help because the lock ends before the 8 KiB binary buffer is flushed."
draft: false
tags:
  - JSONL log corruption
  - atomic append
  - O_APPEND
  - partial line
  - agent trace log
  - concurrent writers
schema: schema-agent-jsonl-interleaved-rows-2026
cover:
  image: /images/agent-jsonl-interleaved-rows-2026-presentation.svg
  alt: "Horizontal bar chart titled 'Malformed lines per 8,000 records'. Three red bars for json.dump with write_through=True and no per-record flush reach 18, 30 and 14 malformed lines; two amber bars for flock around json.dump reach 8 and 10; four teal zero marks sit at the axis for json.dump with flush per record, json.dumps plus one write, one os.write per record, and the single-writer control."
  caption: "Malformed lines out of 8,000 records after every writer exited, 4 writers x 2,000 records on one ext4 host. A spliced line and its fragment are both counted; a zero bar is 0 of 8,000. Derived from raw_results.json."
  relative: false
  hidden: false
images:
  - /images/agent-jsonl-interleaved-rows-2026-presentation.svg
lastmod: 2026-12-23T06:59:00+00:00
---

A supervisor and its worker both write step records to `runs/agent.jsonl`. Each opens the file with `open(path, "a")`, which on Linux means `O_APPEND`, so each `write()` lands at the current end of the file. Nothing crashes. The run finishes, the file is 1.3 MB, and the trace looks fine: every line that is there parses. The trace is short by a few dozen records, and the ones that are missing were the interesting ones — the error path, the retry, the step where the tool call failed.

This article is about that specific failure: two or more processes appending records to one `.jsonl` file, where the file is the right file and the bytes are complete, but the records are not units. `O_APPEND` makes a `write()` call land at end-of-file. It does not make a record land as one `write()` call. When one record reaches the descriptor as several small writes, a second writer's flush can fall between them, and the result is a line holding two records and a second line holding the tail of the first.

## The short version, with numbers

A fixture on one Linux host (aarch64, kernel 7.0.0-1020-oracle, CPython 3.12.3, ext4 on `/dev/sda1`, 2 vCPU) ran 4 writer processes against one file, 2,000 tagged records each, and then read the file after every writer had exited:

| arm (4 writers x 2,000 records, 100 B padding) | trials | records parsed / expected | malformed lines | spliced | fragments |
| --- | --- | --- | --- | --- | --- |
| `json.dump`, `write_through=True`, no per-record flush | 3 | 7,982 / 7,970 / 7,986 of 8,000 | 18 / 30 / 14 | 3 / 3 / 3 | 15 / 27 / 11 |
| `json.dump` + `flush()` after each record | 3 | 8,000 of 8,000, all three | 0 | 0 | 0 |
| `json.dumps` + one `write()` + `flush()` | 3 | 8,000 of 8,000, all three | 0 | 0 | 0 |
| one `os.write()` per record on `O_APPEND` | 3 | 8,000 of 8,000, all three | 0 | 0 | 0 |
| `flock(LOCK_EX)` around `json.dump` | 3 | 7,992 / 7,992 / 7,990 of 8,000 | 8 / 8 / 10 | 3 / 3 / 3 | 5 / 5 / 7 |
| single writer control | 1 | 2,000 of 2,000 | 0 | 0 | 0 |

A second capture run of the same tearing shape added five more trials with the same 4 x 2,000 x 100 B configuration, keeping the full row for each: 27, 34, 36, 24 and 23 malformed lines, with 7,973 / 7,966 / 7,964 / 7,976 / 7,977 records parsed of 8,000. Across the eight trials of that shape the range is 14 to 36 malformed lines, or 0.2% to 0.5% of records.

The loss is small — which is why it survives review. It is also not random: the records that vanish are the ones that happened to straddle a flush of the writer's binary buffer while another writer was appending.

## Why an append-mode record is not a unit

`open(2)` documents `O_APPEND` as an offset rule: "The file is opened in append mode. Before each write(2), the file offset is positioned at the end of the file, as if with lseek(2). The modification of the file offset and the write operation are performed as a single atomic step." ([man7.org open(2)](https://man7.org/linux/man-pages/man2/open.2.html)). Every sentence in that clause is about a `write()` call. None of it says anything about how many `write()` calls your serializer needs, or that two calls from the same record are adjacent in the file.

That is the whole bug. `json.dump(obj, f)` is documented as writing a "JSON formatted stream to fp" ([json.dump — json module](https://docs.python.org/3/library/json.html#json.dump)): it does not serialize to memory and hand you a string, it walks the object and calls `f.write()` for each token — the opening brace, each key, each colon, each value, each comma.

The arm that tore in this fixture opens the file in text mode and then calls `f.reconfigure(write_through=True)`, which makes the text layer hand every one of those fragments straight down, without a text buffer. A record still is not one write, because the layer underneath is buffered: `open()` wraps the buffered binary object inside the text wrapper ([io — Core tools for working with streams](https://docs.python.org/3/library/io.html)), and that binary buffer held 8,192 bytes on this host (`io.DEFAULT_BUFFER_SIZE`, read at run time). Fragments accumulate there and reach the descriptor when the buffer fills or the handle closes, so the boundary that cuts a record in half is the binary buffer's boundary, not the text buffer's.

The shape most code actually uses — the default buffered text handle with no per-record flush — was not measured here; the only buffered arm in this fixture calls `flush()` after every record and lost nothing in three trials. What the numbers below establish is narrower and still useful: a `json.dump` record is a stream of fragments, and no amount of text-layer unbuffering turns that stream into a unit.

`strace -e trace=write` on this host counts it directly, 20 records per shape, and `counts.py` in the evidence directory regenerates the whole table:

| record size (bytes) | `json.dump`, `write_through=True`, no `flush()` | `json.dump` + `flush()` per record | `json.dumps` + one `write()` | one `os.write()` |
| --- | --- | --- | --- | --- |
| 35 (pad 0) | 1 write for 20 records | 20 | 20 | 20 |
| 135 (pad 100) | 1 write for 20 records | 20 | 20 | 20 |
| 4,035 (pad 4,000) | 20 | 20 | 20 | 20 |
| 20,035 (pad 20,000) | 41 (2.05 per record) | 60 (3.0 per record) | 20 (1.0) | 20 (1.0) |

Two things fall out of that table. First, with no per-record flush, twenty small records produced one write call in total — they were still sitting in the binary buffer when the handle closed, so nothing about them was aligned to anything. Second, even with `flush()` after every record, a 20 KB record still reaches the descriptor as three `write()` calls. Flushing per record is not the same promise as writing per record. Only `json.dumps` plus one write, or a single `os.write()` of the encoded line, gives you exactly one call per record.

## What a tear looks like

These are two real lines from the capture run, trimmed in the middle of the padding and in the digits of the timestamp. The first is one line of 191 bytes at offset 4,035 of trial 4: the front of writer `w1`'s 26th record, cut right after its `"pad": ` key, with writer `w0`'s first record written whole into the space where `w1`'s pad string should be.

```
{"tag": "w1", "seq": 25, "pad": {"tag": "w0", "seq": 0, "pad": "xxx…", "ts": 1798…}
```

The second is 164 bytes at offset 667,166 of trial 1, and it begins like a normal record but parses as nothing: the separator after `"pad"` is duplicated, so the key is followed by `: : ` and the rest of the line is a pad value with no key in front of it.

```
{"tag": "w3", "seq": 900, "pad": : "xxx…", "ts": 1798…}
```

Both fail `json.loads`, and both are one line each, so a loader that does `json.loads` per line inside a `try` and `continue`s on exception drops them, increments no counter, and returns a trace that is at least two records short and perfectly shaped.

The two halves of a cut record are not written next to each other, which is why the damage is not repairable by a smarter parser: the truncated writer keeps filling its binary buffer with the records that follow, and the remainder of the cut record reaches the file only at that writer's next flush, with other writers' complete records in between. One half carries the tag and the sequence number, the other carries the timestamp and the closing brace, and nothing in the file says the two belong together.

`flock` is the arm that surprises people. Locking `LOCK_EX` around `json.dump` serialized the writers and still left 8, 8 and 10 malformed lines. The lock protects the critical section, but the bytes written inside that section may still be in the binary buffer when the lock is released; the flush happens later, when the buffer fills, which is inside a different record's critical section. A lock around writes that do not reach the file does not lock the file.

## The reader's half: a partial line is not corruption

The writer-side tear and the reader-side race look alike in a log and are different bugs. A tailer that reads at end-of-file can catch a line before its newline has been written. That is not a malformed file; it is a truncated read, and it resolves on the next poll.

A separate probe ran the same 4-writer x 2,000-record load with a tailer polling the file throughout. With one write per record — a shape that leaves the file intact — two trials ended with 0 malformed lines on disk while the tailer recorded 3 and 1 reads whose last bytes had no newline yet. Those partial reads were real observations of a healthy file mid-append. In the same probe, the `json.dump` arm happened not to tear in its two trials (0 malformed), so that probe supports only the reader-side half; the tear itself is the eight-of-eight result above.

The practical rule follows from the two shapes: a fragment with no trailing newline at read time is a read boundary, and the same bytes are complete on the next poll. A line that holds `{"tag"` twice, or a line that ends mid-field, is a file that is already wrong and will stay wrong.

## Detecting it instead of skipping it

Three checks make the failure loud, and each one is cheap enough to run in production:

1. Count what you expect. Every writer should log its own final count, and the loader should compare the parsed total against the sum it was told to expect. In the fixture the gap was 14 to 36 records out of 8,000 — invisible to any per-line validator, obvious to a count.
2. Count per tag. Each malformed line removes at least one record from one writer's sequence. Grouping parsed records by `tag` and comparing against the per-writer total localises the loss to the writer that was flushing at that moment, and the missing `seq` values are contiguous.
3. Fail on the malformed line, not past it. Emit the byte offset and the first 200 bytes of the offending line, then stop or open a quarantine file. A loader that skips silently is the mechanism by which a corrupt trace becomes a clean-looking report.

A reader that must be tolerant of a tailer's partial read can distinguish the two cases from the byte itself: if the record has no trailing newline at the moment of reading and a later poll completes it with valid JSON, the file is fine. If the line parses as invalid JSON and never becomes valid, it is a tear and the run it describes is incomplete.

## The writer fix, in order of strength

The strongest fix is one `write()` per record. `os.write(fd, line.encode())` on a descriptor opened with `O_APPEND` produced zero malformed lines across three trials, and it is exactly one syscall per record at every padding size measured here. `json.dumps(obj) + "\n"` followed by a single `write()` and `flush()` behaved the same on this fixture, but note the table above: at 20 KB per record the `json.dump` + `flush()` variant still split the record into three calls, so the guarantee comes from serializing first and writing once, not from the `flush()`.

Two weaker options are worth naming because they are common. Per-writer files (`agent.{pid}.jsonl`, merged by the reader) remove the contention entirely and cost a merge step. A `flock` around a handle that is not flushed inside the lock does not work — measured here, three trials, 8 to 10 malformed lines each.

`O_APPEND` writes are atomic with respect to the file offset on a local filesystem, which is what makes the single-write fix hold. That is a local-file guarantee. NFS and SMB clients, and container overlay filesystems under some mount configurations, implement append semantics differently, and nothing in these measurements covers them; the syscall count per record is what to check on those mounts before assuming either behaviour. The same caution applies to `writev`, which is one call but not necessarily one atomic append everywhere.

## What this does and does not say

The measurements are a local author verification on one host, one filesystem and one Python build; the fixture scripts, the raw per-arm rows, the capture rows with their sample lines and the syscall counts are kept in this repository's `research/evidence/agent-jsonl-interleaved-rows-2026/` directory and are not offered as a reader download. The tables above print every number the article uses, and the checks are reproducible with `strace -e trace=write` and a JSONL file of your own in a few minutes. No search-volume or adoption figure is asserted.

The scope boundary is the record size, the writer count and the buffering of the shape that tore: 35 B to 20 KB records, 1, 2 and 4 writers on one ext4 mount, and a text handle with `write_through=True` and no per-record flush. The default-buffered text handle with no flush was not measured, so this article does not claim a rate for it. Nothing here measures a case where the reader is a network client, and nothing asserts a loss rate for a production workload — the fixture ran 8,000 records in about 0.15 s, far faster than a real agent writes, and a slower writer produces fewer boundary collisions, not zero.

If your agent's trace file is shorter than the count its writers reported and every line in it parses, you are not looking at a mystery. You are looking at a record that was never one write.

Related: [why a log stays alive after rotation](/posts/agent-log-rotation-open-fd-2026/), [what a full disk does to a partial write](/posts/agent-memory-disk-full-partial-write-2026/), [what a harness truncating a tool result hides](/posts/agent-tool-result-truncation-loss-2026/), and [the per-turn time budget that decides how often you flush](/posts/local-agent-turn-time-budget-2026/).
