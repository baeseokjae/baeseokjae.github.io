---
title: "The Newest Fact Ranks 21st of 40: The Timestamp Encoding That Silently Reorders Your Agent's Memory"
date: 2026-12-18T00:00:00+00:00
lastmod: 2026-12-18T00:58:17Z
description: "A stdlib-only SQLite fixture on one host: mixing 'T'-separated and space-separated ISO-8601 strings in one created_at column put an event 100 minutes older on top of ORDER BY created_at DESC, left 10 of 10 recency slots stale, ranked the true newest row 21st of 40 and inverted 400 of 780 row pairs, while julianday() and an INTEGER epoch column returned the true newest row. Per-arm results, the exact Python writers and the two repairs."
draft: false
tags:
  - agent memory
  - sqlite timestamp
  - order by created_at
  - iso 8601
  - julianday
  - recency ranking
  - daylight saving time
  - sqlite text collation
  - memory retrieval
  - reproducible fixture
cover:
  image: /images/agent-memory-timestamp-recency-ordering-2026-presentation.png
  alt: 'Table from this article''s SQLite fixture showing rows in a top-10 window that are older than the tenth row of the true-time order, per arm and per reader: raw TEXT leaves 4 stale in the 160-row mixed-encoding arm, 10 of 10 in the two-writer arm, 2 in the mixed-offset arm and 2 in the DST-fold arm; julianday() clears the first three arms but still leaves 2 in the DST fold; an INTEGER epoch column is 0 in all four arms.'
  caption: 'Stale rows inside a LIMIT 10 recency window, per reader · local fixture, one host, SQLite 3.45.1'
schema: "schema-agent-memory-timestamp-recency-ordering-2026"
---

A support agent is asked for the current plan at 03:10 and answers "Starter". The account moved to Enterprise at 02:55, and that row is in the table, written by the newer component, fifteen minutes before the question. Both rows carry a timestamp. The query is `ORDER BY created_at DESC LIMIT 20`. Nothing errors, nothing timed out, no delete went wrong — the 02:15 row came back and the 02:55 row did not, and the model answered from the older fact with full confidence.

This post is a measurement of one cause of that, isolated from the others. It is not a story about clocks drifting or embeddings lagging: every value in the fixture below is current and correctly written by the process that wrote it. What is wrong is the *order* SQLite returns the rows in, because the column is TEXT and the writers did not agree on how to spell a timestamp. The scope of that fault is narrow and worth stating up front: it reorders rows that share a calendar date, which is exactly the population a recency window selects.

The same family of failure appears from the other direction in [the write-visibility window test](/posts/agent-memory-write-visibility-window-2026/), where the row exists but has not propagated yet. Here there is no lag at all. There is also a schema context worth reading first if you are still choosing a store: [the agent memory architecture guide](/posts/agent-memory-architecture-guide-2026/) covers durability and layout, and this page is about what happens to one column after two components have both touched it.

## A timestamp column is not a timestamp type

