---
title: "Agent Memory Restore Drill: Can You Rebuild the Store and Keep Recall? (2026)"
date: 2026-12-03T05:30:00+00:00
lastmod: 2026-12-03T05:37:00+00:00
tags:
  - agent memory restore drill
  - vector index rebuild
  - agent memory backup
  - embedding dimension mismatch
  - namespace scoping vector search
  - silent recall loss
  - ollama embeddings
  - sqlite-vec restore
  - pgvector reindex
  - memory migration agent
  - recall at 3 evaluation
  - restore drill checklist
description: "A runnable restore drill for agent memory: 20 facts, 2 namespaces, 10 probes on local Ollama. Text-only imports return nothing without an error, and a missing namespace column keeps recall@3 but breaks top-1 in 6 of 10 probes."
draft: false
cover:
  image: "/images/agent-memory-restore-drill-2026.png"
  alt: "Horizontal bar chart of six rebuild paths for a 20-fact, 2-namespace memory store. Each row shows recall@3 in blue and top-1 in orange: baseline and the re-embed control both score 10/10 and 10/10; the text-only import without re-embedding scores 0/10 and 0/10 with no error; inserting the other model into the 768-dim table raises ValueError on both metrics; rebuilding at 384 dimensions scores 10/10 and 10/10; dropping the namespace column keeps recall@3 at 10/10 but top-1 falls to 4/10."
  relative: false
schema: "schema-agent-memory-restore-drill-2026"
---

A rebuild that completes is not a restore. Every row count can match, the service can start, the agent can answer — and recall can still be gone, because the thing you backed up was text, while the thing queries hit was vectors plus the metadata that scopes them.

This article is a drill you can run in about a minute on a laptop, and the numbers from running it. It uses a 20-fact store with two namespaces, 10 probes with known correct answers, and a local Ollama runtime, so the whole comparison is exact-scan cosine and nothing is hidden behind an approximate index. The result is not uniform: rebuilding with the wrong embedding model fails loudly, while dropping the namespace column silently returns the other tenant's answer first.

## What a restore actually has to rebuild

