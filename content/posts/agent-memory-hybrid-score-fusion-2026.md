---
title: "Two Rankers, One List: Why Your Hybrid Memory Search Ranks the Exact Match Last (2026)"
date: 2026-12-19T12:25:00+00:00
lastmod: 2026-12-19T12:44:07+00:00
description: "A 240-fact SQLite FTS5 fixture with 40 fixed queries: a 0.5*bm25 + 0.5*cos sum left the gold fact outside the top 5 on 40 of 40 queries, while the sign-corrected sum reached hit@5 23 of 40 and RRF at k=60 reached 24 of 40, with the raw ordering inverted on 40 of 40 and the bm25 magnitude moving from -33.08 to -73.09 as the corpus grew from 241 to 100,001 rows."
draft: false
tags:
  - hybrid memory search
  - bm25 sign
  - reciprocal rank fusion
  - sqlite fts5 bm25
  - agent memory retrieval
  - score fusion
  - negative bm25
  - hybrid search rrf
  - memory search ranking
  - fts5 hybrid search
cover:
  image: /images/agent-memory-hybrid-score-fusion-2026-presentation.png
  alt: "Three panels from a 240-fact FTS5 fixture: raw 0.5*bm25+0.5*cos sum ranks the gold fact 22nd to 24th on paraphrase queries and scores hit@5 0 of 40, while the sign-corrected sum and RRF reach 20 of 20 paraphrase top-1 and 23-24 of 40 hit@5; the bm25 magnitude for one unchanged match grows from 33.08 to 73.09 as the corpus grows from 241 to 100,001 facts."
  caption: "Recorded fixture counts: gold rank per arm, hit@5 per arm, and bm25 magnitude across four corpus sizes"
schema: "schema-agent-memory-hybrid-score-fusion-2026"
---

You added a keyword arm to an agent's memory for a reason: the embedding arm keeps missing strings the agent actually remembers — a model version, an environment variable, a ticket id, an error code. The wiring is the shape most hybrid examples use. One query against an FTS5 table returns `bm25(mem_fts)` and one pass over a vector index returns cosine similarity, and a weighted sum merges them:

```python
score = 0.5 * bm25_score + 0.5 * cosine   # the shape, not the fix
```

That line does not blend two rankers. It subtracts one from the other, because the two scores run in opposite directions. FTS5's `bm25()` returns a negative number, and the better the match the more negative it is. Cosine similarity is larger-is-better. Adding half of each means the document that contained `retry_backoff_ms` is penalised by the very term that was added to find it. There is no exception, no warning, no log line; the retriever gets quietly worse after a change that was supposed to make it better, and the merge weight is the only knob anyone thinks to turn.

This article measures that arithmetic on one deterministic fixture and prints the rank of the known-good fact for every query, every arm. The short version: the raw sum never put the gold fact in the top five on any of 40 queries; the same sum with the lexical sign flipped reached hit@5 on 23 of 40, and reciprocal rank fusion at k=60 reached 24 of 40. Changing the weight split does not help. The missing-row idiom everyone writes is the same bug seen from the other side.

## The sign is documented, and it is deliberate

