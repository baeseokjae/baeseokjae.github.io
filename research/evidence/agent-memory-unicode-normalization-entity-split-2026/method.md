# Method — Unicode identity fixture (research stage, 2026-12-11)

Reproduce with `python3 fixture.py` from this directory. No network, no GPU, no
paid tools; wall clock under 2 seconds.

## Environment (recorded, not assumed)

- Host: Linux 7.0.0-1020-oracle, CPython 3.12.3, SQLite 3.45.1 with FTS5 available.
- Fixture dir: this run's private `$TMPDIR/fix`, then copied here.
- Measurement timestamp: 2026-12-11T00:17:52Z (`env.at` in measurements.json).

## Fixture

Eleven entities, each with four surface forms (canonical, canonically
decomposed, fullwidth/ligature variant, and the ASCII spelling a caller would
type) = 44 strings:

| entity | surfaces used |
|---|---|
| José Álvarez | NFC, NFD (e + U+0301), fullwidth, "Jose Alvarez" |
| Jose Alvarez | second, distinct person with an ASCII-only name |
| İlker Yılmaz | U+0130, I + U+0307, fullwidth, "ilker yilmaz" |
| Müller | NFC, NFD (u + U+0308), fullwidth, "Muller" |
| Straße GmbH | ß, same, fullwidth, "Strasse GmbH" |
| ÅNGSTRÖM Labs | composed, decomposed, fullwidth, "Angstrom Labs" |
| 한국어 | precomposed Hangul, conjoining Jamo (U+1112…), same, "Korean" |
| ﬁ Ligature Co | U+FB01, same, fullwidth, "fi Ligature Co" |
| Qwen Local | ASCII, same, fullwidth, "qwen local" |
| Zoe Park | ASCII, same, fullwidth, "Zoe Park" |
| Nguyễn Thị Hoa | composed, decomposed, fullwidth, "Nguyen Thi Hoa" |

Three ingestion policies, each a single function applied to every surface at
insert and at query time: `raw` (identity), `nfc` (`unicodedata.normalize("NFC")`),
`nfkc_casefold` (`NFKC` then `str.casefold()`).

## What is measured

1. `rows_after_44_inserts` — rows in a table with `UNIQUE(key)` after the same
   person arrives through all four surfaces; `entities_split` counts distinct
   keys one entity produced; `distinct_people_merged` lists keys shared by two
   different entities (false merges).
2. `single_form_lookup` — insert only the canonical surface per entity, then
   look up all 44 surface forms by exact key. `miss_of_44` is the silent
   zero-hit count; `missed_forms` is listed verbatim.
3. FTS5 `unicode61` at `remove_diacritics=1` (default) and `0` over the canonical
   names, querying `jose`, `José`, `muller`, `strasse`, `qwen local`.
4. SQLite built-ins: `lower()`, `upper()`, and `COLLATE NOCASE` equality.
5. `casefold_probe.json` — `casefold()` alone vs `NFKC + casefold()` per string.

## Limits

- 11 entities, one host, one SQLite build, deterministic; not a survey of other
  databases, ICU-collated stores, or Postgres `citext`.
- The ASCII surface of a name is a real ambiguity, not a normalization bug: it
  may denote a different person (the fixture includes one such pair).
- No embedding was computed; this fixture stops at the string key, on purpose.
- One replication per cell; the script is deterministic so reruns are identical.
