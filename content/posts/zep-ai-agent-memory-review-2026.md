---
cover:
  alt: 'Zep or Graphiti: product, paper and stale memory checks'
  image: /images/zep-ai-agent-memory-review-2026.png
  relative: false
date: 2026-05-07 18:04:24+00:00
description: 'How the Apache-2.0 Graphiti library, Zep''s managed service and the Zep paper differ: 1.0 breaking changes, what LongMemEval Table 2 reports, and current credit pricing.'
draft: false
schema: schema-zep-ai-agent-memory-review-2026
tags:
- agent memory
- knowledge graph
- AI agents
- Zep AI
- Graphiti
title: 'Zep or Graphiti: product, paper and stale memory checks'
lastmod: 2026-12-23 19:35:00+00:00
---

Graphiti is the open-source temporal knowledge graph framework you install and run yourself; Zep is the managed context layer built on it; and the accuracy figures usually quoted in the same breath come from a 2025 paper written by Zep's own authors, not from a test of the service you would subscribe to today. The official repository is [getzep/graphiti](https://github.com/getzep/graphiti), Apache-2.0, and the paper is [Zep: A Temporal Knowledge Graph Architecture for Agent Memory](https://arxiv.org/abs/2501.13956), arXiv:2501.13956, submitted 2025-01-20 by Rasmussen, Paliychuk, Beauvais, Ryan and Chalef. Nothing below is an independent reproduction: no Zep account was opened, no Graphiti process ran, and no graph database, embedding model or extraction model was exercised to produce this page. Every product number is labelled with who reported it and when it was checked.

> **Revision note — 23 December 2026.** The previous revision of this page (last edited 2026-10-20) predated Graphiti 1.0.1, published 2026-12-17, and the v4 documentation that now names Zep's managed "Context Lake on Konig". The install guidance, the version pin and the paper table were re-checked against primary sources on 2026-12-23; the publication date at the top is unchanged. An earlier version also presented unrelated figures as a Zep-versus-Mem0 win and called the arXiv paper peer-reviewed without evidence. That correction stands, and the current text says what the paper's own table contains.

## Three artifacts that share one search result

A reader searching for "Zep" usually has three different things in view and no clear boundary between them.

The **library** is Graphiti. Zep's documentation describes it as the open-source temporal knowledge graph framework, used to build and query a single Context Graph per subject locally, covering entity and edge extraction, the bi-temporal model, fact invalidation and hybrid retrieval ([Graphiti overview](https://help.getzep.com/graphiti/getting-started/overview)). You supply the graph database, the model provider and the embedding service, and you operate the ingestion pipeline.

The **managed product** is Zep Cloud. The same overview page describes Zep as the unified context layer for enterprise data, deriving temporal graph artifacts with Graphiti and running "a managed Context Lake on Konig, its graph database service", with managed ingestion, retrieval, governance and bring-your-own-cloud deployment. Konig is named once on that page; this article does not describe its internals, because the vendor does not document them there.

The **evidence** is a paper. It is research written by Zep-affiliated authors against a 2025 harness, and it evaluates Zep in that harness. It is not a product comparison you can carry over to either artifact above without re-running it.

Which one you are adopting decides what to read next. If you want to prototype a graph locally with your own Neo4j or FalkorDB instance, you need the library, its Python version floor and its 1.0 API. If you need managed ingestion, retrieval and a deployment contract, you need the service, its credit meter and its compliance posture. Both are legitimate choices; conflating them is what produces bad purchase decisions.

## Graphiti 1.0 changed the install instructions

The library's latest release is v1.0.1, published 2026-12-17T15:35:50Z, with 33,856 stars and 3,514 forks at check time on 2026-12-23 ([repository metadata](https://api.github.com/repos/getzep/graphiti), [release notes](https://api.github.com/repos/getzep/graphiti/releases/latest)). Stars are a popularity proxy, not a quality signal, and both counts move.

Version 1.0 establishes a stable public API under semantic versioning, which means breaking changes to the public API only in a new major release, and the 0.32.x line receives security patches for CVEs only; earlier 0.x releases get no patches. If your notes or a tutorial use 0.x examples, these are the parts that break:

- Python 3.11 or later is required.
- A non-empty `group_id` is required for ingestion and for UUID reads, updates and deletes; list and search calls take a non-empty `group_ids` list. Omitting the group is no longer allowed.
- The client is constructed as `Graphiti(graph_driver=driver)` rather than `Graphiti(uri, user, password)`; you pass in the driver yourself.
- `search(query, group_ids=[GROUP_ID], scope=...)` returns a `SearchResults` object.
- `llm_runtime=` replaces `llm_client=`.
- Communities are built explicitly with `build_communities(group_ids=[...])` after ingestion, instead of `add_episode(update_communities=True)`.
- The library no longer loads `.env` on import.

The release body points to `MIGRATION.md` and a migration prompt, and asks you to review group IDs and plan any database migration yourself. I did not execute that migration, so treat this as a reading of the release notes, not a verified upgrade path — run it on a copy of your graph first.

## What the paper measured

Table 2 of the paper reports LongMemEval_s scores for two answer models, with the paper's own latency and context-length figures measured in its harness ([paper HTML, Table 2](https://arxiv.org/html/2501.13956v1)):

| Method | Answer model | Score | Avg latency | Latency IQR | Avg context tokens |
|---|---|---|---|---|---|
| Full context | gpt-4o-mini | 55.4% | 31.3 s | 8.76 s | 115k |
| Zep | gpt-4o-mini | 63.8% | 3.20 s | 1.31 s | 1.6k |
| Full context | gpt-4o | 60.2% | 28.9 s | 6.01 s | 115k |
| Zep | gpt-4o | 71.2% | 2.58 s | 0.684 s | 1.6k |