The FTS5 page states the behaviour plainly: "The better the match, the numerically smaller the value returned" ([sqlite.org/fts5.html](https://www.sqlite.org/fts5.html), section 5.1.1). The same section explains why. The conventional BM25 formula is higher-is-better, and SQLite's default sort order is ascending, so appending `ORDER BY bm25(ft)` would return the worst match first. FTS5 multiplies the result by -1 before returning it "ensuring that better matches are assigned numerically lower scores". The page also pins the other inputs: `k1` and `b` are hard-coded at 1.2 and 0.75, and the IDF term carries `N`, the total number of rows in the FTS5 table.

So `bm25()` is not a relevance percentage and not a similarity. It is a negated BM25 score whose magnitude depends on corpus size, document length and term frequency. Cosine similarity over normalised vectors is bounded near [0, 1] and points the other way. A weighted sum over the pair is a subtraction with extra steps.

The claim is specific to FTS5. Keyword arms built on other engines have their own documented sort direction — Postgres `ts_rank`, Lucene's `BM25Similarity` and Elastic's BM25 are not FTS5 — so if you move the keyword arm, re-read that engine's documentation and re-run the sign check below rather than porting this one. This article measures FTS5 3.45.1 only.

## What the fixture is

One SQLite file, standard library only, no model, no network:

- 240 memory facts in 8 topic groups of 30, built from fixed template lists of model versions, environment variables, ticket ids, error codes, file paths and symbol names. Table `mem(id, scope, kind, body)` with an external-content FTS5 index over `body`.
- One 32-dimension vector per fact, shipped deterministically from a seeded generator over per-topic concept vectors plus per-fact noise, L2-normalised. The vector arm is a fixed input, so the table reproduces without an inference call.
- 40 queries fixed before any arm ran: 20 identifier-shaped (model version, env var, ticket id, error code, path, symbol) and 20 paraphrase, each with one recorded gold fact id.
- Candidate set: union of the top-60 lexical rows and the vector arm's top 24. Identifier queries yield 50–80 candidates with 30–60 of them carrying a lexical row; paraphrase queries yield 28–32 candidates with 5–9 lexical rows.

Two design facts matter for reading the numbers. First, the identifier half is deliberately hard: 30 of the 240 facts share the same model tokens, so a lexical query for `gpt-4o-mini-2024-07-18` matches a crowd and every arm scores badly on it. Second, the identifier queries attenuate the gold fact's vector similarity to 0.55 of its model cosine, standing in for the embedding arm's known weakness on literal strings. That attenuation is a stated modelling assumption, not a measurement of any embedder, and the paraphrase half uses the unattenuated cosine — which is why the vector arm looks perfect there by construction. The paraphrase column measures what happens to a *correct* vector ordering when a badly signed lexical term is added to it; it is not an estimate of vector recall.

The run is CPython 3.12.3 with SQLite 3.45.1. The full per-query records, the exact script and the query list are linked at the end.

## The table

Ten arms were run over the same 40 queries. `C_raw_sum` is `0.5*bm25 + 0.5*cos` with a missing lexical row contributing 0.0. `D_sign_corrected` is `0.5*(-bm25) + 0.5*cos`. `E_minmax` min-max normalises each arm over the candidate set before summing, negating lexical first. `F_clamp_missing` is the corrected sum with a missing lexical row set to the worst lexical score present in the candidate set. `G_rrf60` and `G_rrf10` are reciprocal rank fusion over the two candidate orderings. `H` rows repeat the raw sum at 0.7/0.3 and 0.3/0.7.

| Arm | Identifier hit@1 | Identifier hit@5 | Identifier mean rank | Identifier worst | Paraphrase hit@1 | Paraphrase hit@5 | Paraphrase mean rank | Paraphrase worst | All hit@1 | All hit@5 | All mean rank |
|---|---|---|---|---|---|---|---|---|---|---|---|
| A lexical only | 0/20 | 1/20 | 28.50 | 55 | 4/20 | 16/20 | 4.00 | 9 | 4/40 | 17/40 | 16.25 |
| B vector only | 0/20 | 2/20 | 24.10 | 37 | 20/20 | 20/20 | 1.00 | 1 | 20/40 | 22/40 | 12.55 |
| C raw sum 0.5/0.5 | 0/20 | 0/20 | 26.00 | 33 | 0/20 | 0/20 | 23.55 | 24 | 0/40 | 0/40 | 24.77 |
| D sign-corrected | 1/20 | 3/20 | 10.40 | 27 | 20/20 | 20/20 | 1.00 | 1 | 21/40 | 23/40 | 5.70 |
| E min-max | 0/20 | 1/20 | 26.05 | 65 | 12/20 | 20/20 | 1.60 | 4 | 12/40 | 21/40 | 13.82 |
| F clamp missing | 1/20 | 3/20 | 22.65 | 48 | 20/20 | 20/20 | 1.00 | 1 | 21/40 | 23/40 | 11.82 |
| G RRF k=60 | 0/20 | 4/20 | 17.55 | 38 | 20/20 | 20/20 | 1.00 | 1 | 20/40 | 24/40 | 9.28 |
| G RRF k=10 | 0/20 | 2/20 | 25.30 | 49 | 20/20 | 20/20 | 1.00 | 1 | 20/40 | 22/40 | 13.15 |
| H raw 0.7/0.3 | 0/20 | 0/20 | 26.90 | 39 | 0/20 | 0/20 | 23.80 | 28 | 0/40 | 0/40 | 25.35 |
| H raw 0.3/0.7 | 0/20 | 0/20 | 26.40 | 34 | 0/20 | 0/20 | 23.55 | 24 | 0/40 | 0/40 | 24.98 |

Two checks make the inversion non-accidental. Every one of the 40 returned gold rows had a negative `bm25()` value, ranging from -0.84 to -11.37, and in all 40 queries at least one document with no lexical row at all finished ahead of the gold fact under the raw sum. The raw and sign-corrected sums produced identical orderings on 0 of 40 queries, so the sign is not a cosmetic reordering of ties.

The paraphrase rows are the clearest arithmetic, with one qualification that has to travel with them. A paraphrase query contains no literal for FTS5 to match, so the lexical arm on that half is queried with the gold fact's own distinctive tokens — its model prefix and its symbol prefix — which guarantees the gold fact a lexical row. The 22nd–24th result is therefore a demonstration of what a wrongly signed lexical term does to a *correct* vector ordering, not a measurement of paraphrase-query lexical recall: nothing here claims that a real keyword arm would have surfaced these facts from the paraphrase text. Inside that scope the result is clean. There the vector arm puts the gold fact first in 20 of 20 queries, adding the raw lexical term moves it to 22nd–24th out of 28–32 candidates, and the merge is not noisy — it is systematically inverted.

## Every query, not just the average

Averages hide which queries collapse. The table below prints the gold fact's rank for each arm and query, with the candidate count. `L` is lexical only, `V` vector only, `C` raw, `D` sign-corrected, `E` min-max, `F` clamp, `R` RRF k=60.

### Identifier queries

| Query | String | L | V | C | D | E | F | R | Candidates |
|---|---|---|---|---|---|---|---|---|---|
| i1 | `gpt-4o-mini-2024-07-18` | 20 | 10 | 22 | 4 | 10 | 5 | 4 | 51 |
| i2 | `claude-3-5-sonnet-20241022` | 24 | 25 | 23 | 6 | 45 | 26 | 18 | 50 |
| i3 | `qwen2.5-7b-instruct` | 6 | 30 | 29 | 8 | 8 | 21 | 6 | 51 |
| i4 | `llama-3.1-8b-instruct` | 26 | 20 | 23 | 6 | 22 | 15 | 16 | 50 |
| i5 | `SYNC_MAX_LAG_S` | 34 | 35 | 30 | 17 | 35 | 40 | 26 | 63 |
| i6 | `VECTOR_DIM` | 14 | 26 | 24 | 9 | 21 | 29 | 8 | 60 |
| i7 | `RETRY_BACKOFF_MS` | 3 | 27 | 28 | 7 | 7 | 9 | 4 | 57 |
| i8 | `OPS-3140` | 23 | 34 | 31 | 14 | 20 | 35 | 22 | 69 |
| i9 | `BLO-5102` | 47 | 36 | 30 | 22 | 65 | 40 | 38 | 66 |
| i10 | `OPS-2231` | 34 | 31 | 30 | 10 | 26 | 30 | 26 | 68 |
| i11 | `SQLITE_IOERR_WRITE` | 12 | 3 | 23 | 1 | 2 | 1 | 2 | 67 |
| i12 | `SQLITE_BUSY_SNAPSHOT` | 32 | 25 | 27 | 8 | 17 | 14 | 22 | 66 |
| i13 | `FTS5_SYNTAX_ERROR` | 43 | 37 | 33 | 27 | 62 | 48 | 33 | 69 |
| i14 | `~/.local/share/agentmem/index` | 38 | 27 | 27 | 10 | 28 | 30 | 21 | 80 |
| i15 | `/var/lib/agentmem/chroma` | 25 | 5 | 20 | 4 | 9 | 5 | 4 | 75 |
| i16 | `/etc/agent/memory.toml` | 20 | 19 | 23 | 8 | 10 | 11 | 6 | 77 |
| i17 | `bm25_rank` | 48 | 14 | 23 | 7 | 50 | 18 | 16 | 69 |
| i18 | `fuse_scores` | 27 | 26 | 26 | 9 | 19 | 23 | 16 | 66 |
| i19 | `rebuild_index` | 55 | 26 | 25 | 19 | 33 | 33 | 36 | 74 |
| i20 | `prune_stale_facts` | 39 | 26 | 23 | 12 | 32 | 20 | 27 | 67 |

### Paraphrase queries

| Query | String | L | V | C | D | E | F | R | Candidates |
|---|---|---|---|---|---|---|---|---|---|
| p1 | `where do we keep the vectors between …` | 7 | 1 | 24 | 1 | 2 | 1 | 1 | 30 |
| p2 | `which setting stops the sync from ham…` | 4 | 1 | 22 | 1 | 4 | 1 | 1 | 28 |
| p3 | `why did the worker restart after the …` | 7 | 1 | 24 | 1 | 2 | 1 | 1 | 30 |
| p4 | `what rewrote the index file on boot` | 6 | 1 | 24 | 1 | 2 | 1 | 1 | 29 |
| p5 | `how is the model version pinned for s…` | 1 | 1 | 24 | 1 | 1 | 1 | 1 | 29 |
| p6 | `what happens to stored vectors when t…` | 1 | 1 | 24 | 1 | 1 | 1 | 1 | 28 |
| p7 | `how long does a write batch wait befo…` | 1 | 1 | 23 | 1 | 1 | 1 | 1 | 30 |
| p8 | `which incident left the worker report…` | 5 | 1 | 24 | 1 | 4 | 1 | 1 | 29 |
| p9 | `what is the deduplication rule for re…` | 1 | 1 | 24 | 1 | 1 | 1 | 1 | 29 |
| p10 | `how much retrieved context fits in on…` | 3 | 1 | 23 | 1 | 1 | 1 | 1 | 28 |
| p11 | `what breaks when two rows share a ses…` | 5 | 1 | 24 | 1 | 1 | 1 | 1 | 32 |
| p12 | `where is the on-disk location of the …` | 2 | 1 | 24 | 1 | 1 | 1 | 1 | 29 |
| p13 | `which function merges the two ranked …` | 5 | 1 | 23 | 1 | 2 | 1 | 1 | 28 |
| p14 | `why do old facts get pruned from the …` | 2 | 1 | 23 | 1 | 1 | 1 | 1 | 28 |
| p15 | `what is the timeout before a job is c…` | 3 | 1 | 24 | 1 | 1 | 1 | 1 | 29 |
| p16 | `how do we rebuild the index after a s…` | 4 | 1 | 24 | 1 | 2 | 1 | 1 | 28 |
| p17 | `what happens when the embedding size …` | 5 | 1 | 24 | 1 | 1 | 1 | 1 | 29 |
| p18 | `which tokeniser splits identifiers in…` | 9 | 1 | 24 | 1 | 2 | 1 | 1 | 32 |
| p19 | `how does the agent decide a fact is s…` | 5 | 1 | 23 | 1 | 1 | 1 | 1 | 29 |
| p20 | `what did the restart fix in the write…` | 4 | 1 | 22 | 1 | 1 | 1 | 1 | 28 |

Read the identifier half for shape rather than for recall: with 30 facts sharing the model tokens, the lexical arm is weak for everyone, and the corrected sum repairs direction without making the query easy. Read the paraphrase half for the inversion itself — a correct top-1 from the vector arm becomes rank 22 or worse once the raw term is added.

## The weight is not the bug

If the problem were a bad ratio, moving weight off the lexical arm would help. It does not. At 0.7 lexical / 0.3 vector the raw sum scored hit@5 0 of 40. At 0.3 lexical / 0.7 vector it also scored 0 of 40. Mean gold rank moved from 24.77 to 25.35 and 24.98 — noise around the same failure. Only a lexical weight of exactly zero removes the inversion, and that is the same as deleting the arm you added.

The reason a ratio cannot fix it is scale. On the identifier half the returned lexical scores were between 0.84 and 11.37 in magnitude while cosine similarity is at most 1.0, so a "50/50" sum is a 92/8 or 99/1 sum in practice. On the scale fixture below the imbalance is larger still. A weighted sum of two differently scaled scores is not a blend unless something makes the scales comparable first — and the cheapest thing that makes them comparable is often to stop summing the raw values at all.

## Zero means opposite things on the two scales

The missing-row case is usually described as a separate bug: a fact that never contained the literal has no lexical row, the merge treats it as 0.0, and zero beats a strong lexical match. That description is right about the symptom and wrong about the repair, because zero is not intrinsically a bad score.

On the corrected scale, zero *is* the neutral value: `-bm25` is non-negative and larger is better, so an absent row contributing 0.0 is the conservative choice. On the raw scale, zero is the best possible score, so an absent row contributes the strongest value in the set. The bug is not "missing equals zero"; it is that zero means opposite things depending on which sign you are summing.

The obvious alternative — clamp a missing row to the worst lexical score present in the candidate set — was measured and did worse. Across all 40 queries it averaged gold rank 11.82 against 5.70 for the plain corrected sum, and on the identifier half 22.65 against 10.40. Its hit@5 matched the corrected sum at 23 of 40 only because the paraphrase half is identical between the two. The mechanism is worth stating plainly: with the corrected floor at zero, clamping lifts every absent candidate to the score of the weakest genuine match, so documents that never contained the string enter the lexical comparison instead of staying at the bottom. This is a row the fixture produced against the plan's expectation, and it is published as measured.

## Min-max normalisation restores direction, then compresses the arm

Per-arm min-max over the candidate set is the first fix most people reach for, and it does restore direction: on the paraphrase half it reached hit@5 20 of 20. But it compresses the lexical arm into the shape of its own outliers. Its paraphrase hit@1 was 12 of 20 where both the corrected sum and RRF reached 20 of 20, and its worst identifier rank was 65 against 27 for the sign-corrected sum. When one candidate's lexical score is an extreme, every other lexical score is squeezed toward zero after scaling, and the term that was supposed to carry exact matches stops separating them.

That is not an argument that all normalisation fails. Z-score and rank transforms were not run here, and a different normalisation on a different candidate distribution could behave differently. What this arm does establish is narrower and still useful: the commonest normalisation recovered the sign and still lost to simply negating the term, so "we normalised" is not a complete answer.

## RRF beside the normalisation arm

Reciprocal rank fusion discards magnitudes entirely: each arm contributes `1/(k + rank)` per document and the sums are sorted ([Elastic's RRF reference](https://www.elastic.co/docs/reference/elasticsearch/rest-apis/reciprocal-rank-fusion)). At k=60 it scored hit@5 24 of 40, the best hit@5 of any arm, and 4 of 20 on the identifier half against 3 for the corrected sum. It did not win everywhere: hit@1 was 20 of 40 against 21 for the sign-corrected sum, and on the identifier half its mean gold rank was 17.55 against 10.40. At k=10 it was worse overall — 22 of 40 hit@5, mean rank 13.15.

So the honest ordering on this fixture is: the sign-corrected sum is the best single repair for rank quality, RRF is the best for top-5 breadth, and neither dominates. That is a different conclusion from "use RRF", which is the fashionable one. RRF is attractive because it needs no weight at all and cannot be inverted by scale, and it is a reasonable default when the arms are of unknown calibration. On a two-arm store where the lexical scores are already returned by the database, negating the term is one character of arithmetic and measured better on mean rank. The page reports both rows rather than picking the favourable one.

## The quiet drift: one match, four corpus sizes

The sign error is dramatic and fixable. The scale dependence is quiet and survives the fix. FTS5's IDF term carries `N`, the number of rows in the FTS5 table, and the score also depends on the document length against the corpus average. Change the corpus and the same unchanged match gets a different number.

The fixture re-scored one gold fact and one fixed query in independent databases at 241, 1,001, 10,001 and 100,001 facts, three runs at each size. The `bm25()` value for the unchanged match was -33.08, -42.67, -57.55 and -73.09 — a 2.21x change over a 415x corpus increase, identical across runs because the score is a deterministic function of the index. The filler documents are short repeated notes, so the growth rate is a property of this ladder, not a law; but the direction is exactly what the documented IDF term predicts, and it is enough to invalidate a fixed weight.

Concretely: a fusion weight tuned so the lexical arm contributes a certain fraction of the fused score on a 200-fact store contributes a different fraction at 200,000 facts, without any code change, any query change, or any signal that it happened. A hybrid search that behaves in a test suite can drift as the memory fills. The fixture does not measure a production table and makes no latency claim; it measures the arithmetic that a fixed weight assumes is stable.

## Four assertions you can run on your own store in under a minute

These are the checks the fixture's failures reduce to. They assume SQLite FTS5; adapt the first two to your engine's documented sort direction.

1. **The sign of every returned lexical score.** FTS5 will not evaluate `bm25()` inside an aggregate: `SELECT min(bm25(mem_fts)), max(bm25(mem_fts)) FROM mem_fts WHERE mem_fts MATCH ?` raises `unable to use function bm25 in the requested context`, and wrapping it in a subquery fails the same way on 3.45.1. Take the two ends as ordered rows instead — `SELECT bm25(mem_fts) FROM mem_fts WHERE mem_fts MATCH ? ORDER BY bm25(mem_fts) LIMIT 1` for the best match, and the same statement with `ORDER BY bm25(mem_fts) DESC LIMIT 1` for the worst. Both rows should be negative on FTS5, and the better match is the more negative of the two. If your merge code treats higher as better, either negate here or negate at the merge, and write down which one you chose.
2. **Whether an unmatched document can outrank a matched one.** Take the union of the two arms' candidate lists for a literal query, compute the fused score, and assert that the worst-scoring document *with* a lexical row still beats the best-scoring document *without* one. On this fixture that assertion failed on 40 of 40 queries under the raw sum.
3. **The gold rank on a fixed identifier list.** Keep 20 strings your agent actually stores — versions, env vars, ticket ids, error codes — each with the fact id that contains it, and assert hit@5 does not regress. This catches merge changes that averages hide; the per-query table above is what the assertion output should look like.
4. **Whether the weight is calibrated at the store's current size.** Record the `bm25()` magnitude for one fixed query at your current row count, and re-record it after the store grows by an order of magnitude. If the magnitude moved and the weight did not, the fusion's behaviour moved too.

## What to ship, and what this cannot tell you

Two repairs survived measurement: negate the lexical term before summing and keep a neutral zero for absent rows, or fuse by rank with RRF and give up magnitude control. One repair did not: clamping absent rows to the worst present lexical score, which measured worse than the plain corrected sum on both halves. Normalisation is not disqualified, but plain min-max lost to both survivors here.

What the fixture cannot tell you is how much recall you will gain. It is 240 synthetic facts, a fixed 40-query list, shipped vectors rather than an embedder, one SQLite version (3.45.1), no ANN index, no reranker, no generation, and no production store. The identifier half is hard by design. No percentage in this article is a property of agent memory at large, and no product's fusion arithmetic was inspected — the vendor pages in this corpus publish architectures, not weights. The one transferable claim is arithmetic: on FTS5, a raw weighted sum of `bm25()` and cosine is a subtraction, and the exact match pays for it.

The keyword-arm side of the problem — queries that raise or return nothing before ranking even starts — is measured separately in [the FTS5 query-syntax fixture](https://baeseokjae.github.io/posts/agent-memory-keyword-search-query-crash-2026/), whose own limits state that no embedding arm, fusion weight or end-to-end hybrid ranking was measured there. Its triage section defers a low-recall figure to "ranking or fusion weights" only after two other counters are flat; this article is the measurement of that deferred cause. The vector arm's sensitivity to chunk size is measured in [the chunk-granularity fixture](https://baeseokjae.github.io/posts/agent-memory-chunk-granularity-recall-2026/), and the other way two scores stop being comparable — after an encoder swap — in [the embedding-swap fixture](https://baeseokjae.github.io/posts/agent-memory-embedding-swap-recall-2026/); both declare no hybrid leg of their own. For where the fused ordering is consumed rather than produced, see [the context-budget measurement](https://baeseokjae.github.io/posts/agent-memory-retrieval-context-budget-2026/), and for the two-arm design in context, [the architecture guide](https://baeseokjae.github.io/posts/agent-memory-architecture-guide-2026/). What a vendor RRF pipeline reports, and why its published recall does not transfer to your documents, is covered in [the Elastic hybrid-query reading](https://baeseokjae.github.io/posts/persistent-agent-memory-on-elasticsearch-building-0-89-recall/).

## Reproduce it

Everything is deterministic and offline: standard library Python, one SQLite file rebuilt from the script, no model call, no network. The exact script is [run_fusion.py](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-hybrid-score-fusion-2026/run_fusion.py), the fixed 40-query list is [query_set.json](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-hybrid-score-fusion-2026/query_set.json), and the per-query records behind every number above — gold rank, hit flags, candidate counts, gold `bm25` and cosine, top competitor, unmatched-outranks-matched flag — are in [measurements.json](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-hybrid-score-fusion-2026/measurements.json). The aggregates are in [summary.json](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-hybrid-score-fusion-2026/summary.json), and the method note with the arm definitions and the modelling assumptions is [method.md](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-hybrid-score-fusion-2026/method.md). Run `python3 run_fusion.py` in that directory to regenerate all four files; the fixture database is rebuilt deterministically, and the recorded SHA-256 of the 240-fact store is in [fixture_store.sha256](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-hybrid-score-fusion-2026/fixture_store.sha256).
