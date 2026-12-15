---
title: "Half the Bytes, Different Neighbours: What Quantizing Agent Memory Embeddings Costs"
date: 2026-12-12T00:55:00+00:00
lastmod: 2026-12-12T01:19:00+00:00
description: "A 300-fact, 40-query fixture on three installed embedders: float16 reordered nothing on any encoder, int8 reordered three neighbours on one, and 1-bit binary dropped recall@5 by 4, 3 and 2 queries, which an exact top-20 rerank restored — at 96 or 48 bytes per vector instead of 3,072 or 1,536. Harness and per-query results published."
draft: false
tags:
  - quantizing embedding vectors
  - binary quantization recall
  - int8 embeddings sqlite
  - float16 embedding storage
  - vector memory storage cost
  - hamming distance vector search
  - embedding rerank recovery
  - ollama embed api
  - nomic embed text dimensions
  - sqlite-vec binary vectors
schema: "schema-agent-memory-embedding-quantization-recall-2026"
cover:
  image: "/images/agent-memory-embedding-quantization-recall-2026-presentation.png"
  alt: "Grouped bar chart of recall@5 out of 40 queries for three embedders at four storage precisions. nomic-embed-text scores 36 for float32, int8 and float16, 32 for 1-bit binary and 36 after an exact top-20 rerank; all-minilm scores 40, 40, 40, 37 and 40; snowflake-arctic-embed 33m scores 37, 38, 37, 35 and 37. Bars carry per-arm bytes: 3,072, 768, 1,536 and 96 for the 768-dim model, and 1,536, 384, 768 and 48 for the 384-dim models."
  caption: "recall@5 out of 40 queries by storage arm · 300-fact synthetic fixture, one CPU-only host"
images:
  - "/images/agent-memory-embedding-quantization-recall-2026-presentation.png"
---

