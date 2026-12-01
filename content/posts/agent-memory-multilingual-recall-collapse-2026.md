---
title: "Monolingual Embedders Return the Wrong Fact for Korean and Japanese Agent Memory"
date: 2026-11-22T18:40:00+00:00
lastmod: 2026-11-30T15:27:38+00:00
description: "A 20-fact, three-language fixture run through four Ollama embedders: English retrieval was 20 of 20 for every model, Korean same-language retrieval fell as low as 3 of 20 with three monolingual encoders, and a multilingual encoder held 20 of 20. Includes the geometry check that shows whether a similarity gate can work at all."
draft: false
tags:
  - multilingual embedding models agent memory
  - ollama embedding model korean
  - non-english memory retrieval
  - bge-m3 vs all-minilm recall
  - agent memory wrong fact high similarity
  - vector index collapse audit
  - multilingual-e5-small
  - embedding model language coverage
  - silent retrieval failure non-latin script
  - local agent memory reliability
schema: "schema-agent-memory-multilingual-recall-collapse-2026"
cover:
  image: "/images/agent-memory-multilingual-recall-collapse-2026-presentation.png"
  alt: "Bar chart of same-language top-1 retrieval accuracy on one 20-fact fixture. English is 100 percent for all four embedders. Korean is 20 percent for all-minilm, 15 percent for arctic-embed 33m, 15 percent for nomic-embed-text and 100 percent for bge-m3. Japanese is 50, 35, 55 and 100 percent respectively."
  caption: "Same-language top-1 accuracy per namespace for one fixture and one host. Monolingual encoders keep English and lose Korean and Japanese; bge-m3 holds all three."
  relative: false
  hidden: false
images:
  - "/images/agent-memory-multilingual-recall-collapse-2026-presentation.png"
---

An agent memory store can answer fluently from the wrong row, at a similarity of 0.99, with no exception anywhere in the stack. This article measures one cause of that: the embedding model cannot represent the script it is storing, and it does not tell you so.

I put 20 short operational facts into an agent memory store in three language versions — English, Korean and Japanese — then asked 20 labelled questions per language. Each question targets exactly one fact. One encoder wrote the facts and the same encoder read the questions, so nothing is mismatched and nothing is migrated.

With three English-centric embedding models, every English question found its fact, and most Korean questions did not. With `bge-m3`, a multilingual model, all three languages found their facts. The fixture, the script and the aggregate per-cell summary are published with this article.

## What the run measured

