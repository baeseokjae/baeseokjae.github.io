# Method — agent-memory-foreign-key-orphans-2026

Deterministic local fixture. Standard library only. No model, no network, no GPU.
Scratch total: 405,504 bytes of `.db` files (bound: 64 MiB).

## Environment (must be re-read by the writer before quoting numbers)

    python  : /home/ubuntu/blog-automation/.venv/bin/python  (CPython 3.12.13)
    sqlite3 : 3.53.1   (sqlite3.sqlite_version)
    host    : Linux, system UTC clock
    run 1   : 2026-12-18T07:24:35Z
    run 2   : 2026-12-18T07:25:03Z

The system `python3` on the same host bundles SQLite **3.45.1**, so the version is
not a property of the machine — it is a property of the interpreter. Any published
number must name 3.53.1.

## Fixture

One file per cell under `$TMPDIR/out`. Three schema variants:

    -- S_fk_cascade
    CREATE TABLE facts(id INTEGER PRIMARY KEY, scope TEXT NOT NULL, body TEXT NOT NULL);
    CREATE TABLE edges(id INTEGER PRIMARY KEY,
                       fact_id INTEGER REFERENCES facts(id) ON DELETE CASCADE,
                       entity TEXT NOT NULL);

    -- S_fk_nocascade : same, REFERENCES facts(id) with no ON DELETE clause
    -- S_nofk        : edges.fact_id INTEGER, no REFERENCES at all

Fixed store, written by explicit inserts (not random, not generated): 40 facts over
3 scopes (`user:alice`, `user:bob`, `workspace:acme`) and 60 edges over 8 entity
names. `edges.fact_id = (edge_id - 1) % 40 + 1`, so fact 7 owns edges 7 and 47.
Every snapshot records fact ids, edge ids and the orphan edge ids, so "2 orphans"
can be read back as "edges 7 and 47".

Baseline: 40 facts, 60 edges, 0 orphans, `PRAGMA foreign_key_check` 0 rows.

## Arms

**A — delete-path matrix, 24 cells** = 3 schemas x 4 paths x enforcement off/on.
Paths: delete one fact by id; delete a whole scope; rewrite an entity then delete
the fact; delete a fact then re-point an existing edge at the deleted id. Each cell
records orphans before/after, exception class and message, `total_changes`,
`PRAGMA foreign_key_check` row count and a 12-query joined retrieval total.

**B — pragma placement, 5 cells.** At the top of the schema script (then a *new*
connection performs the delete); before any transaction; inside `BEGIN`; after
`BEGIN` but before the DELETE; on 1 of 3 connections from a pool factory. Each
records the pragma read back per connection plus the post-delete outcome.

**C — repair.** Two unenforced deletes, then: `foreign_key_check`; enable the
pragma only; DELETE driven by the check result; `VACUUM`; then an enforced delete
to confirm the store behaves afterwards.

**D — retrieval consequence.** Run 1 used a 12-query `facts JOIN edges` probe and
found clean 86 rows vs orphaned 82 — a *drop*, because the join discards orphans.
That made the planned claim untestable, so run 2 added 8 fixed terms x 3 probe
shapes: inner join, left join, and edges-only. Joined totals are identical
(56 vs 56) on both stores; edges-only differs (35 clean vs 37 orphaned), with
'Hiring Freeze' carrying the whole delta (5 vs 7). Residual-text check: 0 facts
rows still match the deleted fact's body, 7 edges rows still match its entity.

## Invalidation checks (from the selection)

- Ordinary DELETE on a connection that never set the pragma does leave children:
  A1 2, A2 20, A3 2, A4 3, no exception. **Passes** — no hand-edited row and no
  bypass of SQLite's statement path is needed.
- A single PRAGMA at the top of the schema script does not fix the store: it reads
  1 in that script and 0 on the next connection, which then leaves 2 orphans.
  **Passes** — the reader's problem is an execution model, not a one-line typo.
- The joined retrieval probe cannot distinguish the stores (56 vs 56). This is a
  **plan miss, recorded not hidden**; the page publishes both probe shapes and the
  distinguishing edge-first count (37 vs 35).
- No orphan percentage is published, from a 40-fact fixed store or otherwise.
- The compile-time default was checked on this build, not assumed:
  `PRAGMA compile_options` lists no `SQLITE_DEFAULT_FOREIGN_KEYS`, and a fresh
  connection reads 0.

## Reproduce

    cd <scratchdir>
    /path/to/python3.12 fkfix.py     # arms A, B (B1/B5 superseded), C, D-run-1
    /path/to/python3.12 fix2.py      # corrected B1, corrected B5, D-run-2

Both scripts create their own stores and overwrite `out/`. No network access, no
package installs. `fkfix.py` cells for **B1** and **B5** in `measurement.json` are
superseded by `measurement2.json`: B1 originally created the schema without the
fixture rows, and B5 let the enforced writer and the unenforced writer delete the
same fact. The corrected versions give B1 = 2 orphans and B5 = [1,0,0] with 2
orphans plus a clean cascade. Do not quote the run-1 B1/B5 cells.

## Known gaps

- The `PRAGMA foreign_key_check` documentation entry body was not captured; the
  extraction returned the pragma index and general PRAGMA semantics. The repair
  behaviour is therefore asserted from arm C's own output.
- No framework was tested. Whether mem0, Zep, Graphiti or any other product ships a
  migration that declares `REFERENCES` without setting the pragma is **unverified**
  and must not be implied.
- Single build, fixed store, chosen paths. Counts are per-path on this fixture.
