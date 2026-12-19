---
title: "Agent Memory After a Delete: Orphaned Edges and the Foreign Key That Was Never Enforced (2026)"
date: 2026-12-18T07:48:00+00:00
description: "A 24-cell delete-path matrix on one SQLite 3.53.1 fixture: with the pragma off an ordinary DELETE left 2, 20, 2 and 3 orphaned edge rows and raised nothing, the same pragma at the top of the schema script read 1 there and 0 on the next connection, enabling it later removed 0 of 22 existing orphans, and a facts-JOIN-edges probe returned identical 56-row totals on clean and orphaned stores while an edges-only probe differed 37 vs 35."
draft: false
tags:
  - sqlite foreign key
  - PRAGMA foreign_keys
  - orphaned rows
  - agent memory
  - data deletion
  - sqlite schema
schema: schema-agent-memory-foreign-key-orphans-2026
cover:
  image: /images/agent-memory-foreign-key-orphans-2026.png
  alt: "Chart titled 'Orphaned edges left by one ordinary DELETE'. Four delete paths are grouped in pairs: an amber bar for a connection that never set the pragma and a teal bar for a connection with PRAGMA foreign_keys=ON and ON DELETE CASCADE. Delete one fact shows 2 amber and 0 teal; delete one scope of 13 facts shows 20 amber and 0 teal; rewrite an entity then delete one fact shows 2 amber and 0 teal; delete a fact and re-point an edge shows 3 amber and 0 teal. A strip below compares two retrieval shapes on the same store: facts JOIN edges returns 56 rows on both clean and orphaned stores, while edges WHERE entity LIKE returns 35 clean against 37 orphaned, the difference carried by 'Hiring Freeze' at 5 versus 7. The strip ends with the note that enabling the pragma later removed 0 of 22 existing orphans."
  caption: "Per-path orphaned edge rows with the pragma never set and with enforcement plus ON DELETE CASCADE, and the two retrieval probe shapes on the same fixture. Derived from measurement.json and measurement2.json in this article's evidence directory."
  relative: false
  hidden: false
images:
  - /images/agent-memory-foreign-key-orphans-2026.png
lastmod: 2026-12-18T07:55:00+00:00
---

A support request arrives: a user wants everything the assistant knows about them deleted. The worker runs `DELETE FROM facts WHERE scope = 'user:bob'`, prints `rowcount 13`, and reports success. Nobody reads the `edges` table. Two weeks later a retrieval call still returns projects and people that belong to that user, because the rows carrying those names were never facts — they were edges pointing at facts that no longer exist.

That is not a bug in the delete statement. It is the shape of SQLite foreign key enforcement: the constraint declared in the schema is inert on any connection that has not turned it on, and turning it on later does not clean up what the inert period produced. This article measures both halves on one fixed fixture — a 24-cell delete-path matrix, a five-step pragma-placement ladder, a repair pass and two retrieval probes — on SQLite 3.53.1 as bundled with CPython 3.12.13. The fixture, both measurement files and the method are linked at the end, so every number below can be re-derived rather than trusted.

## The schema the reader actually has

A two-table memory store is the common shape: immutable facts, and edges that attach an entity or a relation to a fact. The fixture uses exactly this, with the cascade a careful author would write:

```sql
CREATE TABLE facts(id INTEGER PRIMARY KEY, scope TEXT NOT NULL, body TEXT NOT NULL);
CREATE TABLE edges(id INTEGER PRIMARY KEY,
                   fact_id INTEGER REFERENCES facts(id) ON DELETE CASCADE,
                   entity TEXT NOT NULL);
```

Two variants matter for the matrix: the same `REFERENCES` without `ON DELETE CASCADE`, and an `edges` table where `fact_id` is a plain integer with no `REFERENCES` at all. The data is 40 facts across three scopes (`user:alice`, `user:bob`, `workspace:acme`) and 60 edges over eight entity names, written by explicit inserts, with `edges.fact_id = (edge_id - 1) % 40 + 1`. That formula is why "two orphans" can be read back as "edges 7 and 47", both children of fact 7 — the snapshots publish ids, not totals.

## The pragma is a connection setting, not a schema property