The setup is deliberately small and fully reproducible: 20 facts per language namespace, 20 queries per namespace, exact cosine over the full vectors, no approximate index, no re-ranking, no threshold. The encoders were [snowflake-arctic-embed:33m](https://ollama.com/library/snowflake-arctic-embed), [all-minilm](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2/raw/main/README.md), [nomic-embed-text](https://huggingface.co/nomic-ai/nomic-embed-text-v1.5/raw/main/README.md) and [bge-m3](https://ollama.com/library/bge-m3) as served by the local Ollama library, all run on Ollama 0.20.3 on one 2-vCPU, 11 GiB host on 2026-11-22. Top-1 and top-3 hits, the top-1 margin, within-namespace pairwise similarity and the count of wrong-answer queries scoring at or above 0.95 cosine were recorded per cell.

Same-language results, top-1 out of 20:

| Encoder | Dimensions | English facts, English query | Korean facts, Korean query | Japanese facts, Japanese query |
| --- | --- | --- | --- | --- |
| all-minilm | 384 | 20/20 | 4/20 | 10/20 |
| snowflake-arctic-embed:33m | 384 | 20/20 | 3/20 | 7/20 |
| nomic-embed-text | 768 | 20/20 | 3/20 | 11/20 |
| bge-m3 | 1024 | 20/20 | 20/20 | 20/20 |

The English column is the control that says the harness is not broken. The three monolingual encoders are English-first in their published material, though not identically: all-MiniLM-L6-v2 maps sentences into a 384-dimensional space for semantic search and declares `language: en`; nomic-embed-text-v1.5 also declares `language: en`; and snowflake-arctic-embed:33m belongs to a [suite whose published MTEB results are English benchmarks](https://huggingface.co/Snowflake/snowflake-arctic-embed-xs/raw/main/README.md), while its Ollama page names no language at all. All three scored 20 of 20 inside English and between 3 and 11 of 20 outside it. bge-m3, [whose card documents more than 100 working languages](https://huggingface.co/BAAI/bge-m3/raw/main/README.md) and a 1024-dimensional space, scored 20 of 20 in every namespace. The same fixture, the same cosine function and the same host produced both outcomes.

The margins tell the same story. Mean top-1 margin for English queries was 0.114 with arctic-embed, 0.379 with all-minilm and 0.218 with nomic-embed-text; for Korean same-language queries it fell to 0.006, 0.054 and 0.021 respectively. bge-m3 held margins of 0.252, 0.232 and 0.231 across English, Korean and Japanese. A margin near 0.006 is not a ranking. It is a coin toss whose winner gets written into the agent's context as a fact.

Cross-language cells are worse for the monolingual encoders in both directions, which matters for operators who do not translate their prompts. English facts queried with Korean questions scored 4/20 for arctic-embed, 5/20 for all-minilm and 5/20 for nomic-embed-text; Korean facts queried with English questions scored 9/20, 8/20 and 9/20. bge-m3 scored 20/20 in eight of the nine store-query combinations and 19/20 in the ninth, where Korean facts were queried in Japanese.

## Two different failure shapes, one shared symptom

The wrong answers were not empty results, which is why this failure hides. With arctic-embed, 14 of the 20 Korean queries returned a wrong fact scoring at or above 0.95 cosine, and 11 of the Japanese queries did the same. In the Korean namespace its vectors had a mean pairwise cosine of 0.888, with a maximum of 1.000 and four pairs at or above 0.999 — a cloud where unrelated facts sit almost on top of each other, so every neighbour is plausible.

all-minilm failed differently: its Korean namespace mean pairwise cosine was only 0.413, and it still retrieved the gold fact 4 times out of 20. Its vectors are spread out, but the text was mapped to places that have nothing to do with meaning. That distinction matters for diagnosis, because a degenerate cloud and a dispersed-but-wrong space produce the same user-visible symptom and require different evidence.

bge-m3's namespaces sat at mean pairwise cosine 0.455 (English), 0.437 (Korean) and 0.436 (Japanese), with no pair at or above 0.95. Its geometry looks like a working index: similar facts adjacent, unrelated facts apart.

## Why tuning the threshold cannot fix this

If the store returned nothing, raising or lowering a similarity gate would be a plausible first move. Here the gate is not the problem: the wrong fact arrives with a higher score than the right one. With arctic-embed the top-1 score averaged over the failing Korean queries was above 0.95 while the correct fact scored lower in the same list. No single threshold separates right from wrong when the ordering itself is wrong — this is the same conclusion as [a similarity gate dropping a needed constraint](https://baeseokjae.github.io/posts/agent-memory-similarity-threshold-drops-constraints-2026/), reached from the opposite direction: there a correct fact scored too low, here a wrong fact scores too high.

The other usual suspects do not match either. This is not [a swapped encoder writing and reading different spaces](https://baeseokjae.github.io/posts/agent-memory-embedding-swap-recall-2026/), because one model did both sides here and its dimensions never changed. It is not [long input clipped before embedding](https://baeseokjae.github.io/posts/local-embedding-context-ceiling-2026/), because every fact in this fixture is a single sentence, and the Korean and Japanese facts average 56 and 52 characters against 102 in English — the non-English facts are short and still collapse. It is not [chunk granularity](https://baeseokjae.github.io/posts/agent-memory-chunk-granularity-recall-2026/), because the chunk is one fact. What is left is the text itself: the encoder was trained on a corpus that did not prepare it for these scripts.

One explanation that is worth testing before believing it: byte-fallback tokenisation, where a non-Latin script is shredded into per-byte tokens and the vector stops carrying meaning. The run checked it by recording `prompt_eval_count` per fact. For six sample Korean facts averaging 58 characters, arctic-embed and all-minilm used 18.2 tokens on average (3.19 characters per token), and six English facts averaging 107 characters used 25.8 tokens (4.13 characters per token). nomic-embed-text returned the same two counts, and bge-m3 used 32.2 tokens for Korean against 29.5 for English. Korean text therefore consumed fewer tokens than the English text it replaced — a compact, plausible tokenisation, not an explosion of byte tokens. Tokenisation is not the explanation here, so the cause has to sit in what the weights do with those tokens: the script is tokenised cleanly and then mapped to the wrong place.

## What to do with rows already written

There are three fixes, and the measurements separate them.

Re-embed with a multilingual encoder. This is the only option that changed the outcome here: bge-m3 took the Korean namespace from 3/20 to 20/20 on the identical fixture. It costs a full pass over the store and a new schema width if the dimensions change — bge-m3 outputs 1024 values, against 384 for both all-minilm and arctic-embed:33m — so plan the column width and the re-embed as one migration, not two. The [architecture guide](https://baeseokjae.github.io/posts/agent-memory-architecture-guide-2026/) covers where the encoder sits in that pipeline.

Canonicalise at write time. Store an English canonical sentence next to, or instead of, the source-language text. This works only if the encoder can cross the language gap: with an English-only encoder, storing English facts and querying them in Korean scored 5/20 with all-minilm, 4/20 with arctic-embed and 5/20 with nomic-embed-text. Canonicalisation is not a fix on its own; it is a fix in combination with an encoder that reads both sides.

Keep a namespace per language with a per-language encoder. This is viable when each language has a competent model and the agent never queries across languages. It multiplies the number of indexes and the number of places a wrong encoder can hide, so it is the choice for a store with one dominant non-English locale, not a general answer.

For comparison, [multilingual-e5-small](https://huggingface.co/intfloat/multilingual-e5-small/raw/main/README.md) declares itself multilingual in its model card metadata rather than naming a single language. I did not run it here; the card is evidence that a legitimate multilingual option exists, not evidence that it matches bge-m3 on this fixture.

## The audit to run before you trust the store

The measurement that separates "this encoder cannot represent my text" from "my gate or my k is wrong" needs no annotation effort. Take a sample of rows per namespace, compute the mean and maximum pairwise cosine, count the pairs at or above 0.999, then run a handful of questions whose answers you already know and look at the top-1 margin.

The published script does both. Audit mode takes a JSON file of vectors and prints, per namespace, the pairwise statistics and the duplicate-vector count:

```
python3 run_embedding_collapse.py --audit myvectors.json
```

Experiment mode rebuilds the whole matrix from `fixture.json`:

```
python3 run_embedding_collapse.py
```

Reading the output:

- Mean pairwise cosine above roughly 0.85 with pairs at or above 0.999 means near-duplicate vectors. Any similarity gate is separating nothing, and re-embedding is the fix. arctic-embed's Korean namespace scored 0.888 here.
- Dispersed vectors and a low top-1 rate on known-answer questions means the space is not encoding your text's meaning even though it looks healthy. all-minilm's Korean namespace scored 0.413 and still failed 16 of 20 questions.
- English fine, non-English failing, same encoder on both sides: the model is the variable, not the index.

Files and links, for readers who want to rerun it:

- Fixture and facts: [fixture.json](https://github.com/baeseokjae/baeseokjae.github.io/raw/main/research/evidence/agent-memory-multilingual-recall-collapse-2026/fixture.json)
- Runner and audit: [run_embedding_collapse.py](https://github.com/baeseokjae/baeseokjae.github.io/raw/main/research/evidence/agent-memory-multilingual-recall-collapse-2026/run_embedding_collapse.py)
- Per-cell results and summary: [results/summary.json](https://github.com/baeseokjae/baeseokjae.github.io/raw/main/research/evidence/agent-memory-multilingual-recall-collapse-2026/results/summary.json)

Those three files are the published evidence: the fixture, the script and the aggregate summary. The per-query row files and the raw vector files are not published; they remain in the private author run record that the cover footer names. Every aggregate figure in summary.json can be recomputed by running the published script against fixture.json on your host. The three published files are original work created for this article under the repository's existing licence; they contain no third-party data and no credentials.

## Limitations

This is a mechanism demonstration on one fixture, not a model benchmark or an effect size. Twenty facts and twenty queries per language is enough to show a 20/20 against a 3/20 gap and not enough to estimate a per-language accuracy rate; the fixture is small and the facts are short single sentences, so a real store with longer, noisier rows will differ. All values come from one 2-vCPU host with exact cosine and no approximate index, and an HNSW or IVF index can behave differently at the same recall level. Ollama 0.20.3 and the model tags above are the exact versions measured; tags move, so record digests if you reproduce this. The tokenisation check covered six facts per language for the token count only, not a per-language vocabulary analysis, and I did not test a second multilingual encoder or any script outside Korean and Japanese — Cyrillic, Arabic, Devanagari and Thai are untested here. The failure mode described is silent, which is the reason to measure it before an agent quotes a wrong number to a customer.
