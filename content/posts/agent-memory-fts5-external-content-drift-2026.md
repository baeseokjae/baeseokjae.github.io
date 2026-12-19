---
title: "Your Agent Memory Index Still Matches a Deleted Fact: FTS5 External-Content Drift (2026)"
date: 2026-12-19T00:30:00+00:00
lastmod: 2026-12-19T01:06:00+00:00
description: "A 300-fact SQLite FTS5 external-content fixture on SQLite 3.45.1: 40 ordinary UPDATEs left 40 stale hits, 40 missed matches and 40 snippets contradicting the query while recall@5 fell from 1.0 to 0.48 and the FTS5 integrity-check command still returned no error; 20 deletes left 20 ghost rowids and raised SQLITE_CORRUPT_VTAB (267) only when a snippet was requested."
draft: false
tags:
  - fts5 external content
  - sqlite fts5 triggers
  - agent memory keyword search
  - fts5 index drift
  - fts5 content_rowid
  - sqlite corrupt vtab 267
  - hybrid memory retrieval
  - fts5 integrity check
  - stale search index
  - agent memory sqlite schema
cover:
  image: /images/agent-memory-fts5-external-content-drift-2026-presentation.svg
  alt: "Bar chart from a 300-fact SQLite fixture with no FTS5 sync triggers: 40 stale hits, 40 missed matches and 40 snippets contradicting the query after 40 ordinary UPDATEs, 20 then 40 ghost rowids after two delete passes, and 36 stale hits after a rebuild followed by one more update pass."
  caption: "Recorded counts from the fixture: drift after ordinary content-table writes, with the index declared as content='facts'"
schema: "schema-agent-memory-fts5-external-content-drift-2026"
---

A local agent memory store is often one SQLite file with two halves: a `facts` table the agent writes, and a keyword arm declared as `CREATE VIRTUAL TABLE facts_fts USING fts5(body, content='facts', content_rowid='id')`. The declaration reads like a complete design — both halves are named, the index is told where its text lives, and no second copy of the text is stored. It is not a complete design. Nothing in that `CREATE` statement keeps the two halves in step, and the failure it produces is not a write error or a start-up error. It is a search result about a version of the store that no longer exists.

Here is the recorded sequence, from the update cell and from a smaller re-check published with this page. Forty ordinary `UPDATE` statements replaced the subject token in ids 11–50 with a rotated token. A `MATCH` for the old token still returned those rowids, and the snippet for an updated row came back as the *current* text with the highlight brackets on a token the query never asked for: the query `subj11` returned row 11 and its snippet read `gamma [rot1x11] anchor011`, with the searched term absent. That is the mechanism the two published schema pages leave out — `snippet()` and `highlight()` take their positions from the index and their text from the content table, so the text is current and the highlights are stale. Forty such hits are the 40 snippet/query mismatches in the matrix.

In the same state a deleted fact still came back from `MATCH` with its rowid. The moment the retriever asked for a column value of that row, the call raised `sqlite3.DatabaseError` with SQLite error code 267 and the message `database disk image is malformed`. A `try/except/return []` around the keyword arm — the ordinary defensive shape — converts that into "the keyword arm found nothing", which is the exact failure a hybrid retriever is supposed to cover.

Both symptoms came from ordinary `INSERT`, `UPDATE` and `DELETE` statements on the content table. Nothing edited the index directly; no trigger was installed, and the `CREATE` statement above is the whole of the declared design.

## The schema that looks finished

