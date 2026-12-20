# Method — agent-memory-hybrid-score-fusion-2026

Deterministic, offline. No model, no network, no GPU. Standard library only
(Python 3.12.3, `sqlite3` 3.45.1 — `sqlite3.sqlite_version` printed in
`measurements.json`). Total scratch: 37 MB including the 100,001-row scale
database, under the 64 MiB cap; nothing was hard-linked or cloned from the
working tree.

## Reproduce

    python3 run_fusion.py      # writes measurements.json, summary.json, query_set.json

`run_fusion.py` in this directory is the exact script that produced the records
below. It deletes and rebuilds `store.db` deterministically, so reruns are
byte-comparable.

## Fixture

- 240 facts, 8 topic groups x 30, generated from fixed template lists of model
  versions, environment variables, ticket ids, error codes, paths and symbol
  names. One SQLite file: `mem(id, scope, kind, body)` plus an FTS5 index
  `mem_fts(body, content='mem', content_rowid='id')` rebuilt from content.
- Vectors: 32-dimension, shipped deterministically from a seeded PRNG over a
  per-topic concept vector plus per-fact noise, L2-normalised. `cos` in [0,1].
  No embedding model is called; the vector arm is a fixed input so the table is
  reproducible.
- 40 queries fixed before any arm was run, 20 identifier-shaped
  (model version, env var, ticket id, error code, file path, symbol name) and 20
  paraphrase. Every query has one gold fact id. Identifier queries are sent to
  FTS5 as `"tok" AND "tok" ...` over tokens split from the literal, which is what
  a parser must build; the paraphrase queries use a lexical arm keyed on the
  gold fact's own distinctive tokens (model prefix + symbol prefix) so the arm is
  not empty by construction. That choice guarantees the gold fact a lexical row
  on the paraphrase half, so the paraphrase rows measure the effect of a
  wrongly signed lexical term on a correct vector ordering; they are not a
  measurement of paraphrase-query lexical recall.
- Modelling assumption, stated because it drives the identifier rows: the vector
  arm's similarity for the gold fact on an identifier query is attenuated to
  0.55 of the model cosine, standing in for the embedding arm's known weakness on
  literal strings — the reason the lexical arm was added in the first place. All
  paraphrase rows use the unattenuated cosine.

## Candidate set

Union of the top-60 lexical rows (`ORDER BY bm25(mem_fts)` ascending, i.e. best
first, as the FTS5 docs specify) and the vector arm's top 24. Candidate counts
per query are in `measurements.json` (50–80 for identifier queries, 28–32 for
paraphrase). The 24 is the vector arm's cap, not the paraphrase candidate count:
on the paraphrase half the lexical arm adds 5–9 further rows to that 24.

## Arms

| id | definition |
|---|---|
| A_lexical | `bm25(mem_fts)` as SQLite returns it (negative) |
| B_vector | cosine, higher better |
| C_raw_sum | `0.5*bm25 + 0.5*cos`, missing lexical row = 0.0 |
| D_sign_corrected | `0.5*(-bm25) + 0.5*cos` |
| E_minmax | per-arm min-max over the candidate set, lexical negated first |
| F_clamp_missing | `0.5*(-bm25) + 0.5*cos`, missing row = worst present corrected lexical score |
| G_rrf60 / G_rrf10 | reciprocal rank fusion over the two candidate orderings |
| H_raw_07_03 / H_raw_03_07 | raw sum at 0.7/0.3 and 0.3/0.7 |

Each cell records, per query: gold rank, hit@1, hit@5, candidate count, lexical
row count, the gold fact's `bm25` and cosine, the top competitor's cosine,
whether an unmatched document outranked a matched one, and whether the raw and
sign-corrected sums produced identical orderings.

## Scale arm

The same gold fact and the same one lexical match, re-scored in independent
databases at 241 / 1,001 / 10,001 / 100,001 facts (fillers are short repeated
notes of 1–3 sentences, seeded). Each size is queried 3 times; `bm25` values and
query time are in `measurements.json` under `scale`. The three runs are identical
because the query is a deterministic function of the index.

## What this cannot show

No production store, no real embedding model, no ANN index, no reranker, no
latency claim. The query list is fixed by construction, so no percentage here is
a property of agent memory at large. The identifier half is deliberately hard: 30
of 240 facts share the same model/version tokens, so lexical precision is poor by
design and every arm scores badly on it. Only SQLite 3.45.1 was measured; the
bm25 sign is a documented FTS5 behaviour, not a universal one, and the docs
paragraph quoted in the brief is the basis for that claim.
