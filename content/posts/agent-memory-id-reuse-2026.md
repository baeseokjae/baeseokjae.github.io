---
title: "SQLite Reused a Deleted Agent Memory ID. The Audit Log Found the Wrong Fact"
date: 2026-12-28T07:45:23Z
lastmod: 2026-12-28T07:45:23Z
description: "A SQLite audit lookup returned billing advice for a deleted storage policy. See how to prevent ID reuse and catch stale FTS5 hits that pass a row count check."
draft: false
tags: ["agent memory", "SQLite", "FTS5", "data integrity"]
schema: schema-agent-memory-id-reuse-2026
cover:
  image: "/images/agent-memory-id-reuse-2026.png"
  alt: "The SQLite audit lookup for memory ID 2 returned platform storage policy before deletion, no row after deletion, and billing timeout policy after two inserts."
  hidden: false
---

The audit entry for memory 2 said `platform storage policy`. After I cleared the memory table and inserted two facts, the same lookup returned `billing timeout policy`. The audit entry hadn't changed. SQLite had assigned 2 to a new row.

If a reference outlives a row, **give the fact an ID you never reissue**. For a single SQLite table with automatic integer keys, `INTEGER PRIMARY KEY AUTOINCREMENT` prevented both cases of accidental reuse I tested: clearing the table and pruning its highest ID. It left the old references unresolved. That's a useful result for an audit reader, provided it displays “deleted” or “unavailable” instead of guessing.

A search for `platform` also returned the billing policy in a separate test. That one didn't require automatic ID allocation at all. The fix depends on whether you got the wrong fact by ID or by keyword.

## Follow one reference through a prune

I seeded each database with 5,000 synthetic facts. In the audit case I copied the ID and original text into a separate table before deleting the memories. The text gives the test an independent answer key. An application that saves only the number can't make this comparison later.

```sql
SELECT a.memory_id, a.expected_body, m.body AS current_body
FROM audit AS a LEFT JOIN memory AS m ON m.id = a.memory_id
WHERE a.seq = 1;
```

Immediately after deletion, `current_body` was NULL. After inserting `deploy window` for session alpha and `billing timeout policy` for beta, the join succeeded again. A monitor that counts broken links would have reported a recovery.

