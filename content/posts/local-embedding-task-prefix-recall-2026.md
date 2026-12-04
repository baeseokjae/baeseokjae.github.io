---
title: "Local Embedding Task Prefixes: What search_document Changes in Agent Memory"
date: 2026-12-03T07:20:00+00:00
lastmod: 2026-12-03T07:46:00+00:00
description: "At 60 facts with one query prefix held constant, adding nomic's search_document prefix to documents scored 28/30 recall@5 against 30/30 and moved the mean true-vs-distractor gap from 0.00972 to 0.00891. Fixture and script published."
draft: false
tags:
  - local embedding task prefix
  - search_document prefix
  - search_query prefix
  - ollama embed api
  - agent memory retrieval
  - nomic embed text
  - recall at 5 measurement
  - cosine similarity threshold
  - local rag fixture
  - embedding evaluation
cover:
  image: /images/local-embedding-task-prefix-recall-2026-presentation.png
  alt: "Two-panel chart of a 60-fact Ollama fixture. Recall@5 is 30/30 with unprefixed documents and 28/30 with search_document added. The mean true-vs-distractor cosine gap falls from 0.00972 to 0.00891. Both rows send one search_query: prefix on the query; probes share entity tokens with documents."
  caption: "Recall@5 and mean true-vs-distractor gap by prefix condition · nomic-embed-text, 60 facts, single run 2026-12-03"
schema: "schema-local-embedding-task-prefix-recall-2026"
---

A local embedding call is a quiet operation. You send text to Ollama's `/api/embed`, you get back a unit-length vector of the expected width, and the request finishes in milliseconds. Nothing in the response says which task instruction the model saw. If your query path adds `search_query:` and your ingest path omits `search_document:`, or a refactor removes both prefixes "for symmetry", every call still succeeds. The store still returns neighbours. The agent still sounds plausible.

The question is whether the missing instruction changes retrieval on your notes, and how you would know before shipping either choice.

This article answers that with a published 60-fact fixture rather than an assumption. The short answer at this scale: adding `search_document:` to documents did not improve top-5 recall. With one `search_query:` prefix held on every query, prefixed documents scored 28/30 against 30/30 for raw documents and moved the mean true-vs-distractor cosine gap from 0.00972 to 0.00891. The 0.0016 shift between rows 1 and 4 also doubles the query prefix, so it is not a document-only effect. The fixture is easier than production memory and cannot settle the larger claim. It also contains a labeling defect that anyone reusing it needs to know about, so the measurement note below is part of the result, not an appendix.

## What the model card actually requires

