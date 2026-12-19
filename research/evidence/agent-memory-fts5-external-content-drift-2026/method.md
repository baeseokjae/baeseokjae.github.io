# Method — FTS5 external-content drift fixture

Slug: agent-memory-fts5-external-content-drift-2026
Job: eb06c302-a403-42ad-98d6-2a457d57c786 (research, round 0)
Run: c93947a8-83a9-43dc-adb0-0b03d6adb147

## What this measures

Whether an FTS5 table declared with `content='facts'` and `content_rowid='id'`
stays consistent with its content table under **ordinary** `INSERT`, `UPDATE`
and `DELETE` statements, and what the reader sees when it does not: stale
hits, missing hits, ghost rowids, snippet failures, and the verdict of the two
checks a reader is likely to run (`PRAGMA integrity_check` and the FTS5
`integrity-check` command).

## Environment

- SQLite 3.45.1 (the `sqlite3` module of CPython 3.12.3), single version only.
- In-memory databases; no file, no network, no model, no GPU.
- Deterministic: seed 20261217, fixed templates, explicit cell list. No timing
  is measured or claimed.
- Fixture footprint: `raw-records.json` 93,976 bytes + `matrix.csv` 2,696 bytes
  + `exception-probe.json` 1,793 bytes. Total evidence directory 104,039 bytes,
  far below the 64 MiB research limit.

## Store

```
CREATE TABLE facts(
  id INTEGER PRIMARY KEY, scope TEXT, body TEXT NOT NULL, updated_at TEXT);

CREATE VIRTUAL TABLE facts_fts USING fts5(
  body, content='facts', content_rowid='id', tokenize='unicode61');
```

300 facts, ids 1..300, from 10 templates across 4 scopes (`personal`,
`project`, `org`, `session`). Ids 1..280 carry one of 20 fixed subject tokens
(`subj00`..`subj19`, 14 rows each); ids 281..300 carry `offtopic-a`..`offtopic-t`,
which no query names. Every body ends with a unique anchor `anchorNNN`, so a
hit can be attributed to a row id without reading the text.

Probe queries: the 20 subject tokens, plus (once a rotation pass has run) the
rotated tokens `rot{g}x{i}` written by that pass. `recall@5` is
`|top5 ∩ rows containing the term now| / min(5, |rows containing the term now|)`,
averaged over the probe list.

## Cells

Each arm is a fresh in-memory database: 300 facts inserted, FTS table created,
`rebuild` run once (so the baseline index is consistent), then the trigger set
is installed. Mutations are applied in this fixed order, and metrics are taken
after each step:

1. `update` — 40 rows (ids 11..50) get their subject token replaced, the
   ordinary "the fact changed" write.
2. `delete_matched` — 20 rows deleted that a probe query still matches.
3. `delete_unmatched` — 20 rows deleted (the offtopic facts) that no probe
   query names.
4. `insert_after` — 20 new facts inserted after the index was built.

Trigger sets: `no_triggers`, `insert_only` (AFTER INSERT only), `full_triggers`
(AFTER INSERT / DELETE / UPDATE, with the `'delete'` command in the delete and
update triggers). Repair cells: `rebuild` alone, then one further ordinary
update pass to test whether the rebuild holds.

## Recorded per cell

stale-term hits (index hits for a probe term whose current body no longer
contains that term) · new-term misses (rows containing a probe term now that
the index does not return at all) · ghost rowids (index docs with no content
row) · MATCH hits · snippet/query mismatches (returned snippet does not contain
the searched term) · index doc count vs content row count · `recall@5` ·
`integrity-check` verdict · exception count, class, message, error code.

## Measurement notes that change how the numbers must be read

1. `SELECT rowid FROM facts_fts` **cannot** be used to count index rows or find
   ghosts: for an external content table a query without `MATCH` is passed
   through to the content table (sqlite.org/fts5.html, s.4.4.2). Ghost counts
   here come from the set difference between content ids and the rowids
   returned by a `MATCH` over all 320 anchor tokens, which reads the index.
2. `fts5vocab` was tried first and discarded: in this build the `row` form
   exposes `term`, `doc` and `cnt`, and it returned term-level aggregates (103
   rows and only 2 distinct `doc` values for the 50-row fixture), not one row per
   indexed document, so it cannot enumerate index docs. Re-checked in
   `corrections-check.json` on a 60-fact store: same shape, 121 rows, 2 distinct
   `doc` values. The ghost counts therefore come from note 1's MATCH-anchor set
   difference, and `raw-records.json` `meta.notes` was corrected to say so in the
   correction round.
3. The exception is raised by the **column-fetch** path, not by MATCH. In the
   drifted state `SELECT rowid FROM f WHERE f MATCH 'subj07'` returns the
   deleted rowid 7 without error, while `snippet()`/`highlight()` on the same
   query raise `sqlite3.DatabaseError` with SQLite error code 267
   (`SQLITE_CORRUPT_VTAB`) and message "database disk image is malformed".
   CPython renders the generic message; the docs describe this path as column
   values that could not be found. Both the code (267) and the message are
   recorded as observed. `PRAGMA integrity_check` returns `ok` and the FTS5
   `integrity-check` command returns no error in the same state.
4. Single SQLite version. No cross-version claim is made; the fixture was not
   run on a second build, so per the brief's failure condition the page ships
   with the rowid-diff check and does not assert cross-version behaviour.

## Files