[SQLite normally chooses one more than the largest live rowid](https://www.sqlite.org/autoinc.html), starting at 1 for an empty table. Deleting an interior row while larger IDs survive doesn't normally free that number for the very next automatic insert. To test retention without emptying the table, I made row 4 point to row 5,000 through `superseded_by`, then deleted just 5,000.

| Reference kept | New automatic IDs | Reused per run | Final lookup |
|---|---|---|---|
| S: caller keeps 2 | 1, 2 | 2/2 | Wrong fact |
| A: audit keeps 2 | 1, 2 | 2/2 | Wrong fact |
| F: caller keeps 2, AUTOINCREMENT | 5,001 and 5,002 | 0/2 | Missing |
| R: row 4 points to 5,000 | 5,000 | 1/1 | Wrong fact |
| RA: same link, AUTOINCREMENT | 5,001 | 0/1 | Missing |

Each row describes all five repeats of that case. Both retention links dangled between deletion and insertion. Only R acquired a target again, and the new billing fact had nothing to do with the policy it supposedly superseded.

Whether row 4 reappears in recall depends on the reader. A filter on `superseded_by IS NULL` still excludes it because the pointer contains a number. A reader that hides a fact only when its successor exists would show row 4 during the gap and hide it again in R. The probe measured the joins, not an agent's choice of filter.

## When both search terms find the new text

For the search test I kept ID 2,500 fixed and changed the text. The external FTS5 index stores terms against rowids. The `memory` table supplies the text. I used triggers on that table to add new terms on insert, remove old terms on delete, and do both on update.

```sql
SELECT f.rowid, m.body
FROM memory_fts AS f LEFT JOIN memory AS m ON m.id = f.rowid
WHERE memory_fts MATCH 'platform';
```

With `INSERT OR REPLACE` on `memory`, this returned `(2500, 'billing timeout policy')` in five out of five runs. Searching for `billing` found it too. A test that checks only whether the new text is searchable would pass.

[REPLACE deletes the conflicting row](https://www.sqlite.org/lang_conflict.html) before inserting its replacement. Its implicit delete fires delete triggers only with recursive triggers enabled. `PRAGMA recursive_triggers` read 0 on these fresh connections, so the insert trigger added the new terms without the delete trigger retiring the old ones.

| Write to the content table | Stale `platform` hits in five runs | Missing `billing` hits |
|---|---:|---:|
| U: REPLACE, recursion off | 5 | 0 |
| U1: REPLACE, recursion on | 0 | 0 |
| D: explicit delete and insert in one transaction | 0 | 0 |
| P: ON CONFLICT DO UPDATE | 0 | 0 |

D explicitly put the number back. It tests trigger cleanup, not safe identity allocation. For edits to the same fact I'd use [DO UPDATE](https://www.sqlite.org/lang_upsert.html) with the paired update trigger. If you need a [concurrent write guard](/posts/agent-memory-concurrent-write-loss-2026/), check the expected version too. This experiment used one writer.

### Why the counts agreed

In every U run both tables counted 5,000 rows. [Without a full-text search, FTS5 can read straight through to the content table](https://www.sqlite.org/fts5.html#external_content_table_pitfalls). The two counts were answering the same question.

On a disposable copy, compare the index with the content by supplying [rank 1 to the integrity check](https://www.sqlite.org/fts5.html#the_integrity_check_command):

```sql
INSERT INTO memory_fts(memory_fts, rank) VALUES('integrity-check', 1);
```

That returned `SQLITE_CORRUPT_VTAB` in all five U runs. After recording the error, I ran `INSERT INTO memory_fts(memory_fts) VALUES('rebuild');` and committed. The [rebuild](https://www.sqlite.org/fts5.html#the_rebuild_command) removed one false hit per U run. The check then passed and `billing` still matched. Fix the write path before rebuilding a real index, or the next replacement can undo the repair.

## Migrate without rewriting history

The [Workers memory schema](/posts/agent-memory-cloudflare-workers/) separates a text supersession pointer from the integer used for search. I'd keep that distinction. A real example of why references matter is [mem0's history lookup](https://raw.githubusercontent.com/mem0ai/mem0/753496cf1435d76c3a711f3af51303f7fdcb6420/mem0/memory/main.py): it accepts a memory ID. Its creation code generates UUIDs. I didn't test mem0 or any UUID store for this failure.

1. Back up the store and pause writes. Give each surviving fact an immutable `memory_uid TEXT UNIQUE NOT NULL` in the replacement schema. Generate a fresh UUID for each distinct fact. Keep the integer for local joins to FTS5. If you use AUTOINCREMENT instead, forbid explicit reuse and account for previously issued IDs above today's maximum. Copying only live rows can't recover that history. SQLite tracks committed allocations within the table, at some write cost.
2. Map audit and supersession links using independent history. If all you have is `2` and today's row, mark the link unresolved. A new UUID attached to the wrong row would preserve the error. Decide whether to prevent deletion of a referenced successor or keep a tombstone without the text. Check [what deletion leaves behind](/posts/agent-memory-delete-semantics-test-2026/) separately.
3. Install the triggers, rebuild, run the content check and replay known references before switching readers. Add a prune followed by an unrelated insert to your [write-path tests](/posts/agent-memory-write-path-reliability-2026/). Check for the old token as well as the new one. A [failed write under disk pressure](/posts/agent-memory-disk-full-partial-write-2026/) needs a different test: the writes here succeeded.

## Repeat the local test

I ran 45 fresh databases on Linux aarch64 with Python 3.12.3 and SQLite 3.45.1 on December 28, 2026 UTC. The probe uses the standard library, FTS5 with `unicode61`, in-memory journals and no foreign key enforcement. It checks two distinctive English tokens. Five repeats show reproducibility on this build, not how often production stores fail.

Save [probe.py](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-id-reuse-2026/run-78ce99ff/probe.py) and [schema.sql](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-id-reuse-2026/run-78ce99ff/schema.sql) together. The probe fills the schema's `{autoincrement}` slot for F and RA only. On a Unix shell with Python 3.12 and FTS5, use a new output directory and leave assertions enabled:

```sh
out=$(mktemp -d)
TMPDIR="$out" python3 probe.py "$out"
```

Compare the [per-run CSV](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-id-reuse-2026/run-78ce99ff/probe_results.csv), [lookup and search traces](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-id-reuse-2026/run-78ce99ff/traces.json) and [environment record](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-id-reuse-2026/run-78ce99ff/fixture_run.json). Blank reference fields mean the case tested an explicit edit. Start with A and U: A passes the search check while returning the wrong fact by ID. U finds the right row by ID but returns it for a word it no longer contains.