SQLite does not have a date type. The [datatype documentation](https://sqlite.org/datatype3.html) says it plainly: "SQLite does not have a storage class set aside for storing dates and/or times. Instead, the built-in Date And Time Functions of SQLite are capable of storing dates and times as TEXT, REAL, or INTEGER values" — TEXT, as the docs put it, "as ISO8601 strings". So a timestamp column holds whatever the writer put in it, and if you declared it TEXT it is compared as text, by a collating sequence. The same page gives the ORDER BY rule: if the sorted expression is a column, the column's collating sequence decides; and where no collation is otherwise assigned, "the BINARY collating function is used for comparison." A TEXT column declared without `COLLATE` therefore gets byte-by-byte comparison.

That is fine when every row is spelled the same way, and it is invisible when it is not. In ASCII, a space is `0x20` and `T` is `0x54`. In an ISO-8601 timestamp the separator sits at index 10 — before any hour, minute or second digit:

```python
'2026-11-01 10:50:00' < '2026-11-01T10:45:00+00:00'   # True
'2026-11-01T10:55:00Z' > '2026-11-01T10:55:00+00:00'  # True
```

The first line is the whole bug. On the same calendar date, *every* `T`-separated row outranks *every* space-separated row, no matter what time either one records, because the comparison is decided at the separator before the clock is ever read. The second line is the tie-break among equal times: `Z` (0x5A) sorts above `+` (0x2B), so a `Z`-suffixed row wins a tie against an otherwise identical `+00:00` row.

The damage stops at the date boundary, and that is worth being precise about: rows from different dates compare correctly, because the date prefix is read before the separator ever is — a zero-padded `2026-11-02` row outranks any `2026-11-01` row whatever its separator. The inversion lives inside a single calendar date, where a row written by one component can sit below a row written by the other regardless of which is newer. That is not a small window in practice: it is the day your retrieval window is mostly made of.

## Four writers, four formats, one column

None of these calls is wrong on its own, and all four look like a timestamp in a log line. The [Python datetime documentation](https://docs.python.org/3/library/datetime.html#datetime.datetime.isoformat) gives the reason they differ: `isoformat(sep='T', ...)` defaults to `T`, while "For a datetime instance d, str(d) is equivalent to d.isoformat(' ')" — a space. The offset appears only "if utcoffset() does not return None".

```python
from datetime import datetime, timezone

def legacy(ts):            # str(naive UTC) -> space, no offset
    return str(ts.astimezone(timezone.utc).replace(tzinfo=None))
    # '2026-11-01 07:40:00'   ('.123456' appended when microsecond != 0)

def current(ts):           # aware UTC -> 'T' plus offset
    return ts.isoformat()
    # '2026-11-01T07:40:00+00:00'

def hand_rolled(ts):       # strftime with a literal Z
    return ts.strftime('%Y-%m-%dT%H:%M:%SZ')
    # '2026-11-01T07:40:00Z'

def migrated(ts):          # a migration that used SQL-style second precision
    return ts.strftime('%Y-%m-%d %H:%M:%S')
    # '2026-11-01 07:40:00'
```

A detail worth correcting because it is easy to get backwards: the separator comes from `str()` versus `.isoformat()`, not from `utcnow()` versus `now(timezone.utc)`. `datetime.utcnow().isoformat()` emits `T` and still no offset — naive and `T`-separated. The missing offset and the wrong separator are two independent choices that a refactor can make in either order.

## The fixture: 40 events, four readers, one host

Everything below comes from one stdlib-only Python process, one SQLite file, no network and no model: Python 3.12.3, SQLite 3.45.1, Linux aarch64, `TZ=UTC`, `zoneinfo` for America/Los_Angeles. The table is the shape an agent memory table usually has, with one extra column so no reader can cheat:

```sql
CREATE TABLE memory (
  id INTEGER PRIMARY KEY,
  event_uid TEXT NOT NULL,
  encoding TEXT NOT NULL,
  created_at TEXT NOT NULL,
  epoch INTEGER NOT NULL,       -- the "write an integer" repair column
  true_epoch INTEGER NOT NULL   -- measurement truth; never read by any reader
);
```

The forty events are five minutes apart from `2026-11-01T07:40Z`, which puts them across the 02:00 PDT → 01:00 PST fold at 09:00Z. Four arms reuse the same instants:

- **A, four encodings in one column.** Every event written four times, one row per encoding: 160 rows, the "what does byte comparison do" arm.
- **A2, two writers, one row per event.** Events e00–e19 written with `isoformat()` (`T`), e20–e39 written with `str()` (space). This is the realistic case: the older rows came from the component that was refactored away, or the newer ones did.
- **B, one instant in two offsets.** Twelve instants 120 minutes apart, each stored twice, as `+00:00` and as `+09:00`: 24 rows, all describing correct absolute times.
- **C, local naive across the fold.** Twelve events ten minutes apart from 08:30Z, written as America/Los_Angeles wall clock with no offset — the shape you get from `strftime` on a local `datetime`.

Each arm is read four ways, and the metric that matters is not top-1 correctness but how much of a recency window is displaced:

```sql
SELECT ... FROM memory ORDER BY created_at DESC, id;             -- raw TEXT
SELECT ... FROM memory ORDER BY datetime(created_at) DESC, id;   -- parse to text
SELECT ... FROM memory ORDER BY julianday(created_at) DESC, id;  -- parse to number
SELECT ... FROM memory ORDER BY epoch DESC, id;                  -- integer column
```

"Stale rows" counts returned rows whose true instant is strictly older than the **threshold row**: order every row in the arm by true epoch descending and take the tenth one — `sorted(true_epochs, reverse=True)[9]`, each row counted separately, so the four spellings of a single event occupy four of the first ten positions. In arm A that row is e37 at 10:45Z; the tenth *distinct* instant is e30 at 10:10Z, and against that stricter bar arms A and B would both score 0 of 10 rather than 4 and 2. The metric is therefore not tie-blind, and it is worth saying what that means: a returned row that repeats an event at or above the threshold row is never stale by itself, but it does consume one of the ten slots, which is exactly the displacement the table measures.

## Result 1: the separator decides more than the clock

| arm | rows | raw TEXT | `datetime()` | `julianday()` | `INTEGER epoch` |
|---|---|---|---|---|---|
| A · four encodings, one column | 160 | **4 of 10** stale; 3,120 of 12,720 pairs inverted | 0; 0 | 0; 0 | 0; 0 |
| A2 · two writers, one row each | 40 | **10 of 10** stale; 400 of 780 pairs inverted | 0; 0 | 0; 0 | 0; 0 |
| B · same instants, two offsets | 24 | **2 of 10** stale; 38 of 276 pairs inverted | 0; 0 | 0; 0 | 0; 0 |
| C · local naive across the fold | 12 | **2 of 10** stale; 15 of 66 pairs inverted | **2 of 10**; 15 of 66 | **2 of 10**; 15 of 66 | 0; 0 |

In arm A the top row happened to be the right *event* — e39, the newest — because that event was written in all four spellings, and its `Z` form outranks its own `+00:00` form on the same second. The window was still wrong. The ten returned rows were the ten `T`-separated spellings of events e39 down to e35, so four of them were older than the threshold row, e37 at 10:45Z — the tenth row of the true-time order, not the tenth distinct instant — and 3,120 of the 12,720 ordered pairs came back reversed. Note which rows lost: not the newest, but every space-separated row, ranked below a `T`-separated row of the same date that recorded an earlier instant. With a single writer per event, arm A2, the top row itself is wrong: `ORDER BY created_at DESC` returned **e19 at 09:15Z** as the newest row while **e39 at 10:55Z** sat at rank 21 of 40, below all twenty `T` rows — a fact 100 minutes stale presented as the latest. Every one of the ten window slots was stale, and 400 of 780 pairs were inverted, which is exactly the 20 `T` rows × 20 space rows cross product: each displaced pair, once.

The twenty-row window that a "latest 20 facts" retrieval actually uses is worse, not better: the same ordering puts all twenty `T` rows in the top twenty, so the window is filled entirely by the older writer's rows. That is arithmetic from the returned order, not a separate measurement — but it is the arithmetic your retrieval layer performs every request.

The control matters as much as the failure. Run each encoding alone in its own 40-row table and raw TEXT produces 0 stale rows and 0 inverted pairs under all four readers. The bug is not "SQLite cannot sort timestamps". It is "SQLite compares the bytes you gave it, and two writers gave it different bytes."

## Result 2: the same instant, written twice, in two offsets

Arm B writes each instant as `+00:00` and again as `+09:00`. Both rows are correct; they describe the same moment. Byte order does not care about that. `2026-11-01T16:00:00+00:00` and its Tokyo twin `2026-11-02T01:00:00+09:00` compare date-first, so the `+09:00` spelling of every instant sorts nine hours into the future, and the top of the list interleaves rows nine hours apart. The top row was still the newest instant (both spellings of it exist), but two of the ten returned rows were older than the threshold row — o7, the fifth distinct instant, because every instant is stored twice — and 38 of 276 pairs came back inverted.

`datetime()` and `julianday()` both handle this: they normalise the offset, and on this build they returned 0 stale rows and 0 inversions. The [date function documentation](https://sqlite.org/lang_datefunc.html) sets out why:

> Formats 2 through 10 may be optionally followed by a timezone indicator of the form "[+-]HH:MM" or just "Z". The date and time functions use UTC or "zulu" time internally, and so the "Z" suffix is a no-op. Any non-zero "HH:MM" suffix is subtracted from the indicated date and time in order to compute zulu time.

That is the mechanism the parse repairs rely on, and it is why the same four spellings probe to one value:

```
'2026-11-01 07:40:00'            -> julianday 2461345.819444444
'2026-11-01T07:40:00+00:00'      -> julianday 2461345.819444444
'2026-11-01T07:40:00Z'           -> julianday 2461345.819444444
'2026-11-01 07:40:00.123456'     -> julianday 2461345.819445868
```

The fourth line is the one to watch: `julianday()` keeps the fraction, and `datetime()` does not. The same probe printed `2026-11-01 07:40:00` for both the fractionless and the `.123456` string. Ordering a store by `datetime(created_at)` therefore collapses rows that differ only below one second into a tie, which the `id` tiebreak then resolves arbitrarily. That is a real limitation of the text-parse repair, measured incidentally here rather than designed in.

## Result 3: the fold cannot be repaired at query time

Arm C is the case that survives every read-side fix. Twelve events ten minutes apart, written as local wall clock: the strings `2026-11-01 01:30:00`, `2026-11-01 01:40:00` and `2026-11-01 01:50:00` each appear **twice**, because that hour exists twice in America/Los_Angeles that night — once at UTC−7 and once at UTC−8. The two rows are genuinely an hour apart in real time and identical on disk.

No reader recovered that. Raw TEXT, `datetime()` and `julianday()` each left 2 of 10 window rows stale with 15 of 66 pairs inverted, because all three are ranking the same uninformative string. The information was lost at write time: a naive local timestamp with no offset cannot be mapped back to an instant, and no amount of parsing invents the offset. Only the `INTEGER epoch` column — written from an aware instant at insert time — was exact, 0 of 10 and 0 inversions.

This is the boundary between this page and [the DST overlap handled by scheduling code](/posts/nightly-agent-scheduler-overlap-2026/): there, the duplicate hour threatens two jobs running twice; here it silently welds two different facts into an indistinguishable pair of rows.

## The two repairs, measured on the same rows

**Repair 1: store the instant, format at the edge.** An `INTEGER` column of Unix seconds written from an aware `datetime` (`int(ts.timestamp())`), with the display string rendered when you print it, was exact in all four arms — 0 stale, 0 inversions, including the fold. It is the only repair that survives arm C. It costs a schema change and a migration, and it is the one I would choose for a table that will outlive the current refactor. Ordering by an integer also keeps whatever index you put on that column meaningful when rows are paged — the stability question the [OFFSET pagination on a moving store](/posts/agent-memory-offset-pagination-export-2026/) test starts from.

**Repair 2: keep TEXT, parse on every read.** `ORDER BY julianday(created_at)` (or `datetime()`) fixed arms A, A2 and B outright: 0 stale rows, 0 inverted pairs, no migration, no backfill, one query edit. It cannot fix arm C, and `datetime()` loses sub-second distinctions while `julianday()` keeps them. It also parses on every row you sort, which I did not benchmark and therefore do not claim anything about.

A third, weaker option is worth naming because teams reach for it: write aware UTC with one separator and keep byte ordering. That is what the control arms show working — one encoding, 40 rows, every reader clean. It is a real fix for the separator problem and no fix at all for offsets, mixed precision, or a legacy row that predates the convention.

## Why nothing raises, and the query that finds it

`ORDER BY` on TEXT has no format validation to fail, so there is no error to catch: the query returns a plausible order, the window fills, and the wrong fact wins the recency boost. The cheapest detection is a census of spellings in the column, which I ran on a scratch table holding all four spellings to confirm each predicate matches what it claims to:

```sql
SELECT COUNT(*)                                          AS rows,
       SUM(created_at LIKE '%T%')                        AS t_separator,
       SUM(created_at LIKE '% %')                        AS space_separator,
       SUM(created_at LIKE '%Z')                         AS zulu_suffix,
       SUM(created_at GLOB '*[+-][0-9][0-9]:[0-9][0-9]') AS numeric_offset,
       SUM(created_at LIKE '%.%')                        AS has_fraction
FROM memory;
```

Any table where more than one of those columns is non-zero is a table where `ORDER BY created_at` is ranking byte prefixes. Add a `MIN(created_at)`/`MAX(created_at)` glance for the second tell: a `MAX` whose date is in the future, or a `MIN` a day off from the oldest row you know about, is the same bug from the other end.

## The rule

One column type, one timezone, one separator. Write aware UTC — or an integer — and compare with the integer or with `julianday()`. Never mix a string timestamp with a recency score that assumes the string is sortable, and never let two components each own "the" timestamp format. If a table already has the mixture, prefer the integer migration; if you cannot migrate, put `julianday()` in every ordering path and accept that the fold rows are still ambiguous.

## Reproduce it

```bash
git clone --depth 1 https://github.com/baeseokjae/baeseokjae.github.io
cd baeseokjae.github.io
TZ=UTC python3 research/evidence/agent-memory-timestamp-recency-ordering-2026/fixture.py
```

The script writes `results.jsonl` and `environment.json` beside itself and the SQLite file into `$TMPDIR`; it needs no network and no dependencies. Run it in a copy if you want to keep the recorded `environment.json`, which each run overwrites. The published run is [results.jsonl](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-timestamp-recency-ordering-2026/results.jsonl) — 50 records, one per arm and reader — with its stdout in [run.log](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-timestamp-recency-ordering-2026/run.log), the machine and versions in [environment.json](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-timestamp-recency-ordering-2026/environment.json), the harness in [fixture.py](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-timestamp-recency-ordering-2026/fixture.py), and the run/source manifest in [manifest.json](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-timestamp-recency-ordering-2026/manifest.json). The fixture is deterministic: a second execution on 2026-12-18, two days after the recorded run of 2026-12-16, reproduced `results.jsonl` byte for byte (`7ca673a3275aaa82dc7859112ef37b3ef8a75eea908806367622409dd0c1abec`); that execution's stdout, its hashes and the byte comparison are in [rerun-2026-12-18.log](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-timestamp-recency-ordering-2026/rerun-2026-12-18.log), whose last line reports the script's own elapsed 0.15 s. `environment.json` does not reproduce — it records the start time and versions of each run, including the original 2026-12-16T00:16:24Z window. Every file above is a first-party original written for this post; nothing here is a third-party download and there are no credentials in the bundle.

## What this does not prove

It is one host and one build: SQLite 3.45.1 as reported by the Python process that ran it. A different build could accept or reject `Z` or a six-digit fraction differently, and the article does not generalise beyond the version recorded in `environment.json`.

It is synthetic and small: 40 events, 24 offset rows, 12 fold rows, spaced on exact five- and ten-minute boundaries with no concurrent writers, no clock skew and no sub-second timestamps except where noted. It demonstrates the mechanism and its repairs, not how common mixed encodings are in real codebases — no production database was inspected, and no prevalence figure is claimed.

It says nothing about speed. `julianday()` on TEXT plausibly prevents index use, but that was not benchmarked here and is not asserted. The timings quoted are the script's own wall-clock totals on one machine, not a comparison.

Finally, it is not a test of any vendor's memory product. The table is a generic SQLite shape, the four writers are plain Python, and the numbers describe those rows only.