The SQLite documentation is direct about all three properties that matter. On the default: "Foreign key constraints are disabled by default (for backwards compatibility), so must be enabled separately for each database connection" ([Foreign Key Support](https://www.sqlite.org/foreignkeys.html)). On the transaction rule: `PRAGMA foreign_keys` "is a no-op within a transaction; foreign key constraint enforcement may only be enabled or disabled when there is no pending BEGIN or SAVEPOINT", and the same page notes that as of version 3.6.19 the default is OFF but "that might change in a future release" ([PRAGMA](https://www.sqlite.org/pragma.html#pragma_foreign_key_check)). On the failure mode, the foreign key page's own motivation section describes the consequence of an unenforced schema: rows "might be deleted from the artist table, leaving orphaned rows in the track table that do not correspond to any of the remaining rows in artist" ([Foreign Key Support](https://www.sqlite.org/foreignkeys.html)).

None of that lives in the `.db` file. `REFERENCES` is stored in the schema; the enforcement switch is stored per connection, defaults to off, and is set at connect time. There is also a compile-time escape hatch, `SQLITE_DEFAULT_FOREIGN_KEYS`, documented as determining "whether enforcement of foreign key constraints is enabled or disabled by default for new database connections ... Enforcement of foreign key constraints is normally off by default, but if this compile-time parameter is set to 1, enforcement of foreign key constraints will be on by default" ([Compile-time Options](https://www.sqlite.org/compile.html)). That macro changes the default; it does not make the setting part of the database.

The build used here was checked rather than assumed. On SQLite 3.53.1 under CPython 3.12.13, a freshly opened connection reports `PRAGMA foreign_keys` = 0, and `PRAGMA compile_options` returns 46 entries none of which is `SQLITE_DEFAULT_FOREIGN_KEYS`. The same host's `/usr/bin/python3` bundles SQLite 3.45.1, so the version is a property of the interpreter that opened the file, not of the machine — the fixture therefore prints `sqlite3.sqlite_version` before any measurement, and so should any reproduction of it.

## The delete-path matrix: 24 cells, four paths

Each cell is a fresh database file, the same 40-fact store, one schema variant, one delete path, and one connection whose pragma state is explicit. Four paths were chosen because they are the shapes real code takes: delete one fact by id; delete a whole scope; rewrite an entity's edges and then delete the fact; and delete a fact and then re-point an existing edge at the id that was just removed.

With the pragma never set, an ordinary `DELETE` is enough to break the store, and nothing complains:

| Schema declares | Delete path | Facts after | Edges after | Orphaned edges after | `foreign_key_check` rows | Raised |
|---|---|---|---|---|---|---|
| `REFERENCES ... ON DELETE CASCADE` | delete fact 7 | 39 | 60 | 2 (edges 7, 47) | 2 | none |
| `REFERENCES ... ON DELETE CASCADE` | delete scope `user:bob` | 27 | 60 | 20 | 20 | none |
| `REFERENCES ... ON DELETE CASCADE` | rewrite an entity, delete fact 5 | 39 | 60 | 2 (edges 5, 45) | 2 | none |
| `REFERENCES ... ON DELETE CASCADE` | delete fact 12, re-point edge 3 at id 12 | 39 | 60 | 3 (edges 3, 12, 52) | 3 | none |

The `REFERENCES` without a cascade variant produces the identical four rows at the same counts, because with enforcement off the clause is never consulted: 2, 20, 2 and 3 orphans, no exception on any path. That is the first thing to internalise — the constraint you wrote and the constraint SQLite applies are two different objects, and the one in the file only becomes real when the connection asks for it.

Turning the pragma on changes what happens to the edges, and where no `ON DELETE CASCADE` is declared it refuses the parent delete outright:

| Schema declares | Pragma on connection | Orphans after (4 paths) | Raised |
|---|---|---|---|
| `ON DELETE CASCADE` | 1 | 0, 0, 0, 0 | none on the first three paths; `IntegrityError: FOREIGN KEY constraint failed` on the re-point path |
| `REFERENCES`, no cascade | 1 | 0, 0, 0, 0 | `IntegrityError: FOREIGN KEY constraint failed` on all four paths |
| no `REFERENCES` at all | 1 | 2, 20, 2, 3 | none |

On the four no-cascade paths the exception rolled the delete back, so `facts` stayed at 40 and the count of facts deleted there is zero, not one. The third row is the negative control and the reason the first two rows are attributable to enforcement rather than to the fixture. With no constraint declared, the pragma has nothing to enforce: the same four orphans appear whether it reads 1 or 0, and `PRAGMA foreign_key_check` returns 0 rows — which means "nothing declared", not "nothing wrong". A monitoring check that treats an empty `foreign_key_check` as a clean store will happily bless a schema that never had a foreign key in it.

The exception class is quoted from CPython's `sqlite3` module, which surfaces SQLite's error as `sqlite3.IntegrityError` with the message `FOREIGN KEY constraint failed`. A Rust, Go or Node binding will raise its own type; the class name is not portable, the constraint failure is.

## Three ways a connection loses the pragma

The most common placement is also the one that looks most correct: the pragma goes at the top of the migration or schema script. It does work there — for that connection. It does not survive the next `sqlite3.connect()`.

| Placement | Pragma read back | Delete refused | Orphans after |
|---|---|---|---|
| top of the schema script, then a new connection deletes | 1 in the writing script, 0 on the new connection | no | 2 (edges 7, 47) |
| before any transaction on the deleting connection | 1 | no | 0 |
| inside `BEGIN` | 0 | no | 2 |
| after `BEGIN`, before the `DELETE` | 0 | no | 2 |
| on 1 of 3 pooled connections | 1, 0, 0 | no | 2 from the unenforced writer; 0 from the enforced one |

The two transaction rows are the ones that cost the most debugging time, because the pragma statement itself returns no error. It is accepted, ignored, and the read-back silently shows 0. A developer who puts `PRAGMA foreign_keys=ON` immediately above the `DELETE` inside an existing transaction has written a comment with extra steps. The schema-script and pooled rows come from `measurement2.json`: the first run's versions of those two cells were fixture mistakes, and `method.md` records them as superseded.

The pooled case is the one that produces a store nobody can reason about. Three connections, pragma on the first only. The enforced connection deletes fact 7 and the cascade runs correctly: 0 orphans. A second connection, which never set the pragma, deletes fact 9 and leaves edges 9 and 49 behind with no error. A third connection then counts the edges of the entity `Hiring Freeze` and sees 5 — the correct post-cascade number for that entity, and entirely uninformative about the two orphaned rows sitting in the same file. Partial enforcement does not produce a partially-consistent store that degrades gracefully; it produces a store where the same query answers differently depending on which connection ran it, and nothing in the response says which.

## Repairing a store that already has orphans

Enforcement is not retroactive. Two unenforced deletes on the fixture — one fact, one scope — left 22 orphaned edges, and the repair ladder starts there:

| Step | Orphans | `foreign_key_check` rows |
|---|---|---|
| after two unenforced deletes | 22 | 22 |
| `PRAGMA foreign_keys=ON` and nothing else | 22 | 22 |
| `DELETE` driven by the check result | 0 | 0 |
| `VACUUM` | 0 | 0 |
| next enforced delete, after repair | 0 | 0 |

Enabling the pragma removed exactly nothing, which is what the documentation implies and what the measurement shows: `foreign_key_check` "checks the database, or the table called table-name, for foreign key constraints that are violated" and "returns one row output for each foreign key violation" ([PRAGMA](https://www.sqlite.org/pragma.html#pragma_foreign_key_check)). It reports; it does not repair, and the pragma it is often confused with does not either. The 22 rows the check returned are the 22 rows that had to be deleted explicitly — 2 from the single-fact path plus 20 from the scope path, so the number is a sum of chosen deletes, not a sample.

`VACUUM` is in the ladder because it is the step people reach for when a store "looks wrong"; it removed nothing, which is expected since it rewrites the file and does not evaluate constraints.

The order matters, and getting it backwards is the common mistake. Repair first, then enforce: run `foreign_key_check`, delete the rows it names, re-run it until it returns nothing, and only then switch enforcement on for every connection. If you enforce first, every subsequent write on a connection that does enforce will start failing — and it will fail on operations that have nothing to do with the orphans, because a parent delete will now be refused by children that were supposed to be gone months ago.

## The retrieval consequence: the joined query cannot see it

The intuitive test — does a retrieval still return the deleted entity? — is answered wrong by the obvious query. After an unenforced delete of fact 7, two probe shapes were run over eight fixed terms, on a clean store and on the orphaned one:

| Probe shape | Clean store | Orphaned store |
|---|---|---|
| `facts JOIN edges` on `e.fact_id = f.id` | 56 rows | 56 rows |
| `facts LEFT JOIN edges` on the same predicate | 56 rows | 56 rows |
| `SELECT ... FROM edges WHERE entity LIKE ?` | 35 rows | 37 rows |

The joined forms are identical because a join is driven from the parent: an edge whose `fact_id` matches no row in `facts` has no parent to be joined to, so it cannot appear in the result at all. The `LEFT JOIN` does not rescue it either: `facts` is the left, preserved side of that query, and an orphan edge has no parent row on that side to be emitted with. A test that counts joined rows therefore reports a clean store while the store holds two orphaned edges, and the same test would keep reporting clean after a hundred more.

The edges-first probe does distinguish them: 37 against 35, with the whole delta carried by one term, `Hiring Freeze`, at 7 rows on the orphaned store against 5 on the enforced one. Those two extra rows are edges 7 and 47 — the children of the deleted fact — which a reader that queries edges directly still returns, complete with the entity name the user asked to forget. A second check confirms the split between what is deleted and what survives: after the unenforced delete, 0 rows in `facts` still match the deleted fact's body text, while 7 `edges` rows match `Hiring Freeze` and the file holds 60 edges against 39 facts. The text is gone; the relationship is not.

That is the concrete form of the erasure problem. It is not that the deleted sentence stays in the database — it does not. It is that the join that reconstructs context runs from the wrong side, so a store full of dangling relationships looks coherent from the query the application happens to use.

## What to ship

- Set the pragma in the connection factory, before any transaction, on every connection — pool, worker, CLI and test harness alike. If the codebase has more than one place that calls `sqlite3.connect()`, it has more than one place that can open an unenforced connection.

```python
def connect(path):
    conn = sqlite3.connect(path, isolation_level=None)
    conn.execute("PRAGMA foreign_keys = ON")   # before BEGIN, per connection
    if conn.execute("PRAGMA foreign_keys").fetchone()[0] != 1:
        raise RuntimeError("foreign keys not enforced on this connection")
    return conn
```

- Assert it rather than assume it. The read-back is one statement, and it is the only evidence that the pragma landed. A test that opens a connection the way production does and asserts the value catches the transaction-placement mistake at build time instead of at erasure time.
- Repair before you enforce. One migration that runs `foreign_key_check`, deletes what it reports, repeats until it reports nothing, and then turns enforcement on for the application.
- Assert on the child table after a delete, not the parent. `DELETE FROM facts` returning 1 tells you nothing about `edges`; the post-delete check that matters is the count of children of the deleted id, and it should be zero.
- Declare the cascade deliberately. The same enforced delete that raises `IntegrityError` without `ON DELETE CASCADE` removes the children cleanly with it; the exception is the safety net, and it is only there when enforcement is on.

## What SQLite promises, and what it does not

It promises enforcement of declared constraints on statements executed by a connection that has enabled it. It does not promise that a new connection inherits the setting, that a pragma inside a transaction takes effect, that a misplaced or misspelled pragma produces an error, or that enabling enforcement repairs existing rows. The default has been OFF since 3.6.19 and the documentation explicitly reserves the right to change it, which is the reason to set the pragma explicitly instead of relying on the build.

There is also no partial-credit mode. A pool that sets the pragma on some connections and not others does not average out; it produces the pooled row in the placement table, where one writer cascades and the next leaves orphans and neither reports anything unusual.

## Limits of this measurement

Single build: every number is from SQLite 3.53.1 under CPython 3.12.13 on Linux, and a build with `SQLITE_DEFAULT_FOREIGN_KEYS=1` would start with the pragma reading 1. Fixed fixture, chosen paths: 40 facts, 60 edges, four delete paths — the counts are per-path on this fixture and no orphan rate, percentage or claim about real stores may be drawn from them. No framework was tested; whether any particular agent-memory product's migrations declare `REFERENCES` without setting the pragma is unverified here and is not implied. The first retrieval probe, twelve joined queries, went from 86 to 82 rows on the orphaned store — a drop, not a leak — which is why the published probe is the edge-first form; the joined-form blindness is recorded as a result, not hidden as an inconvenience. Timing, concurrency, rowid reuse and page reclamation are out of scope.

## Evidence

The fixture, both measurement files and the method are first-party outputs of this run and are published with it:

- [fkfix.py](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-foreign-key-orphans-2026/fkfix.py) — arms A, B2-B4, C and the first retrieval probe.
- [fix2.py](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-foreign-key-orphans-2026/fix2.py) — corrected B1 and B5, the second retrieval probe and the residual-text check.
- [measurement.json](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-foreign-key-orphans-2026/measurement.json) — all 24 matrix cells with fact and edge ids, exceptions, `foreign_key_check` rows and retrieval totals.
- [measurement2.json](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-foreign-key-orphans-2026/measurement2.json) — corrected placement cells, the three probe shapes and the residual-text counts.
- [method.md](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-foreign-key-orphans-2026/method.md) — build, fixture, arms, invalidation checks and known gaps, including which cells of the first run are superseded.

Both scripts create their own stores under `$TMPDIR` and need no network, no packages and no model. Run them with a CPython 3.12 and read the printed `sqlite3.sqlite_version` before comparing anything to the tables above.

Related measurements on the same store and the surrounding problem: [what a framework's `delete()` actually covers](https://baeseokjae.github.io/posts/agent-memory-delete-semantics-test-2026/), [the contention half of the same database](https://baeseokjae.github.io/posts/agent-memory-concurrent-write-loss-2026/), [what a dump restores, orphans included](https://baeseokjae.github.io/posts/agent-memory-restore-drill-2026/), [the protocol that asks for post-delete assertions](https://baeseokjae.github.io/posts/agent-memory-write-path-reliability-2026/), [the schema this store was modelled on](https://baeseokjae.github.io/posts/agent-memory-architecture-guide-2026/), and [a manual orphan repair in a vendor dataset](https://baeseokjae.github.io/posts/cognee-empty-memory-recall-2026/).