A vector memory is three layers pretending to be one: the source text, the vectors, and the metadata that scopes a query. [The agent memory architecture guide](/posts/agent-memory-architecture-guide-2026/) compares how Mem0, Zep, Letta and LangGraph Store split those layers. For a restore, the split matters because each layer is exported differently. sqlite-vec keeps vectors in `vec0` virtual tables and separates [metadata, auxiliary and partition-key columns](https://raw.githubusercontent.com/asg017/sqlite-vec/main/README.md) from the vector payload itself. pgvector keeps vectors in typed columns — [`vector` up to 2,000 dimensions, `halfvec` up to 4,000](https://raw.githubusercontent.com/pgvector/pgvector/master/README.md) — and builds HNSW or IVFFlat indexes over those rows. Neither README defines an export format, and neither promises anything about recall after a reload.

So a backup has to carry, at minimum:

1. the source text, so vectors can be regenerated at all;
2. the vectors, or the exact model tag, digest and width needed to regenerate a compatible space;
3. the metadata that scopes every query — namespace, tenant, user, validity window.

Graph-shaped memory makes the same distinction in its own language. Graphiti describes episodes as ["the raw data as ingested — the ground truth stream"](https://raw.githubusercontent.com/getzep/graphiti/main/README.md) and treats entities and facts as derived records with temporal validity, so the raw layer is the part that has to survive. If your export is a list of facts with no episodes, a re-extraction may produce a different graph even from identical inputs.

## Why width is a schema event, not a formatting detail

Embedding width is a property of the model, not of your pipeline. The [nomic-embed-text-v1.5 card](https://huggingface.co/nomic-ai/nomic-embed-text-v1.5/raw/main/README.md) lists 768 dimensions at 8,192 sequence length, with 512/256/128/64-dimension rows produced by Matryoshka truncation of the same model. The [Snowflake Arctic Embed family table](https://huggingface.co/Snowflake/snowflake-arctic-embed-xs/raw/main/README.md) lists the 33M-parameter `-s` model at 384 dimensions and the 110M `-m` model at 768. The same model can also emit different widths on request: Ollama's [`POST /api/embed`](https://raw.githubusercontent.com/ollama/ollama/main/docs/api.md) documents a `dimensions` parameter, and on the 0.20.3 runtime used here `nomic-embed-text` returned 768 floats by default and 384 with `dimensions: 384` for the same input. The [embedding-swap harness](/posts/agent-memory-embedding-swap-recall-2026/) measures the other half of that problem: a same-width model swap keeps the table valid but changes which neighbours come back.

That means a rebuild which changes the model, or the `dimensions` value, cannot be inserted into an existing fixed-width table without a schema change or a truncation step. In the drill, the insert is rejected with a plain width check:

```
ValueError: dimension mismatch: table is 768-dim, record a01 provides 384 floats
```

Loud, specific, easy to fix. Keep that error in mind, because the next failure produces no message at all.

## The drill: 20 facts, 2 namespaces, 10 probes

Everything below is measured, not modelled. The fixture, the store, the drill script and the raw request/response traces are published next to this article.

The fixture holds 20 short fact statements in two namespaces, `alpha` and `beta`. Five subjects — deploy freeze date, on-call owner, staging region, release train day, escalation channel — appear in both namespaces with different values, so a namespace-blind store has a wrong-but-similar twin to return. Ten probes ask for one fact each and record the expected id; six of them target those shared subjects. Scoring is recall@3 (the correct id appears anywhere in the top 3) plus top-1 correctness, which is what a pipeline returning a single answer actually uses.

Runtime: Ollama 0.20.3, CPU only, exact brute-force cosine over stored vectors — no HNSW, no IVF, no approximation to confuse the comparison. Models were `nomic-embed-text:latest` (digest `0a109f422b47`, 768 dims) and `snowflake-arctic-embed:33m` (digest `e8db018629b4`, 384 dims). The whole run took 18.7 seconds of wall time, including eight `POST /api/embed` requests (three document batches and five query batches).

```
cd research/evidence/agent-memory-restore-drill-2026/drill
python3 drill.py
```

- [`store.py`](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-restore-drill-2026/drill/store.py) — embed, persist `{id, namespace, text, model, model_id, dim, vector}`, exact cosine search
- [`drill.py`](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-restore-drill-2026/drill/drill.py) — six scenarios against one fixture
- [`fixture.json`](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-restore-drill-2026/drill/fixture.json) — the 20 facts and 10 probes with expected ids
- [`results.json`](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-restore-drill-2026/drill/results.json) — per-probe ranks, error strings, timings, model digests
- [`raw/b1-crossmodel-embed.jsonl`](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-restore-drill-2026/drill/raw/b1-crossmodel-embed.jsonl) — the wire request and response from the failing cross-model batch
- [`generate_cover.py`](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-restore-drill-2026/drill/generate_cover.py) — the script that turns results.json into the chart above

## Baseline and the control that should work

The baseline store embeds all 20 facts with `nomic-embed-text` and filters probes by namespace: 10/10 recall@3, 10/10 top-1.

The control is the restore path people describe when they say "we only need the text". Export `{id, namespace, text}`, drop the vectors, re-embed with the same model tag, rebuild the table at the observed width. Result: 10/10 recall@3 and 10/10 top-1 — identical to baseline, because the same model on the same text produces the same vectors and cosine ranking is deterministic.

That control matters for expectations. Re-embedding is not the risk. Skipping it, half-doing it, or losing the scoping column is. The write path that filled the store is a separate failure surface — whether facts arrive, update and delete correctly is measured in [the write-path reliability protocol](/posts/agent-memory-write-path-reliability-2026/), which reports no vendor numbers of its own.

## Scenario A: text-only import, no re-embed

Import the exported rows into a store whose vector column stays empty. This is what a naive `INSERT` from a CSV or JSON dump does when the importer maps only the columns it knows about.

Twenty rows landed. Zero had vectors. No exception was raised. Queries returned an empty candidate list, which scores 0/10 recall@3 and 0/10 top-1.

The failure signature is the part worth memorising: a successful import, a correct row count, and an empty retrieval set. A store that instead rejects null vectors turns this into a loud error at import time, which is the better design — but many pipelines log the import as complete and surface the problem later as "the assistant stopped citing anything". If your restore script reports `imported: 20` and nothing else, this scenario is invisible to it.

## Scenario B: the other model, and two very different outcomes

Re-embed both corpora with `snowflake-arctic-embed:33m` (384 dims) and try to insert into the existing 768-dim table. The width check rejects the first row: `dimension mismatch: table is 768-dim, record a01 provides 384 floats`. Nothing is queried, so nothing is silently wrong — the loud half of the failure.

Then rebuild the table at 384 dimensions and query with the same model. Recall@3 stayed at 10/10 and top-1 at 10/10. On this fixture the other model reconstructed the rankings completely, which is a useful counterweight to the assumption that a model change automatically destroys retrieval: at 20 clearly-worded facts, both models put the right record first.

So the model change is not what hurts. What hurts is leaving the storage contract half-migrated — a 384-dim encoder pointed at a 768-dim table. And a 10/10 here is evidence about this fixture, not a promise for your corpus: a larger store with near-duplicate facts and domain jargon is where embedding spaces actually diverge.

## Scenario C: namespace dropped, recall looks fine, answers are wrong

Re-embed correctly with the same model, but export without the `namespace` field. This is the most common real-world variant: the text and the ids survive a migration, the tenant scoping does not, because it lived in a metadata column nobody thought of as content.

Recall@3: 10/10. The correct record was still inside the top three for every probe. Top-1: 4/10. Six of ten first answers came from the other namespace.

The probe-level ranks make the mechanism explicit. Asking "When does the Atlas deploy freeze begin?" in `alpha` returns `b01` (the beta date, 2026-09-15) first and `a01` (the alpha date, 2026-03-02) second. p01 and p02 carry identical question text, so this is not a wording tie: for the same query the beta fact scored higher, in both namespaces. Three of the six shared-subject probes (p01, p03, p05) returned the wrong namespace at rank 1, all of them alpha probes. "How long are chat transcripts retained before deletion?" behaves the same way: the beta 30-day fact outranks the alpha 90-day fact.

A recall@3 dashboard would have reported a healthy restore. The agent would have answered three of the six shared-subject questions — and six of ten probes overall — with another team's value, confidently, with a citation. This is the silent-recall signature that makes restore drills worth running: retrieval quality metrics computed over the full store hide a scoping regression that is total from the caller's point of view.

## Scenario D: what this runtime cannot test

Digest drift under an unchanged tag is a real failure mode — a re-pulled `:latest` can point at different weights. This runtime holds exactly one digest per tag (`nomic-embed-text:latest = 0a109f422b47`), so no second digest was available and the scenario is reported as not testable rather than simulated. If you need it covered, pull the old and new digests side by side and run the same probe set against each.

## Loud failures, silent losses, and what each one costs

| Rebuild path | Observed behaviour | Recall@3 | Top-1 | Detectable by row count? |
| --- | --- | --- | --- | --- |
| Same model, re-embedded from text | identical rankings | 10/10 | 10/10 | — |
| Text imported, no re-embed | 20 rows, 0 vectors, no error | 0/10 | 0/10 | No |
| Other model into 768-dim table | `ValueError: dimension mismatch` | error | error | Yes (crashes) |
| Other model, table rebuilt at 384 | correct rankings on this fixture | 10/10 | 10/10 | — |
| Same model, namespace dropped | right record in top 3, wrong tenant first | 10/10 | 4/10 | No |

Two of the three failure rows are invisible to every check except a query-level one. That is the argument for a drill rather than a backup-size assertion.

## Retrieval defaults can change under you without a rebuild

Restores are not the only path to quiet degradation. Mem0's [v2-to-v3 migration guide](https://docs.mem0.ai/migration/oss-v2-to-v3.md) lists changed defaults that map almost one-to-one onto this failure: `top_k` from 100 to 20, `threshold` from `None` to `0.1`, `rerank` from `True` to `False`, and entity IDs moving from top-level kwargs into a `filters` dict. The guide's own remedy is to pass the old values explicitly "to restore" previous behaviour. A version bump alone can therefore cut the candidate pool by 80% and start dropping low-scoring but correct records — again with no error.

Portability is a defined migration path, not a file copy. Mem0's [OSS-to-Platform guide](https://docs.mem0.ai/migration/oss-to-platform.md) ships a one-command import only when the source store is hosted Qdrant, and states that local Qdrant, pgvector and other stores need a custom script. Filtering also interacts with indexing: pgvector [documents](https://raw.githubusercontent.com/pgvector/pgvector/master/README.md) that with approximate indexes the filter is applied after the index scan, so a selective namespace with default `hnsw.ef_search` of 40 may match only about 4 rows on average unless iterative scans are enabled. Losing the namespace column is worse than a selective filter, but both change what comes back first.

## A restore-drill checklist

1. **Export text, ids and scoping metadata together.** Namespace, tenant, user and validity window belong in the dump, not in application config. Scenario C is what happens when they are left behind.
2. **Export the vector provenance, not just the vectors.** Model tag, model digest and dimension per record. A tag alone is not an identity.
3. **Assert the width after import.** Count rows, count non-null vectors, and compare the observed dimension against the schema. `imported: 20` alone passes scenario A.
4. **Re-embed with the same digest, then diff.** Re-embedding from text reproduces baseline exactly when model and width match — so any difference is a real signal, not noise.
5. **Score at least one query-level metric, both ways.** Recall@k (is the right record anywhere in the list) and top-1 (is it the answer). Scenario C passes the first and fails the second.
6. **Include namespace-discriminating probes.** Probes whose twin exists in another namespace are the only ones that detect a dropped scoping column.
7. **Record the run.** Fixture, script, per-probe ranks and error strings, so the next rebuild is comparable to this one.

## Limits of this drill

The fixture is 10 probes across 20 facts on one CPU runtime with exact scan; differences of one or two probes would be noise, which is why the two headline gaps here are 10/10 versus 0/10 and 10/10 versus 4/10. Approximate indexes, hybrid search, reranking and production-scale corpora are out of scope — a pgvector namespace regression with HNSW would need its own measurement, not an inference from this one. The 384-dim rebuild scoring 10/10 says the fixture is easy for both models, not that model swaps are safe in general. Scenario D was not testable on this runtime. Nothing here reports vendor recall or latency.

What it does establish is narrower and more useful: for a store this shape, the rebuild paths that lose data are the ones that complete without an error, and a namespace column is the single field whose absence survives every row-count check while changing most of the answers.

Rebuild the store, then ask it the ten questions you already know the answers to. If the first answer comes from the other workspace, the restore is not done.