A memory store with 300,000 facts and 768-dimension vectors holds about 900 MB of float32 payload before any index. That number is the reason teams reach for [sqlite-vec](https://github.com/asg017/sqlite-vec), which advertises that you can "store and query float, int8, and binary vectors in vec0 virtual tables", or for an int8 BLOB column, or for a float16 migration. Each option cuts the vector payload by 2x, 4x or 32x, and each one rewrites the numbers your retrieval depends on.

The migration is quiet. The row count matches, the spot checks return the expected fact, nothing logs an error. What changes is which of two near-identical facts wins a close comparison — and those close comparisons are the entire reason a memory store exists. This article measures that cost on one machine, with the encoder, the text, the query set and the top-k held fixed, so the only variable is how the vector is stored.

The short version, from the run described below:

- Per-vector **float16 matched float32 exactly** — no target-rank change and no top-1 change on any of the 40 queries, on all three encoders — at half the bytes. **int8 matched float32 on two encoders and reordered three of 40 queries on the third** (`snowflake-arctic-embed:33m`: recall@5 37 to 38, mean rank 2.525 to 2.550) at a quarter of the bytes. On this fixture neither arm changed a single top-1 answer.
- 1-bit sign quantization with Hamming ranking is the only arm with a measurable cost: recall@5 fell from 36 to 32 of 40, 40 to 37 and 37 to 35 on the three encoders, at 96 or 48 bytes per vector.
- Those losses were not only near ties. Most were candidates that float32 already ranked third to fifth, so "binary quantization only breaks coin-flip decisions" is wrong here.
- An exact float32 rerank of the 20 nearest binary candidates restored the float32 recall@5 count on all three encoders, but it requires keeping the float32 vectors: the saving applies to the searchable index, not the whole table.

## What the fixture measures

The fixture is 300 synthetic facts built from 10 components × 10 environments × 3 near-identical variants, for example "In the staging environment the ingest worker is configured with batch size 512" plus two paraphrases. The query set is 40 questions, one per component × environment pair, each with exactly one planted target. Every query competes against 2 near-duplicate facts, 27 same-topic facts and 270 different-topic facts, so the distractor set has three difficulty bands rather than one.

That design sets the ceiling for recall@1. Because three facts carry each planted answer, the best possible recall@1 is about one third: the scorer cannot know which replica the query "meant". All three encoders scored 14/40 at float32, close to that ceiling, so recall@1 and top-1 identity carry little information here and recall@5 is the cell that matters.

Three embedders were already installed and were used as they were: `nomic-embed-text:latest` (768 dims, digest `0a109f42…`), `all-minilm:latest` (384 dims, digest `1b226e28…`) and `snowflake-arctic-embed:33m` (384 dims, digest `e8db0186…`). Embedding went through the local Ollama [`/api/embed`](https://docs.ollama.com/api/embed) endpoint documented as creating "vector embeddings representing the input text" and returning them under `embeddings`; the server was 0.40.21 on loopback, no hosted API and no paid tool.

Four storage arms and one recovery stage:

- **float32** — the baseline. Exact cosine on the full vectors, deterministic full sort.
- **int8** — symmetric per-vector scaling: `q_i = round(v_i / max|v| × 127)`, then cosine on the dequantized `q_i × max|v| / 127`. Query vectors are quantized the same way, because a store that quantizes only the index is not the trade being evaluated.
- **float16** — each component packed and unpacked with IEEE half precision (`struct` format `e`), then exact cosine.
- **1-bit binary** — one sign bit per component, 8 components per byte, ranked by Hamming distance with ties broken by ascending fact id. Query vectors are sign-quantized too.
- **1-bit + rerank** — the same binary candidate generation, then exact float32 cosine over the 20 nearest candidates; everything beyond rank 20 keeps its Hamming order.

Determinism was checked before any arm was trusted: one fact text was embedded three times per encoder, and the three vectors were byte-identical with a maximum absolute component difference of 0.0 and unit norms. The total run took 363.33 s, of which `nomic-embed-text` alone took 235.41 s on this CPU-only host, so the timings are indicative and not a serving benchmark.

## What the bytes actually are

Byte counts are the point of the exercise, so they should be stated in the same units the storage engine uses. In SQLite, the [REAL storage class](https://www.sqlite.org/datatype3.html) is "a floating point value, stored as an 8-byte IEEE floating point number", while a BLOB is "a blob of data, stored exactly as it was input". A packed float32 or int8 vector therefore belongs in a BLOB, not a REAL column; the 4-bytes-per-component figure below is the vector payload convention that sqlite-vec and most stores use, not SQLite's native REAL width.

| Arm | Bits per component | 768-dim vector | 300 facts at 768 dims | 384-dim vector | 300 facts at 384 dims |
|---|---|---|---|---|---|
| float32 | 32 | 3,072 B | 921,600 B | 1,536 B | 460,800 B |
| float16 | 16 | 1,536 B | 460,800 B | 768 B | 230,400 B |
| int8 | 8 | 768 B | 230,400 B | 384 B | 115,200 B |
| 1-bit | 1 | 96 B | 28,800 B | 48 B | 14,400 B |

The 768-dim float32 vector is the 3 KB per fact from the storage estimate above; multiplying per-vector payload by fact count is the whole arithmetic, and at 300,000 facts the same multiplication gives roughly 922 MB for float32, 230 MB for int8 and 29 MB for binary. Those are payload figures on 300 vectors scaled up, not a disk benchmark, and they exclude index structures, row overhead and the original text.

## The measured matrix

Ranking quality per encoder and arm. "Rank changed" counts queries whose target rank differs from the float32 rank in either direction; "top-1 changed" counts queries whose winning fact id differs from the float32 winner. Both are out of 40.

| Encoder | Arm | R@1 | R@5 | Mean rank | Rank changed | Top-1 changed | Bytes/vector |
|---|---|---|---|---|---|---|---|
| nomic-embed-text (768) | float32 | 14 | 36 | 3.050 | — | — | 3,072 |
| nomic-embed-text (768) | int8 | 14 | 36 | 3.050 | 0 | 0 | 768 |
| nomic-embed-text (768) | float16 | 14 | 36 | 3.050 | 0 | 0 | 1,536 |
| nomic-embed-text (768) | 1-bit | 14 | 32 | 3.450 | 13 (9 worse, 4 better) | 0 | 96 |
| nomic-embed-text (768) | 1-bit + rerank | 14 | 36 | 3.050 | 0 | 0 | 96 |
| all-minilm (384) | float32 | 14 | 40 | 2.075 | — | — | 1,536 |
| all-minilm (384) | int8 | 14 | 40 | 2.075 | 0 | 0 | 384 |
| all-minilm (384) | float16 | 14 | 40 | 2.075 | 0 | 0 | 768 |
| all-minilm (384) | 1-bit | 11 | 37 | 2.675 | 16 (14 worse, 2 better) | 10 | 48 |
| all-minilm (384) | 1-bit + rerank | 14 | 40 | 2.075 | 0 | 0 | 48 |
| snowflake-arctic-embed:33m (384) | float32 | 14 | 37 | 2.525 | — | — | 1,536 |
| snowflake-arctic-embed:33m (384) | int8 | 14 | 38 | 2.550 | 3 (2 worse, 1 better) | 0 | 384 |
| snowflake-arctic-embed:33m (384) | float16 | 14 | 37 | 2.525 | 0 | 0 | 768 |
| snowflake-arctic-embed:33m (384) | 1-bit | 11 | 35 | 3.825 | 17 (16 worse, 1 better) | 10 | 48 |
| snowflake-arctic-embed:33m (384) | 1-bit + rerank | 14 | 37 | 2.975 | 1 (worse) | 0 | 48 |

The rows that matter for a migration decision are the int8 and float16 ones, because those are the two options that keep a continuous score. On `nomic-embed-text` and `all-minilm`, int8 changed nothing: not the target rank, not the winner, not the mean. On `snowflake-arctic-embed:33m`, three queries moved — two targets slipped from rank 3 to rank 4 and one climbed from 6 to 5 — which raised recall@5 from 37 to 38 and shifted the mean rank from 2.525 to 2.550. A quarter of the bytes, three reordered neighbours out of 40, net recall unchanged.

That is a null result, and it deserves to be reported as one rather than dressed up. Four explanations are consistent with it, and only one is about the encoders being robust. The facts are short, single-sentence, template-like strings, which makes them easy to separate; each int8 vector still keeps 8 bits per component with a per-vector scale, so the quantization error is small relative to the score gaps this fixture produces; both the store and the query were quantized consistently, which removes a common mismatch; and 40 queries is a coarse instrument. None of that transfers automatically to long, mixed prose with hundreds of thousands of facts, where the gap between the right fact and its neighbours narrows. The honest claim is "no measured ranking cost on this fixture", not "int8 is free".

## Where binary changes the neighbours

The 1-bit arm is the one that costs recall, and the cost is larger than a rounding story would predict. Nine queries lost recall@5 outright. The table lists each one with the target's float32 rank and the float32 cosine margin (target score minus best non-target score) so the reader can see whether the miss was a coin flip or a comfortable answer.

| Encoder | Query | Target | Float32 rank | Float32 margin | 1-bit rank |
|---|---|---|---|---|---|
| nomic-embed-text | Q01 | F101 | 5 | −0.0386 | 6 |
| nomic-embed-text | Q04 | F110 | 3 | −0.0480 | 12 |
| nomic-embed-text | Q05 | F211 | 5 | −0.0633 | 11 |
| nomic-embed-text | Q20 | F250 | 3 | −0.0382 | 8 |
| all-minilm | Q25 | F161 | 5 | −0.0261 | 9 |
| all-minilm | Q30 | F072 | 4 | −0.0330 | 9 |
| all-minilm | Q37 | F191 | 1 | +0.0100 | 7 |
| snowflake-arctic-embed:33m | Q29 | F271 | 3 | −0.0196 | 8 |
| snowflake-arctic-embed:33m | Q32 | F280 | 3 | −0.0162 | 7 |

Only one of the nine was a top-1 decision at float32: `all-minilm` Q37, where the target led by 0.010 and fell to rank 7. The other eight were candidates float32 had already placed third to fifth, behind a better-scoring neighbour, and binary pushed them out of the top 5 entirely. The worst case in the run was `snowflake-arctic-embed:33m` Q37, where the target sat at float32 rank 6 and fell to rank 24, outside any reasonable candidate pool.

Top-1 identity moved on 10 of 40 queries for `all-minilm` and 10 of 40 for `snowflake-arctic-embed:33m`, and on none for `nomic-embed-text`, whose target ranks moved without the winner changing. Across the 20 queries whose winner changed, the winner's float32 margin over the target ran from −0.022 to +0.033 (equivalently, the target trailed the winner by up to 0.033 and led it by up to 0.022), and 7 of the 20 were exact 0.000 ties between a fact and one of its near-identical replicas. So the top-1 changes are genuinely close calls — but the recall@5 losses are not, and a post-migration check that only inspects confident answers would miss most of the damage.

The Hamming ranking explains part of the shape. Sign quantization throws away magnitude, many candidates land on the same distance, and the tie-break used here is the fact id. A production binary index will have its own tie-break, so the exact ranks in this table are a property of this implementation as much as of the precision. What transfers is the direction and the size: two to four queries out of 40 lost recall@5, with misses reaching rank 9 and rank 24.

## An exact rerank gets the count back, not the free lunch

Re-scoring the 20 nearest binary candidates with full float32 cosine restored the float32 recall@5 count on all three encoders — 36, 40 and 37 of 40 — and restored recall@1 to 14. On `nomic-embed-text` and `all-minilm` the reranked ordering matched float32 on every query, including the mean rank. On `snowflake-arctic-embed:33m` one query did not recover: Q37's target was at binary rank 24, outside the 20-candidate pool, so the rerank could not see it and the mean rank settled at 2.975 against float32's 2.525.

Two operational consequences follow, and they are the reason this section is not a happy ending.

First, the rerank needs the full-precision vectors. A 96-byte or 48-byte index is a candidate generator, not a replacement store; if you delete the float32 column to save space, you have deleted the data the rerank scores. The byte saving applies to the searchable index, and the total table keeps both representations.

Second, candidate pool size is a recall parameter. A 20-candidate pool recovered both `snowflake-arctic-embed:33m` recall@5 misses and could not recover Q37, whose target had fallen to binary rank 24. If your fact distribution produces deeper Hamming tails than this fixture, the pool has to be sized against a measured tail, not against a rule of thumb.

## The decision rule

In the order I would try them, given this evidence:

**Keep float32 when the store is small or the recall budget is tight.** At a few tens of thousands of vectors the payload is not the constraint, and the only arm with a measured ranking cost is also the only arm that needs a rerank to recover it. The other levers in this cluster are worth checking first: [cutting vector width](/posts/agent-memory-embedding-dimensions-recall-curve-2026/) changes what the encoder computed, and [swapping the encoder](/posts/agent-memory-embedding-swap-recall-2026/) changes the geometry entirely, while quantization only changes the last few bits of the same vector.

**Use int8 if the bytes are the problem, and verify it on your own distribution.** Here it was free in ranking terms at a quarter of the payload, on three encoders, with both sides quantized. Re-run the same query set before and after the migration on a sample of your real facts and count target-rank changes, not just recall@5; the failure mode is a reordering you will not notice from aggregate recall.

**Use binary only behind an exact rerank.** As a standalone scorer it lost recall@5 on every encoder tested. As a candidate generator in front of a float32 rescore it recovered the counts at 96 or 48 bytes per vector of index. Size the candidate pool from a measured tail, and keep the full vectors.

Whichever path you take, measure per encoder. The three models here did not fail by the same amount: one lost no top-1 answers to binary, the other two lost ten each, and int8 was a no-op on two encoders and a three-query shuffle on the third. A quantization result for one embedding model is not a prior for another.

Once the neighbour set is stable, the next cost is prompt budget: how many of these facts you can afford to put in context is a separate measurement in [what top-k costs in tokens](/posts/agent-memory-retrieval-context-budget-2026/), and the truncation failure that can masquerade as precision loss is covered in [the context ceiling experiment](/posts/local-embedding-context-ceiling-2026/). For the overall layout of a memory system, the [architecture guide](/posts/agent-memory-architecture-guide-2026/) is the hub.

## Reproduce it

Everything below ran on one host against a loopback Ollama, with no hosted API and no paid tooling. The harness rebuilds the fixture from its fixed fact tables — 10 components × 10 environments, plus two paraphrase replicas per fact — and re-embeds it; seed 20261212 is recorded in the output as run metadata rather than driving a sample, and the per-query record is the raw output of the run.

- [harness.py](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-embedding-quantization-recall-2026/harness.py) — fixture generator, `/api/embed` client, the three quantizers and the Hamming/rerank scorer
- [results.json](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-embedding-quantization-recall-2026/results.json) — per encoder and arm: every query's target rank, target score, best distractor and score, margin, byte counts and determinism probe
- [runtime_probe.json](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-embedding-quantization-recall-2026/runtime_probe.json) — the installed model digests, widths and Ollama version captured after the run

The environment, so the scope is checkable: Ollama 0.40.21 on a CPU-only Linux host, `nomic-embed-text:latest` digest `0a109f422b47e3a30ba2b10eca18548e944e8a23073ee3f3e947efcf3c45e59f` (137M parameters, F16, 768 dims), `all-minilm:latest` digest `1b226e2802dbb772b5fc32a58f103ca1804ef7501331012de126ab22f67475ef` (23M, F16, 384 dims) and `snowflake-arctic-embed:33m` digest `e8db018629b498a0a1a2eadbe8ab29477c1d7c4b6ba8ff2a69b0a6ed193713be` (33M, F16, 384 dims). The [nomic-embed-text-v1.5 model card](https://huggingface.co/nomic-ai/nomic-embed-text-v1.5) lists the 768-dimension default and the shorter matryoshka widths. The harness embedded raw text for all three encoders, so no task prefix was applied to any of them; any prefix-related effect is outside this measurement, and the arm-to-arm comparison is unaffected because every arm saw identical text. The float32 vectors themselves were not persisted; because three repeats of one text returned byte-identical output and the fixture is rebuilt from fixed tables, rerunning the harness on the same model digests regenerates the same vectors.

## Limits

- One CPU-only host, one run, 300 facts and 40 queries. A controlled editorial experiment, not an MTEB-style benchmark and not a vendor evaluation.
- Template-generated, single-sentence facts are easier to separate than real notes, so absolute recall is optimistic and the int8/float16 null result is the most likely thing to change on real prose.
- Recall@1 is capped near one third by the three-replica design, so it is reported but not interpreted; recall@5 and mean target rank carry the comparison.
- Query vectors were quantized along with stored vectors in the int8, float16 and binary arms. A store that keeps queries at float32 would see a smaller perturbation, and this run did not measure that variant.
- The binary arm's exact ranks depend on the fact-id tie-break used for equal Hamming distances; the direction and size of the loss are the transferable part.
- 300,000-fact and megabyte figures are arithmetic on 300 measured vectors, not a disk benchmark, and exclude index overhead, row storage and the original text.
- No product-scale store, no ANN index and no GPU serving were measured. The 363 s total embedding time is a property of this host, not a latency claim.

The takeaway I would act on: cut precision only after you have re-run your own query set against your own facts, count rank changes rather than aggregate recall, and treat binary as a candidate generator that needs the float32 vectors behind it — not as a smaller store.