On Deep Memory Retrieval the abstract reports 94.8% against 93.4% for the baseline, and "accuracy improvements of up to 18.5%" with a 90% latency reduction against "baseline implementations".

Three limits matter more than the scores. First, the comparison is Zep against full-context baselines using the same answer model — Table 2 contains no Mem0 row, so the frequently repeated "63.8% versus 49.0%, a 15-point win over Mem0" does not come from this table and this article does not assert it. Second, all five authors are Zep-affiliated, the arXiv record lists a single version (v1), and an arXiv posting is not peer review. Third, the harness, prompts, ingestion settings and grading are the authors' own; the numbers describe that setup, not the release you install today or the plan you would buy.

## What the paper does not measure

An end-task score answers "how often was the final answer right". It does not separate the reasons an answer goes wrong. A memory system can return a superseded value because extraction filed the wrong entity, because the store's invalidation rule never closed the old fact, or because the query asked the wrong question at the wrong instant — and a single accuracy number collapses all three into one figure.

That separation is what the [30-case stale-fact fixture with four modelled invalidation policies](/posts/zep-temporal-memory-stale-fact-fixture-2026/) is built for. It runs 30 synthetic cases through four policy models across two query instants and two extraction arms, producing 16 cells and 480 evaluations, and it reports which policy returns a superseded value under which condition. It is a first-party fixture: it models policies and executes neither Zep nor Graphiti, so it supports no claim about either product's runtime behaviour, cost or latency. Read it as a way to phrase the question you should ask a vendor, not as a result about that vendor.

The arithmetic and the table transcription on this page are also re-run by a script you can execute yourself. [verify_page_claims.py](https://github.com/baeseokjae/baeseokjae.github.io/blob/main/research/evidence/zep-ai-agent-memory-review-2026/verify_page_claims.py) reads the [transcribed source values with their retrieval timestamps](https://github.com/baeseokjae/baeseokjae.github.io/blob/main/research/evidence/zep-ai-agent-memory-review-2026/inputs/checked-values-2026-12-23.json), recomputes each derived figure, re-hashes and re-counts the fixture files cited above, and writes its findings to [a recorded run](https://github.com/baeseokjae/baeseokjae.github.io/blob/main/research/evidence/zep-ai-agent-memory-review-2026/verification-run-2026-12-23.json). It makes no network request and starts no Zep or Graphiti process, so what it proves is narrower than it sounds: that this page still states the values recorded on 2026-12-23, not that those values are a fresh measurement of either product.

If you want a comparable protocol for your own system, the write path is the place to start: fixed dataset, a scoring rubric for stale values, flagged contradictions and effective deletes, and the retrieved evidence retained for every answer. Measure ingestion cost and latency alongside answer accuracy, and test cross-tenant retrieval separately — an accuracy score says nothing about whether access controls hold.

## Pricing in the vendor's own unit

Zep's [pricing page](https://www.getzep.com/pricing/) listed the following self-serve plans on 2026-12-23, in USD, billed monthly:

| Plan | Monthly price | Included credits | Additional credits |
|---|---|---|---|
| Flex | $125 | 50,000 | $25 per 10,000 |
| Flex Plus | $375 | 200,000 | $75 per 40,000 |
| Enterprise | Negotiated | Negotiated | Negotiated |

Both plans auto top up when the balance drops below 20%, and unused credits roll over for 30 days on Flex and 60 days on Flex Plus. Annual billing is discounted 17%. There is a free prototyping allowance of 10,000 credits a month with limits applied.

The meter is per episode size, not per token of context: one credit per episode up to 350 bytes, plus one credit for each additional 350 bytes or part of one. Retrieval, storage, threads and users cost zero credits, and webhook invocations, where available, cost one eighth of a credit. A 700-byte episode is therefore two credits — that is arithmetic on the published unit, not a bill. Encoded episode size, operation mix, overage and plan changes all move the real number, so project spend from your own ingestion volume rather than from this table.

## Production questions before adoption

Before committing, get answers to these in writing, because none of them is settled by a benchmark:

- Can a user inspect a stored fact, its source episode and its validity interval, and correct it without deleting the underlying episode?
- What exactly is removed when an episode, user or graph is deleted, and how quickly does retrieval stop returning it?
- How are namespaces and permissions enforced at query time, and what happens if a `group_id` is omitted or wrong?
- How are delayed ingestion, failed extraction and retries surfaced to the application, and what does the API return in the meantime?
- Which model and embedding providers see the data, under what retention terms, and can you pin them?
- Which compliance artefacts come with your plan and deployment: the pricing page lists SOC 2 Type II, HIPAA BAA, BYOK and BYOC for Enterprise, which is a contract-level question rather than a blanket clearance for regulated workloads.

## FAQ

### Is Graphiti the same thing as Zep Cloud?

No. Graphiti is the Apache-2.0 framework you run; Zep Cloud is a managed service that uses Graphiti and adds managed ingestion, retrieval, governance and deployment options such as BYOC. Self-hosting the framework is not a turnkey copy of the managed service.

### Does the paper prove Zep beats Mem0 by 15 points?

No. Table 2 compares Zep with full-context baselines under two answer models and contains no Mem0 row. The 63.8% figure is Zep's score against a 55.4% full-context baseline with gpt-4o-mini; the 49.0% figure is not in that table.

### Does temporal invalidation guarantee the system returns current truth?

No. Bi-temporal records can represent an update, but extraction errors, missed ingestion and queries without an as-of constraint still produce stale answers. The linked fixture exists to show how those causes separate, not to certify any implementation.

### Is this a hands-on, tested rating of Zep?

No. It is a documentation and research review with dated source checks. No product run, no latency measurement and no cost measurement was produced here, and there is no numeric rating.