The two published pages on this property that print this declaration show the two shapes a reader arrives with. [vector-database-rag-alternative-2026](https://baeseokjae.github.io/posts/vector-database-rag-alternative-2026/) prints `content=docs, content_rowid=id`, then says "Insert your documents normally" and shows an `INSERT` into `docs` alone — no trigger and no rebuild step. [agent-memory-cloudflare-workers](https://baeseokjae.github.io/posts/agent-memory-cloudflare-workers/) prints `content='memory', content_rowid='rowid', tokenize='porter'` with no trigger either, but its `remember()` function follows the content insert with a hand-written `INSERT INTO memory_fts (rowid, content) SELECT rowid, content FROM memory WHERE id=?` — application-level sync on the insert path, with nothing that updates or removes an index row when a content row is later changed or deleted.

Re-checked against the working tree on 2026-12-19, counting the other 1,140 post files (this page excluded): 12 mention FTS5 in the body and exactly 2 print the `content_rowid` form — those two. Zero posts contain `CREATE TRIGGER`. Zero contain the `'rebuild'` command. Three posts discuss `PRAGMA integrity_check`, all in other contexts (a double-run migration, a VACUUM reclaim, a WAL backup copy) and none about a full-text index. So the corpus is the evidence for the gap, not for breakage: it shows that the reader's entry point is a schema with no trigger-level sync, one example of hand-written insert-only sync, and no measured case of either.

## What `content=` actually buys and what it does not

FTS5 external content tables store the index but not the text. The documentation is direct about the consequence: "It is still the responsibility of the user to ensure that the contents of an external content FTS5 table are kept up to date with the content table. One way to do this is with triggers" ([sqlite.org/fts5.html, section 4.4.3 External Content Tables](https://sqlite.org/fts5.html#external_content_tables)). Section 4.4.4 External Content Table Pitfalls adds that if the two are allowed to become inconsistent, "the results of queries against the FTS5 table may become unintuitive and appear inconsistent", and it explains the split read path: a query containing `MATCH` is answered from the index, while a query without `MATCH` is "effectively passed through to the external content table" ([same page, section 4.4.4](https://sqlite.org/fts5.html#external_content_table_pitfalls)).

That one sentence explains both symptoms and one measurement trap. `MATCH` never touches the content table, so it happily returns rowids for text that has been edited or deleted. `snippet()` and `highlight()` do need column values, so they follow the rowid into the content table, and a rowid that is gone is where the corruption-class error appears. And a diagnostic that counts rows with `SELECT count(*) FROM facts_fts` is not counting index rows at all — it is counting content rows through the pass-through path.

Section 4.4.4 closes the last gap in the mental model: creating the triggers "does not copy existing rows from the content table into the FTS index. The triggers are only able to ensure that updates made to the content table after they are created are reflected in the FTS index" ([section 4.4.4](https://sqlite.org/fts5.html#external_content_table_pitfalls)). A table built after the data arrived needs the `'rebuild'` command once, which "may be used to completely discard the contents of the FTS index and rebuild it based on the current contents of the content table" — described in that same section, and again under its own heading in [section 6.12 The 'rebuild' Command](https://sqlite.org/fts5.html#the_rebuild_command).

## The fixture

One SQLite file, standard library only, no model and no network:

```
CREATE TABLE facts(
  id INTEGER PRIMARY KEY, scope TEXT, body TEXT NOT NULL, updated_at TEXT);

CREATE VIRTUAL TABLE facts_fts USING fts5(
  body, content='facts', content_rowid='id', tokenize='unicode61');
```

300 facts from 10 templates across 4 scopes (`personal`, `project`, `org`, `session`). Ids 1–280 carry one of 20 fixed subject tokens, 14 rows each; ids 281–300 carry tokens no probe names. Every body ends with a unique anchor `anchorNNN`, so a hit can be attributed to an id without reading the text. Probe list: the 20 subject tokens, plus the rotated tokens written by each update pass — without that second half, re-divergence after a rebuild would be invisible to the probes.

Each arm is a fresh in-memory database: 300 facts inserted, index created, `rebuild` run once so the baseline is consistent, then the trigger set installed. Mutations are applied in a fixed order with metrics taken after each step: 40 updates of ids 11–50 that replace the subject token, 20 deletes of rows a probe still matches, 20 deletes of rows no probe names, 20 inserts after the index was built. Three trigger sets — none, insert-only, full — plus a rebuild cell and a rebuild-then-one-more-update cell, and a separate arm that creates the index after the data has loaded. Everything ran on SQLite 3.45.1 (CPython 3.12.3), seed 20261217, on 2026-12-19.

Recorded per cell: stale-term hits (index hits for a probe term whose current body no longer contains it), missed matches (rows that contain a probe term now and are not returned), ghost rowids (index rowids with no content row), `MATCH` hit count, snippet/query mismatches, index doc count against content row count, recall@5 over the probe list, the `integrity-check` verdict, and any exception with class, code and message.

## Updates: the arm answers from the previous wording

| Cell (no triggers) | stale | missed | snippet mismatch | matched hits | index / content | recall@5 | integrity-check |
| --- | --- | --- | --- | --- | --- | --- | --- |
| baseline, after rebuild | 0 | 0 | 0 | 280 | 300 / 300 | 1.00 | no error |
| after 40 updates | 40 | 40 | 40 | 280 | 300 / 300 | 0.48 | no error |

Forty `UPDATE` statements, forty stale hits, forty rows that should now match and do not, forty snippets that do not contain the term the query asked for. Recall@5 falls from 1.00 to 0.48. No exception was raised in this cell, and the FTS5 `integrity-check` command returned no error.

The row that matters most in this table is the index/content counts: 300 and 300, set difference zero, in a state where 40 documents are wrong. An update changes text inside an existing rowid, so a rowid-diff check is blind to it. That is why the update arm needs its own assertion.

## Deletes: the ghost nobody queries stays

| Cell (no triggers) | ghost rowids | stale | missed | index / content | recall@5 | exceptions | code |
| --- | --- | --- | --- | --- | --- | --- | --- |
| after 20 deletes a probe still matches | 20 | 36 | 36 | 300 / 280 | 0.45 | 2 | 267 |
| after 20 further deletes no probe names | 40 | 36 | 36 | 300 / 260 | 0.45 | 2 | 267 |

Ghost counts here are the set difference between content ids and the rowids returned by a `MATCH` over all anchor tokens — a read that goes through the index. They are not counted with `SELECT rowid FROM facts_fts`, which is passed through to the content table and would report the surviving rows.

The second row is the uncomfortable one. Twenty rows were deleted that no probe names, and the ghost count doubled while the exception count stayed at 2 and recall@5 stayed at 0.45. From the retriever's side, nothing changed: the deleted rows were not being searched for, so their absence from the content table and their presence in the index were both invisible. The ghost became visible only when a later query happened to touch those terms — at which point the failure mode is not "stale result" but "corrupt index" on the snippet path.

## Inserts and the ordering trap

| Cell | index / content | missed | matched hits | recall@5 |
| --- | --- | --- | --- | --- |
| no triggers, after 20 inserts | 300 / 280 | 46 | 280 | 0.45 |
| insert-only triggers, after 20 inserts | 320 / 280 | 36 | 290 | 0.45 |
| index created after the data loaded, no rebuild | 0 / 300 | 280 | 0 | 0.00 |

Without triggers, the 20 new facts are simply not in the index: 300 docs against 280 content rows, and 46 missed matches once the new rows are counted as current text. The insert-only arm shows the partial-sync trap more sharply — an insert trigger does its job, so the index grows to 320 docs against 280 rows, while its stale, missed and ghost counts are identical to the no-trigger arm in every other cell, because an insert trigger says nothing about updates and deletes.

The last row is the worst variant and the quietest. If the external-content table is created after the store has data, the index is empty: 0 docs against 300 rows, recall@5 0.00, 280 missed matches, no error at creation and no error at query time. A keyword arm in this state looks like a tokenizer problem or a bad query list. It is neither.

## The exception path, precisely

The isolated probe uses a 50-fact store, deletes one row (id 7) with no trigger, and runs three statements against `subj07`:

| Statement | Result |
| --- | --- |
| `SELECT rowid FROM f WHERE f MATCH ?` | `[7, 27, 47]` — returns the deleted rowid, no error |
| `SELECT rowid, snippet(f,0,'[',']','...',8) FROM f WHERE f MATCH ?` | `DatabaseError`, code 267, `SQLITE_CORRUPT_VTAB`, "database disk image is malformed" |
| `SELECT highlight(f,0,'[',']') FROM f WHERE f MATCH ?` | same exception, same code |

Code 267 is `SQLITE_CORRUPT_VTAB` in the extended result code list ([sqlite.org/rescode.html](https://sqlite.org/rescode.html)). CPython renders the generic corruption message for it, so the message string alone is not a reliable signature across bindings — the code is what to match on.

In that same state, `PRAGMA integrity_check` printed `ok`, the FTS5 `integrity-check` command returned no error, and `SELECT count(*) FROM f` returned 49 (the pass-through path, which is correct and unhelpful). After a `rebuild`, `snippet()` worked again and returned the two surviving rows.

So the failure signature is: `MATCH` succeeds, the column fetch fails, both integrity checks agree the database is fine, and a defensive retriever reports zero results. The check that would have caught it is not a database-level check. It is an assertion about whether the hits are about the current text.

## Repair is one-directional

| Cell (no triggers) | stale | missed | ghost | snippet mismatch | matched hits | index / content | recall@5 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| after `rebuild` | 0 | 0 | 0 | 0 | 270 | 280 / 280 | 1.00 |
| `rebuild`, then one more update pass | 36 | 36 | 0 | 25 | 270 | 280 / 280 | 0.79 |

The rebuild does exactly what the documentation says: it discards the index contents and rebuilds from the content table. Stale, missed and ghost counts go to zero and recall@5 returns to 1.00. Then one more ordinary 40-row update pass brings back 36 stale hits and recall@5 0.79 — 36 rather than 40 because the earlier delete pass had removed some of those rows. Nothing was done wrong between the two cells. The rebuild repaired the past and had no effect on the future, because the trigger still was not there.

## The trigger set that holds

Three triggers, created in the same migration as the table:

```sql
CREATE TRIGGER facts_ai AFTER INSERT ON facts BEGIN
  INSERT INTO facts_fts(rowid, body) VALUES (new.id, new.body);
END;

CREATE TRIGGER facts_ad AFTER DELETE ON facts BEGIN
  INSERT INTO facts_fts(facts_fts, rowid, body) VALUES('delete', old.id, old.body);
END;

CREATE TRIGGER facts_au AFTER UPDATE ON facts BEGIN
  INSERT INTO facts_fts(facts_fts, rowid, body) VALUES('delete', old.id, old.body);
  INSERT INTO facts_fts(rowid, body) VALUES (new.id, new.body);
END;
```

With these installed, every cell in the fixture reads zero: stale 0, missed 0, ghost 0, snippet mismatch 0, recall@5 1.00, and index doc count equal to content row count at each step (300/300, 280/280, 260/260, 280/280). The rebuild-then-update cell also stays at zero — the drift has nowhere to come from.

Two conditions are attached to that result, both from the same run. The triggers do not index rows that existed before they were created, so a store with data needs `INSERT INTO facts_fts(facts_fts) VALUES('rebuild');` once, in the same migration, after the triggers exist. And the coverage is exactly the three `AFTER` events above. Next to it the documentation states a separate restriction, in section 4.4.3: external content tables "do not support REPLACE conflict handling. Any operations that specify REPLACE conflict handling are handled using ABORT" ([fts5.html, section 4.4.3](https://sqlite.org/fts5.html#external_content_tables)). That sentence is about statements aimed at the FTS5 table itself. What happens to the index when a write path replaces *content-table* rows with `INSERT OR REPLACE` is not something this fixture ran, so it stays an open question here rather than a measured result — the same status as multiple concurrent writers.

## Two checks for CI

The first check is a rowid-set equality, and it needs a token that every indexed row carries. The fixture's anchor pattern is that token; a real store can keep an equivalent invariant field, or probe with a term the schema guarantees.

```sql
-- ghosts: index rowids with no content row
SELECT count(*) FROM (
  SELECT rowid AS id FROM facts_fts WHERE facts_fts MATCH 'anchor*'
  EXCEPT SELECT id FROM facts) AS ghost;

-- misses: content rows the index does not return
SELECT count(*) FROM (
  SELECT id FROM facts
  EXCEPT SELECT rowid FROM facts_fts WHERE facts_fts MATCH 'anchor*') AS missing;
```

Both must be zero after a scripted update/delete pass. The prefix matters: `unicode61` indexes `anchor001` as one token, so `MATCH 'anchor'` matches nothing and the check reports every row as missing. The published verification script records that failure directly — on its drifted store `MATCH 'anchor*'` returned 60 rowids and `MATCH 'anchor'` returned 0.

What this check cannot do is see an update: the fixture reported a zero rowid difference while 40 documents were stale, because the rowid still exists and only its text is wrong.

The second check is the one that covers updates, and it takes the probe list the retriever already uses:

```sql
-- hits whose current text no longer contains the searched term
SELECT count(*)
FROM facts_fts JOIN facts ON facts.id = facts_fts.rowid
WHERE facts_fts MATCH 'staging'
  AND instr(lower(facts.body), 'staging') = 0;
```

Run it over the store's real probe list; any non-zero result is drift, and the fixture says it will be the whole update batch rather than a stray row. Neither `PRAGMA integrity_check` nor the FTS5 `integrity-check` command substitutes for these on the build tested — both were silent in states where the counts above were 40 and 20.

## Decision rule

External content is a reasonable default for a memory store, on one condition: the three triggers and the one-time rebuild land in the same migration as the `CREATE VIRTUAL TABLE`, so no code path can write the content table while the index is unsynced. A schema that declares `content=` and stops there is not a partial implementation of that design; it is a second, silent copy of the corpus that ages at every write.

If the triggers cannot be guaranteed — an ORM that replaces rows with `INSERT OR REPLACE`, a migration path that adds the index to an existing store, a codebase where writers touch the facts table directly — then a standalone FTS5 table that stores its own text is the cheaper option, with a rebuild that is affordable at the store's real size. That costs disk and buys the property that the index and its content cannot disagree, because they are the same rows.

## What this measurement does not tell you

One build (SQLite 3.45.1) and one tokenizer (`unicode61`): no cross-version and no cross-tokenizer claim, and the `integrity-check` verdict is a single-build observation rather than a version-independent property. The 300-fact store and the 40/20/20/20 mutation set are chosen, not sampled from a real workload, so recall@5 is a property of this fixture, not a number to expect from an agent memory store. No ranking-quality, latency or index-size measurement was taken — nothing here says external content is faster or slower than a standalone table, only that it needs the triggers to be correct. `REPLACE` conflict handling, `WITHOUT ROWID` content tables and concurrent writers were not exercised. And the demand side of the corpus claim is a coverage count, not a count of broken deployments: 1,140 posts, 12 mentioning FTS5, 2 printing the external-content form, 0 with a trigger.

The run's records are published so the numbers above can be re-read rather than trusted: [matrix.csv](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-fts5-external-content-drift-2026/matrix.csv) (one row per cell), [raw-records.json](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-fts5-external-content-drift-2026/raw-records.json) (per-query detail and exception records), [exception-probe.json](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-fts5-external-content-drift-2026/exception-probe.json) (the three-statement diagnosis) and [method.md](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-fts5-external-content-drift-2026/method.md) (cell list, token set, and the measurement notes). The 300-fact fixture was run as a private local author verification and its harness was not retained outside the run's scratch directory, so those files are the run's output rather than a download-and-run bundle. The mechanism claims above are separately reproducible: [verify_mechanisms.py](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-fts5-external-content-drift-2026/verify_mechanisms.py) is a 60-fact, standard-library-only script that runs in under a second and re-records the updated-row snippet, the 267 raised by the column fetch, the ghost derivation and the token prefix, and its output on this build is [corrections-check.json](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-fts5-external-content-drift-2026/corrections-check.json).

## Closing checklist

1. Declare the triggers in the same migration as the external-content table, and run the one-time rebuild after them — the ordering is the difference between an empty index and a working one.
2. Add both checks to CI: rowid-set equality for ghosts and misses, stale-term hits for updates. A zero on the first does not imply a zero on the second.
3. Never count index rows with `SELECT count(*) FROM facts_fts`; on an external-content table that reads the content table.
4. Match on error code 267 rather than the message, and stop converting it into an empty result set — a corrupt index is not an empty one.

The query side of the same arm is measured in [agent-memory-keyword-search-query-crash-2026](https://baeseokjae.github.io/posts/agent-memory-keyword-search-query-crash-2026/): `MATCH` is an expression language, and of its 60 queries the 14 that raised on raw interpolation stopped raising once the string was quoted as one phrase. That page builds standalone FTS5 tables, which is why it cannot hit this failure; the identity and folding half of the arm is in [agent-memory-unicode-normalization-entity-split-2026](https://baeseokjae.github.io/posts/agent-memory-unicode-normalization-entity-split-2026/), and erasure in vendor stores is traced in [agent-memory-delete-semantics-test-2026](https://baeseokjae.github.io/posts/agent-memory-delete-semantics-test-2026/). For the write side that produces these rows, see [agent-memory-write-path-reliability-2026](https://baeseokjae.github.io/posts/agent-memory-write-path-reliability-2026/), and for the restore path that has to survive the same store, [agent-memory-restore-drill-2026](https://baeseokjae.github.io/posts/agent-memory-restore-drill-2026/).
