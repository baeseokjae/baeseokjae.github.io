# Method: FTS5 query-construction probe (agent-memory-keyword-search-query-crash-2026)

Run 2026-12-07 in $TMPDIR, stdlib `sqlite3` only (CPython 3.12.3, SQLite 3.45.1).

## Fixture
- 300 memory facts from 10 templates: product identifiers (GPT-4o, CI/CD, C++, pgvector 0.7.4,
  OLLAMA_KV_CACHE_TYPE=q8_0, num_ctx, GPT-4.1, Node.js, s3://bucket, claude-3.5-sonnet), snake_case
  settings, file paths, Korean and accented French sentences about code and configuration.
- 60 queries: 20 identifier-shaped (each with a recorded target rowid) + 40 conversational.
- One FTS5 table per configuration: `tokenize='unicode61' | 'porter' | 'trigram'`.

## Builders
1. raw - query interpolated into `WHERE mem MATCH ?` unchanged.
2. phrase - `'"' + q.replace('"','""') + '"'` (whole string as one phrase).
3. trigram - same phrase builder on the trigram-tokenized table.

## Measurements
OperationalError count out of 60; recall@5 against the target rowid; on-disk index bytes via
`os.path.getsize`; p50/p95 latency over 200 repetitions of the first 20 queries, in-process, warm cache.
Two extra probe sets: 12 punctuation-dropped identifiers (gpt4o, cicd, nodejs, s3bucket, claude3.5,
retrybackoff, ollama_kv_cache, pgvector0.7.4, q8_0, 4o pricing, config.yaml, fts.py) and 7
partial-substring queries (gpt-4, ci/, 0.7.4, q8_0, retrieval/fts, cafe et la m, 모델 캐시)
under unicode61 vs trigram.

## Rerun
```
python3 fts_probe3.py   # writes raw-records-v3.json (9 configs x 60 queries)
python3 sub.py          # writes substring-probes.json
python3 partial_probe.py # writes partial-substring-probes.json
```

## Not measured
Embedding arm, hybrid fusion, deployed wrappers, production memory corpora, concurrent writers,
latency under load. See the `limitations` array in `research/agent-memory-keyword-search-query-crash-2026.json`.