The [nomic-embed-text-v1.5 model card](https://huggingface.co/nomic-ai/nomic-embed-text-v1.5/raw/main/README.md) is unusually direct about this. It says the text prompt "must include a task instruction prefix, instructing the model which task is being performed", and it gives the retrieval pair explicitly: documents as `search_document: <text here>` and queries as `search_query: <text here>`.

That is a statement of intended use, not a measured penalty. The card does not say how much recall is lost if you omit either side, and it does not describe what happens when one side has a prefix and the other does not.

Ollama does not resolve the ambiguity for you. The [embed API reference](https://raw.githubusercontent.com/ollama/ollama/main/docs/api.md) accepts a string or a list of strings as `input` and returns one embedding per input. Nothing in that contract adds a task instruction prefix: whatever bytes you put in the request are the bytes the model sees, which means the prefix policy lives entirely in your application code — and is therefore exactly the kind of thing a refactor can change without a test failing.

The [all-MiniLM-L6-v2 card](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2/raw/main/README.md) documents a 384-dimensional sentence-transformers model whose usage example takes raw sentences with no task prefix. That is why it appears here as a control encoder. It is not a clean control, for a reason given with the results.

## The fixture, and the prefix that was already in the probe

The fixture has 60 facts across three namespaces — deploy, billing and support — with ten entities per namespace and two attributes per entity. Each fact is rendered into three template paraphrases, giving 180 documents. Thirty probes ask about known fact ids, one probe each for the first ten facts in each namespace. The templates are deliberately repetitive: `billing-01: invoice day is 3.`, `For billing-01, the invoice day is set to 3.`, and `Configuration note - billing-01 - invoice day: 3.`

The run embeds every document and every probe through the local Ollama daemon in batches of 16, then scores exact cosine against all 180 document vectors. There is no ANN index and no reranker. Recall@1, recall@5, MRR and the gap between the correct fact and the best-scoring distractor are computed directly from the full score matrix. The raw per-probe rows are in `results.json`.

There is one defect in how the conditions are labeled, and it changes how the table should be read. The fixture generator writes each probe with `search_query: ` already inside the probe string. The runner then prepends `query_prefix` to that string. So the condition recorded as "no prefix" actually sent one `search_query: ` on every query, and the condition recorded as "query prefix only" sent two. The document-prefix manipulation is unaffected: documents really did go in raw or with `search_document: `.

That leaves a clean contrast between rows 1 and 3 below — one query prefix held constant, document prefix absent versus present — and no true zero-prefix condition anywhere in the run. I am labeling the table by the text that was actually embedded, not by the column names in the results file, because a reader who downloads the fixture and script would otherwise reproduce a different experiment than the labels promise.

## Results

| Documents | Query prefixes | Recall@1 | Recall@5 | MRR | Mean gap | Min gap |
|---|---|---:|---:|---:|---:|---:|
| raw | 1 (`search_query: `) | 21/30 | 30/30 | 0.8222 | 0.009718 | -0.041908 |
| raw | 2 (doubled) | 22/30 | 30/30 | 0.8389 | 0.009347 | -0.042756 |
| `search_document: ` | 1 | 22/30 | 28/30 | 0.8148 | 0.008910 | -0.020567 |
| `search_document: ` | 2 (doubled) | 22/30 | 28/30 | 0.8094 | 0.008128 | -0.019606 |
| all-minilm, raw | 1 (foreign prefix) | 11/30 | 21/30 | 0.5272 | -0.009607 | -0.078539 |

The document-prefix contrast is the one the fixture can support. With one query prefix on both sides, adding `search_document: ` moved recall@5 from 30/30 to 28/30, MRR from 0.8222 to 0.8148, the mean gap from 0.009718 to 0.008910, and the worst gap from -0.0419 to -0.0206. The recall direction is negative, the average separation narrowed, and the worst case became less bad. This is not a uniform degradation; it is a rearrangement of the score distribution.

The two probes that fell out of the top five were both about `billing-01`. The invoice-date probe ranked 6 with the document prefix and 8 with both prefixes; its top hit was `billing-00-0`. The dunning-window probe ranked 9 and 8; its top hit was `billing-08-1`. So the loss is not one systematic neighbour, and with 30 probes and one run it is not safe to call it an effect of the prefix rather than fixture noise. What is safe to say is that this fixture did not reproduce the predicted benefit.

Doubling the query prefix made no difference to recall@5 in either document condition. It moved MRR by about 0.017 in the raw-document rows and by about 0.005 in the prefixed rows, in opposite directions, and moved the mean gap by between 0.0004 and 0.0008. If you were hoping that prefix duplication would explain the result, it does not.

The all-MiniLM row is descriptive only. At 21/30 recall@5 with a negative mean gap, its best distractor usually beats the correct fact, which shows the fixture is not saturated for every encoder. But its probes also carried a `search_query: ` string the model was not trained to expect, so the row cannot separate encoder quality from that foreign prefix. It is a caution about fixture difficulty, not a model comparison.

## What the numbers mean for a threshold

The absolute cosine values matter less than their spread. In the raw-document rows the correct fact beat its best distractor by 0.0097 on average with one query prefix and 0.0093 with two; with prefixed documents the margin was 0.0089 and 0.0081. Holding the query prefix at one, the document-prefix shift is 0.0008, about 8% of the original mean gap. The widest nomic contrast, between rows 1 and 4, is 0.0016, about 16%, but it changes both the document and the query prefix.

If your memory pipeline gates on an absolute cosine threshold, a shift of 0.0008 to 0.0016 can change which facts clear the gate even when top-5 recall is unchanged. A threshold tuned on one prefix convention is not automatically calibrated for the other. Whether the shift flips a meaningful number of decisions on your corpus is not measured here; this fixture only shows that the scale moves enough to re-check.

## What this fixture cannot decide

The main limitation is visible in the fixture text. Probes and documents share the entity token: the question names `billing-01`, and every document for that fact begins with `billing-01`. Lexical overlap alone can put the right document near the top, which is why both raw-document conditions reached 30/30. A fixture that wants to test whether the document prefix helps must use probes that do not leak the entity identifier, and must have enough crowded, low-overlap facts that the correct document is not trivially separable.

The planned 800-fact crowd condition with low-overlap probes was not run. Neither was any snowflake-arctic-embed condition, nor a repeat of any condition to check determinism. The run is one pass per condition on a CPU-only host, English text, no production chunking. Those omissions bound every sentence above: this is a 60-fact result, not a production benchmark and not a verdict on the model card.

It is also not evidence that you should remove the prefixes. The card still documents them as the intended instruction pair, and this fixture is too easy to show what they buy at scale. The defensible conclusion is narrower: a shared-entity fixture at 60 facts cannot adjudicate the premise, and a run that labels conditions by intent rather than by the exact string sent can mislead the person who reruns it.

## A decision rule you can run before shipping

1. Build the fixture from your own notes, with target ids you know. Keep the correct document in every index you score.
2. Log the exact string sent to `/api/embed`, not a condition name. The defect above is what happens when the two drift apart.
3. Use probes that do not repeat the entity token from the document, and make the store crowded enough that the correct fact has real competition.
4. Run each condition at least twice and report the rank distribution, MRR and the true-vs-distractor gap, not just recall@5. A two-probe difference at 30 probes is inside the range that a second run can erase.
5. Re-check the threshold on the new score distribution. The recall number can stay flat while the scale your gate depends on moves.

That protocol does not tell you which prefix policy to ship. It tells you when your own corpus has earned an answer.

## Reproduce it

The fixture, script, raw rows and method note are first-party, synthetic, and contain no personal data. They are published in the site repository:

- [facts_60.json](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/local-embedding-task-prefix-recall-2026/fixtures/facts_60.json) — 60 facts, 180 documents, 30 probes
- [run_experiment.py](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/local-embedding-task-prefix-recall-2026/scripts/run_experiment.py) — fixture generator, embed client and exact-cosine scorer
- [results.json](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/local-embedding-task-prefix-recall-2026/results.json) — per-condition summary and per-probe ranks, cosines and gaps (sha256 `9dc03a0e28b3aff31b691c35eb38476038447669022638224c29e2725ce6eafa`)
- [method.md](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/local-embedding-task-prefix-recall-2026/method.md) — commands, timestamps, model digests and the not-run list
- [evidence-manifest.json](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/local-embedding-task-prefix-recall-2026/evidence-manifest.json) — file sizes and SHA256 digests

The run window was 2026-12-03T06:59:54Z to 07:03:35Z against a local Ollama daemon, CPU only. Model digests from `/api/tags` in the same session: `nomic-embed-text:latest` `0a109f422b47`, `all-minilm:latest` `1b226e2802db`.

## Limits

- 60 facts and 30 probes, one run per condition. The 800-fact crowd condition, every arctic condition and a repeat-run determinism check were not run.
- Probes and documents share entity tokens, so lexical overlap keeps recall near ceiling and the null result is a fixture-scale result.
- The conditions recorded as "none" and "query-only" both carried a query prefix; there is no true zero-prefix baseline in this run.
- CPU-only single host, English templates, exact cosine over 180 documents, no ANN index, no reranker, no production ingest path.
- The all-MiniLM control inherited the query prefix, so it cannot be read as a clean cross-encoder comparison.
- Demand for the prefix query itself is unmeasured; the category demand cited in the research brief is context, not a traffic forecast.

If you have measured the same contrast on your own notes, the useful comparison is the score-gap distribution, not the single top-5 count. That is also the experiment this run leaves open at 800 facts. The related memory measurements on this site hold the instruction fixed and vary something else: [embedding width](/posts/agent-memory-embedding-dimensions-recall-curve-2026/), [ingest context ceiling](/posts/local-embedding-context-ceiling-2026/), [model swap](/posts/agent-memory-embedding-swap-recall-2026/), [chunk granularity](/posts/agent-memory-chunk-granularity-recall-2026/), [similarity-threshold semantics](/posts/agent-memory-similarity-threshold-drops-constraints-2026/), and the [Ollama integration guide](/posts/ollama-api-local-llm-integration-developer-guide-2026/). For the broader memory-store comparison, see the [Zep review](/posts/zep-ai-agent-memory-review-2026/).