- `matrix.csv` — one row per cell, the recorded columns above.
- `raw-records.json` — meta (versions, seed, timestamps, mutation counts) plus
  every cell with per-query detail and exception records.
- `exception-probe.json` — the isolated three-statement diagnosis of which call
  raises and at which error code, on a 50-row in-memory fixture.
- `verify_mechanisms.py` — the correction round's smaller re-check (60 facts,
  standard library only, under a second): updated-row snippet text, the
  267 on the column fetch, the ghost derivation, the token prefix and the
  `fts5vocab` shape. This is not the original harness.
- `corrections-check.json` — that script's recorded output, including the
  verbatim snippet `gamma [rot1x11] anchor011` for the query `subj11`.

## Reproduction

The original fixture harness was **not retained** outside the run's scratch
directory, so there is no script here that regenerates `matrix.csv` cell for
cell. What is reproducible from this directory:

1. `python3 verify_mechanisms.py` — standard library only, in-memory, under a
   second. It rebuilds the same DDL, applies one ordinary update pass and one
   delete with no triggers, and writes `corrections-check.json`: the updated
   row's snippet (current text, stale highlight offsets), the `267` raised by
   the column fetch, the ghost set difference, `MATCH 'anchor'` versus
   `MATCH 'anchor*'`, and the `fts5vocab` shape. Run on SQLite 3.45.1 /
   CPython 3.12.3, the build recorded in `raw-records.json`.
2. The DDL and the two CI assertions quoted in the article. They reproduce the
   checks, not the 300-fact cell table.
3. `matrix.csv` and `raw-records.json` are the run's recorded output. They are
   the evidence for the counts; they are not a download-and-run bundle, and a
   rerun of a different harness will not produce the same 40/20/20/20 rows.

## Correction round (2026-12-19)

Five corrections were requested after review and applied here; the historical
run output was not regenerated, only the provenance notes and the article text.

- C1 — the article's opening described a `staging`→`production-east` fact and a
  snippet that "highlighted staging". No such string exists in these records
  (the fixture rotates `subj`→`rot` tokens) and the stated mechanism was wrong:
  the snippet renders the *content table's* text with the index's stale offsets.
  Rewritten to the recorded case, with the verbatim snippet now in
  `corrections-check.json` (`check_1_update_snippet`).
- C2 — this section previously told the reader to run `run_fts_fixture.py`,
  which is not published. Replaced with what is actually runnable.
- C3 — `raw-records.json` `meta.notes` said ghosts came from `fts5vocab(row).doc`;
  notes 1–2 here say `fts5vocab` was discarded and ghosts came from the
  MATCH-anchor set difference. `meta.notes` is corrected, the old string is kept
  verbatim under `meta.notes_correction.previous_text`, and the file is rehashed.
- C4 — the article claimed the bare `MATCH 'anchor'` form was "exercised" with no
  record. It is now recorded: `check_4_prefix_token` (60 vs 0 rowids).
- C5 — the sibling-page sentence now uses that page's own wording (of 60
  queries, the 14 that raised stopped raising once the phrase was quoted).

## Correction round 2 (2026-12-19, review requests C6–C9)

Four further corrections were requested and applied to the article, the schema
partial and the review receipt. The run output in `matrix.csv`,
`raw-records.json`, `exception-probe.json` and `corrections-check.json` was not
regenerated; those files are unchanged from the round-1 state.

- C6 — the three sqlite.org/fts5.html locators in the article pointed at
  sections 4.4.1–4.4.3, which are the contentless-table sections, instead of
  the external-content sections. Re-checked against a fresh GET of the page at
  2026-12-19T01:05Z: "It is still the responsibility of the user ..." is in
  4.4.3 External Content Tables; "may become unintuitive" and "effectively
  passed through to the external content table" are in 4.4.4 External Content
  Table Pitfalls; "does not copy existing rows ..." and the `'rebuild'`
  description are also in 4.4.4, with `'rebuild'` additionally documented
  under 6.12. The article now uses anchor links
  (`#external_content_tables`, `#external_content_table_pitfalls`,
  `#the_rebuild_command`). No quotation was rewrapped and none was re-sourced:
  the same five sentences, correctly located.
- C7 — the receipt's first-party-test claims bound two stale run hashes. This
  file was bound as `2f2486ab7b05ce96...` and hashes to `57b0cce809bb9c23...`
  after the round-1 edit; `raw-records.json` was bound as `93e0c86fc93bd416...`
  and hashes to `67c599a535d7d4b4...` (which `public_artifacts` already held).
  Round 1 recomputed `public_artifacts` but not the `run.sha256` fields, so
  `tools/publication_gate.py check` failed with "Run evidence hash mismatch"
  regardless of review status. Both bindings are recomputed in this round.
- C8 — the JSON-LD `dateModified` was 00:30 while the frontmatter `lastmod`
  was 00:47. Both now read 2026-12-19T01:06:00+00:00, and the receipt's
  `schema_sha256` is updated.
- C9 — the "REPLACE conflict handling on the content table" parenthesis was
  loose. The documented restriction (section 4.4.3) is that external content
  tables "do not support REPLACE conflict handling. Any operations that
  specify REPLACE conflict handling are handled using ABORT" — a statement
  about the FTS5 table, not about the content table. The sentence is now
  quoted, and the `INSERT OR REPLACE`-on-the-content-table case is marked as
  unexercised rather than asserted.
