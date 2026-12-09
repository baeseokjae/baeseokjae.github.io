---
title: "GPT-4o, CI/CD, C++: When Your Agent's Keyword Memory Search Raises Instead of Retrieving"
date: 2026-12-07T12:45:00+00:00
lastmod: 2026-12-07T12:45:00+00:00
description: "A 300-fact local SQLite FTS5 fixture: raw interpolation raised on 14 of 60 queries and returned zero rows for 15 of 20 identifier queries, while quoting the whole string as one phrase removed every exception and moved identifier recall@5 from 3/20 to 11/20 — leaving 7 identifier queries unanswered, with a trigram index measured at 1.63x the unicode61 size."
draft: false
tags:
  - sqlite fts5 query syntax
  - hybrid agent memory
  - keyword search agent memory
  - fts5 operationalerror
  - bm25 keyword arm
  - fts5 quote phrase query
  - trigram tokenizer substring
  - memory retrieval silent failure
  - query escaping sqlite
  - agent memory hybrid search
cover:
  image: /images/agent-memory-keyword-search-query-crash-2026-presentation.png
  alt: "Three-panel chart from a 300-fact FTS5 fixture: raw query interpolation raised 14 exceptions out of 60 queries and found 3 of 20 identifier targets, while quoting the string as one phrase raised 0 and found 11; the trigram index measured 104 KiB against 64 KiB for unicode61 and porter."
  caption: "Recorded counts from the fixture run: exceptions, identifier recall@5, and index size"
schema: "schema-agent-memory-keyword-search-query-crash-2026"
---

A hybrid memory store usually has two arms: an embedding index and a keyword index, often SQLite FTS5, fused at retrieval time. The embedding arm gets the attention. The keyword arm gets a single call — `SELECT ... WHERE memory MATCH ?` — with the agent's query string passed straight through. That works for sentences and fails for exactly the strings agents remember most: product names, versions, environment variables, paths, tickers, error codes.

The failure is not subtle at the storage layer. In a 300-fact local fixture with 60 queries, 14 queries raised `sqlite3.OperationalError` when passed to `MATCH` unchanged, and 15 of the 20 identifier-shaped queries returned zero rows. Quoting the whole string as one FTS5 phrase removed every exception (0/60) and raised identifier recall@5 from 3/20 to 11/20. It did not fix everything: 7 identifier queries still returned nothing — five because the query phrase does not occur verbatim in the matching fact, and two because the string occurs nowhere in the 300-fact corpus.

The rest of this article is the measurement, the builder, and the two checks that tell you whether your keyword arm is failing loudly, failing silently, or simply ranking badly.

## MATCH is a query language, not a text search

