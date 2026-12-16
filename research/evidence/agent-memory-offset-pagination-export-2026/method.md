# Method: agent-memory-offset-pagination-export-2026

Reproducible fixture for the claim that OFFSET paging on a mutating SQLite `facts`
table silently drops rows that stay live.

## Environment (measured, this run)

- host `a1-instance`, Linux 7.0.0-1020-oracle aarch64, glibc 2.39
- CPython 3.12.3, stdlib only (`sqlite3`, `threading`, `time`, `json`)
- SQLite library 3.45.1, pysqlite module 2.6.0
- `PRAGMA journal_mode=WAL`, `PRAGMA synchronous=NORMAL`
- 5,000 facts, page size 100, no model, no network
- run window 2026-12-15T09:04:34Z .. 09:05:25Z (51.7 s wall clock, 155 trials)

## Tables

```sql
CREATE TABLE facts(id INTEGER PRIMARY KEY, text TEXT, created_at TEXT);
-- ids 1..5000, created_at monotonic, payload 'fact-<id>'
```

## Arms

| arm | SQL | transaction scope |
|---|---|---|
| A | `SELECT id,text FROM facts ORDER BY id LIMIT 100 OFFSET k` | fresh connection per page, default `isolation_level`; no implicit transaction is opened for a bare `SELECT`, so each page is an independent autocommit read |
| B | `SELECT id,text FROM facts WHERE id > ? ORDER BY id LIMIT 100` | fresh connection per page, autocommit; cursor is `last = rows[-1].id` |
| Bcreated | `SELECT id,created_at FROM facts WHERE (created_at,id) > (?,?) ORDER BY created_at,id LIMIT 100` | keyset on a non-monotonic key |
| C | same SQL as A | one connection with `isolation_level=None`, `BEGIN` before page 1, `COMMIT` after the last page |

## Scenarios

- `S1_single_delete` — after page 1 completes, the compactor deletes the 100 oldest
  live rows and commits; the table is then left untouched, so any row the export
  skips at the next boundary stays live until the end.
- `S2_delete_each_page` — the same 100-row delete after every page.
- `S3_backdated_insert` — after page 5 of arm Bcreated, insert a new row (id 5001,
  `created_at` 2025-06-01) that sorts *before* the current watermark.
- `S4_timer_5ms` — compactor thread deletes 20 oldest live rows every 5 ms.

## Verifier (compares sets, never `COUNT(*)`)

Per trial the fixture records the exported id list, the set live at the end, the set
the compactor deleted, then computes:

- `missing_live = live_at_end − exported` — rows that existed the whole time and were
  never exported. This is the bug signal.
- `skipped_then_deleted = deleted_during_run − exported` — rows the compactor removed
  before the export reached them. Legitimately absent from a point-in-time export;
  **not** counted as a defect.
- `duplicates`, `extra_exported_not_in_start`, `pages`, `elapsed_ms`, `exit_code`.
- `count_match_but_incomplete` — true when `|exported| == |live_at_end|` while
  `missing_live > 0`, i.e. the case a row count cannot detect.

Set difference is used throughout; the first 20 missing ids are printed per trial.

## Run

```
python3 fixture.py <scratch-dir> 20 5
```

Writes `results.json` (per-trial rows plus a per-arm summary) into the scratch dir.
`results.json` and `run.log` here are the raw records from the 2026-12-15 run.