FTS5 parses the right-hand side of `MATCH` as an expression. Barewords — ASCII letters, digits and underscore — are terms; every other character has a syntactic role or is invalid outside a quoted string. The documentation is explicit that anything else must be quoted: strings containing other characters "must be quoted", and the set of characters accepted unquoted may change in future versions ([sqlite.org/fts5.html#fts5_strings](https://sqlite.org/fts5.html#fts5_strings)).

That single rule explains four different-looking errors. `gpt-4o` is parsed partly as a column filter and rejected with `no such column: 4o` — the same error a deliberate `foo:gpt` produces for a nonexistent column `foo`. `s3://bucket` becomes a column reference `s3` before the `:` and fails the same way. `ci/cd`, `c++ bindings` and `pgvector 0.7.4` fail as syntax errors near `/`, `+` and `.` respectively, and `OLLAMA_KV_CACHE_TYPE=q8_0` fails near `=`. Underscore is the one punctuation character that survives: `num_ctx` and `retry_backoff_ms` search normally, which is why a store tested with setting names can look healthy right up until the first product name or file path arrives.

## What the fixture measured

The fixture is 300 short memory facts of the kind an agent stores about code and configuration, generated from ten templates that mix product identifiers (`GPT-4o`, `CI/CD`, `C++`, `pgvector 0.7.4`, `Node.js`, `s3://bucket`, `claude-3.5-sonnet`, `GPT-4.1`), snake_case settings, file paths, and Korean and accented French sentences. The query set is 60 strings: 20 identifier-shaped queries, each with a recorded anchor string (18 of which occur in the corpus), and 40 conversational queries. Each tokenizer got its own FTS5 table, and each was searched with two builders — raw interpolation, and the whole string quoted as a single phrase — on CPython 3.12.3 with SQLite 3.45.1 on 2026-12-07.

| Builder | Tokenizer | Exceptions (of 60) | Identifier recall@5 (of 20) | Zero-row identifier queries |
|---|---|---|---|---|
| raw | unicode61 | 14 | 3/20 | 15 |
| raw | porter | 14 | 3/20 | 15 |
| raw | trigram | 14 | 4/20 | 14 |
| quoted phrase | unicode61 | 0 | 11/20 | 7 |
| quoted phrase | porter | 0 | 11/20 | 7 |
| quoted phrase | trigram | 0 | 11/20 | 7 |

Two things in that table deserve to be read together. The exception count is identical under all three tokenizers, because the failure happens while parsing the query string, before any tokenizer or index is consulted. And the raw row is not only loud: 14 of the 15 zero-row identifier queries are the same queries that raised, so a wrapper that converts the exception into an empty list turns the loud failures into silent ones without changing which queries fail.

## The silent failure is the one that costs you

`sqlite3.OperationalError` is documented as an error "related to the database" rather than the caller's argument ([docs.python.org/3/library/sqlite3.html#sqlite3.OperationalError](https://docs.python.org/3/library/sqlite3.html#sqlite3.OperationalError)). Nothing in the exception tells a generic retriever that the keyword arm should be skipped and the embedding arm given full weight; in practice the defensive shape is `try: ... except Exception: return []`, and from then on the keyword arm contributes nothing for identifier-heavy queries while the hybrid ranker keeps treating it as a working arm. If the query does not raise at all — `num_ctx`, `retry_backoff_ms`, a plain sentence — the arm returns rows and looks fine.

That asymmetry is worth instrumenting precisely: exception rate tells you nothing about query shapes that parse but cannot match. In the raw configuration, `노트북 모델 캐시` returned zero rows without raising, because the stored fact says `노트북의 모델 캐시`; the query tokenised into a term that appears nowhere. A parse counter would have called that query healthy.

## Quoting the string as a phrase

The fix is small enough to paste. Wrap the entire query in double quotes and double any internal double quote, so FTS5 treats the input as one phrase instead of an expression:

```python
def fts_quote(text: str) -> str:
    """Return an FTS5 phrase expression for arbitrary user text."""
    return '"' + text.replace('"', '""') + '"'

# con.execute("SELECT rowid FROM mem WHERE mem MATCH ? ORDER BY rank LIMIT 5", (fts_quote(q),))
```

This is the FTS5 equivalent of parameterising SQL: the value still reaches SQLite as a bound parameter, and the quoting happens inside the value, not the statement. The doubling of an internal quote follows SQLite's own rule for string literals, where a single quote inside a string is written as two ([sqlite.org/lang_expr.html#litvalue](https://sqlite.org/lang_expr.html#litvalue)); the `quote(X)` function page notes only that strings are surrounded by single quotes with "escapes on interior quotes as needed" ([sqlite.org/lang_corefunc.html#quote](https://sqlite.org/lang_corefunc.html#quote)). Phrase syntax and literal syntax agree on the doubling itself.

Measured effect on the same 60 queries: 0 exceptions under all three tokenizers, and identifier recall@5 went from 3/20 to 11/20 under unicode61 and porter, and from 4/20 to 11/20 under trigram. Two of the 20 identifier queries, `gpt-4o pricing` and `ci/cd best practice`, have no anchor row in the corpus at all, so 11/20 is the recorded figure and 11/18 the like-for-like one against the 18 queries that had a target row. The two zero-row queries that do have targets — `노트북 모델 캐시` (rowid 7) and `café mémoire` (rowid 8) — sit inside that 18: they are misses, not missing anchors.

Five of the 7 remaining zero-row queries have a target fact that does not contain the query phrase verbatim: `c++ bindings` against a fact that says "C++ against libsqlite3", `vector search pgvector` against "Vector search runs in pgvector 0.7.4", `q8_0 cache type` against `OLLAMA_KV_CACHE_TYPE=q8_0`, `노트북 모델 캐시` against `노트북의 모델 캐시는 …`, and `café mémoire` against "Le café et la mémoire vive". The other two, `gpt-4o pricing` and `ci/cd best practice`, are absent from the 300-fact corpus entirely, so no builder can retrieve them. A phrase is an exact token run, so for a paraphrase it converts "wrong results" into "no results" — safer, but not sufficient on its own.

## Trigram: substring matching, with limits

For mid-token substrings, including languages without spaces, FTS5 documents a trigram tokenizer: "a query or phrase token may match any sequence of characters within a row, not just a complete token" ([sqlite.org/fts5.html#the_trigram_tokenizer](https://sqlite.org/fts5.html#the_trigram_tokenizer)). In the fixture it did what the documentation promises for text the unicode61 tokenizer split badly. `café et la m` and `모델 캐시` returned 0 rows under unicode61 and 5 rows each under trigram, while ASCII substrings that already worked (`gpt-4`, `ci/`, `0.7.4`, `q8_0`) returned 5 rows under both.

It did not rescue punctuation-dropped identifiers. Of 12 identifier substring probes — nine with the punctuation dropped (`gpt4o`, `cicd`, `nodejs`, `s3bucket`, `claude3.5`, `retrybackoff`, `pgvector0.7.4`, `4o pricing`, `fts.py`) and three that keep it (`q8_0`, `ollama_kv_cache`, `config.yaml`) — all nine punctuation-dropped probes returned zero rows under both unicode61 and trigram, while the three that keep their punctuation returned 5 rows each. Trigram matches character sequences, so it cannot bridge a hyphen or slash that is present in the stored text but absent from the query. If an agent writes `cicd` for a fact that says `CI/CD`, neither tokenizer version helps; normalising the query's punctuation is a separate step.

The price is index size and a small latency cost. On the same 300 facts the on-disk index measured 65,536 bytes for unicode61 and porter and 106,496 bytes for trigram, 1.63x. Trigram phrase queries took a recorded p50 of 0.105 ms against 0.075 ms for unicode61 phrase queries, over 200 repetitions of the first 20 queries, warm cache, one process; recorded p95 was 0.11–0.25 ms across configurations. Treat the latency as indicative rather than reproducible: the counts and index sizes rerun exactly, but the 200-sample p95 does not (see "Rerun it yourself"). These are in-process numbers on a laptop-class host; they say the keyword arm is cheap either way, not that trigram is free at production scale.

## A schema that keeps both arms honest

The shape that follows from the measurements is two keyword columns: a unicode61 column for normal phrase queries, and a trigram column for substring and CJK matching. Query both, union the rowids, and let your existing fusion take over. The test that matters is not a benchmark, it is a regression assertion over the identifier shapes you actually store:

```sql
CREATE VIRTUAL TABLE mem_fts USING fts5(body, tokenize='unicode61');
CREATE VIRTUAL TABLE mem_trgm USING fts5(body, tokenize='trigram');
```

For the assertion, keep the 20 identifier strings your agents produce in a fixture and require two properties: zero exceptions over the whole list, and at least one hit per string in the union of both arms. In the recorded run the phrase builder alone satisfied the first property and 11 of 20 of the second. The trigram arm does not change those 20: it recovered the mid-token substring probes `café et la m` and `모델 캐시` (0 rows under unicode61, 5 under trigram), but it cannot recover the nine punctuation-dropped ASCII probes, which need normalisation instead. Those nine are a normalisation test, not a tokenizer test.

## Triage: parse miss, match miss, or rank miss

Three counters separate the failures, and they are cheap to add to the keyword arm's own wrapper. Count exceptions separately from empty result sets, and record the query string shape (does it contain characters outside `[A-Za-z0-9_]`) on both. A rising exception count means unquoted input; a rising empty-result count on identifier-shaped queries means phrases that do not occur, which is a data or normalisation problem rather than a query-syntax one. Only after both counters are flat is a low recall figure evidence about ranking or fusion weights.

One more distinction matters when you compare against the embedding arm: a keyword arm that returns nothing is not neutral. A fused ranking that sums per-arm rank evidence, as reciprocal rank fusion does, simply receives nothing from an empty list: the query that was configured as a two-arm hybrid silently ran as a single-arm search, with no configuration change and no log line.

## Limits

The corpus is synthetic: 300 short facts from ten templates, not captured production memories, and 20 of the 60 queries are identifier-shaped by construction, which weights the workload toward the failure. Only the keyword arm was exercised — no embedding arm, fusion weight or end-to-end hybrid ranking was measured, so nothing here predicts a hybrid system's final ordering. Two identifier queries (`gpt-4o pricing`, `ci/cd best practice`) have anchors absent from the corpus, so the like-for-like recall denominator is 18. Latency and index size are from one host, one process and a warm cache, and the size ratio is not normalised per token. No deployed memory product was inspected: the catch-and-return-empty wrapper is described from the exception class and common defensive code, not from a specific codebase.

## Rerun it yourself

The harness, the fixture generator, the raw per-configuration records and the method note are in the repository, and everything below is first-party and needs no credentials or network. The probe script is https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-keyword-search-query-crash-2026/fts_probe3.py, which regenerates all nine configurations and writes the per-query record; the substring probes are https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-keyword-search-query-crash-2026/sub.py and https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-keyword-search-query-crash-2026/partial_probe.py.

The recorded output is https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-keyword-search-query-crash-2026/raw-records-v3.json (nine configurations, every query and its row count), with https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-keyword-search-query-crash-2026/substring-probes.json and https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-keyword-search-query-crash-2026/partial-substring-probes.json for the two probe sets, and https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-keyword-search-query-crash-2026/method.md for the exact commands. A rerun of the probe script on the write host in a separate interpreter (CPython 3.12.13 / SQLite 3.53.1 per the record, against 3.12.3 / 3.45.1 for the recorded run) reproduced the exception counts, identifier recall, per-query row counts and index sizes exactly. Latency did not reproduce: p50 stayed within 0.02 ms of the recorded values, but the 200-sample p95 ranged from 0.28 to 1.19 ms for trigram|trigram and 0.14 to 0.27 ms for porter|phrase across six runs, against recorded values of 0.247 and 0.119 ms, so the spread may reflect the different Python and SQLite build as well as run-to-run noise. That six-run record is https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-keyword-search-query-crash-2026/rerun-2026-12-07-writer-correction.json.
