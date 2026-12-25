---
title: "Your Model Choice Costs More Turns Than Your Language: Counting a Local Agent's Context Budget in English and Chinese (2026)"
description: "A frozen 8,154-byte fixture counted with three pinned tokenizer files from 2024-generation repositories (Qwen2.5, Llama-3.2, Gemma-2, downloaded and hashed 2026-12-24): Chinese prose costs 1.03x-1.18x its English rendering, but once each turn carries the pasted log the aggregate gap is 1.0032x-1.0236x - under one turn in 8k. The vocabulary moves turns far more than the language: gemma-2-9b-it fits 41 turns in 8,192 tokens where Llama-3.2-3B-Instruct fits 49. Corpus, counting script and raw counts published."
date: 2026-12-24T02:20:00+00:00
lastmod: 2026-12-24T06:55:00+00:00
draft: false
schema: schema-local-llm-bilingual-tool-schema-tokens-2026
cover:
  image: /images/local-llm-bilingual-tool-schema-tokens-2026-presentation.svg
  alt: "Chart titled 'Same content, three vocabularies: turns that fit in 8,192 tokens'. Left panel: horizontal bars of complete turns in an 8,192-token window for gemma-2-9b (41 English, 41 Chinese), qwen2.5-7b (48 English, 47 Chinese) and llama-3.2-3b (49 English, 48 Chinese), showing a 0-1 turn language gap and a 7-8 turn family gap. Right panel: Chinese-over-English ratio arrows from prose-only to prose-plus-payload, gemma 1.0265 to 1.0032, qwen 1.0777 to 1.0097, llama 1.1750 to 1.0236, all collapsing toward the 1.0 dashed line."
  caption: "Derived from research/evidence/local-llm-bilingual-tool-schema-tokens-2026/measurement.json, counted offline 2026-12-24 with three pinned tokenizer.json files; no model was run."
  relative: false
  hidden: false
images:
  - /images/local-llm-bilingual-tool-schema-tokens-2026-presentation.svg
tags:
  - local LLM
  - tokenizer
  - context window
  - Chinese
  - bilingual
  - tool calling
  - token budget
  - gemma-2
  - llama-3.2
  - qwen2.5
---

Chinese prose costs more tokens than the same English prose on all three vocabularies, by 1.03x to 1.18x - but once a realistic turn also carries the build log or stack trace someone pasted, the aggregate gap collapses to 1.0032x-1.0236x, which is zero or one turn in an 8,192-token window. The model family moves the same number by seven to eight turns: gemma-2-9b-it fits 41 complete turns where Llama-3.2-3B-Instruct fits 49, on identical content. So the language axis is real and small; the vocabulary choice is where the turns actually go.

## The failure that looks like a language problem

A team runs a self-hosted coding agent behind a fixed window. English requests finish. Chinese requests - or requests that mix Chinese prose with English identifiers, which is how a mixed team writes - fail intermittently, and the failure is not a clean error: the prompt is cut at the server, a tool call returns against a schema that no longer matches, or the model answers something from three turns ago because the oldest messages were dropped without a message.

The instinct is a bigger `num_ctx` or a bigger model. On a 16GB card both are the wrong lever, because the KV cache for the same window grows with the model, so raising context and raising model size compete for the same memory ([the KV-cache-per-token math is worked through here](/posts/local-llm-vram-kv-cache-budget-2026/)). What the team actually lacks is a number: how many tokens the same content costs under the vocabulary the model shipped with. The size guide tells you [which Qwen variant fits which card](/posts/qwen-3-full-lineup-guide-2026/); this post covers what that variant's vocabulary does to your turn count.

## What was counted, and what was not

Everything below is token counting, offline, deterministic. Three `tokenizer.json` files were loaded in a Python process; no weights were downloaded, no server ran, no GPU was touched. The fixture is frozen by content hash: one three-tool JSON schema with enums, booleans and descriptions; one fixed system prompt; 12 short user turns, each with an English rendering and a semantically parallel Chinese one; 4 mixed code-plus-Chinese turns; and four ASCII payload blocks (an npm error log, a Python stack trace, a diff hunk, a YAML config) attached identically to both language arms.

That last clause is the fairness rule and it decides whether the result means anything. The schema is never translated. Every identifier - path, flag, symbol, model name - stays ASCII in both arms. Only the prose of a turn changes language. If you translate the identifiers to make the Chinese arm look heavier, you are no longer measuring the language; you are measuring how much ASCII you removed. Characters are not the unit the endpoint enforces anyway, which is the same argument [behind counting with the model's own tokenizer for embeddings](/posts/local-embedding-context-ceiling-2026/).

The three vocabularies, pinned by file hash and cited in the reproduction section: Qwen2.5-7B-Instruct (151,665 entries), Llama-3.2-3B-Instruct (128,256), gemma-2-9b-it (256,000). All three are 2024-generation files, not current ones: the [Qwen2.5-7B-Instruct repository](https://huggingface.co/Qwen/Qwen2.5-7B-Instruct) was created 2024-09-16, [Llama-3.2-3B-Instruct](https://huggingface.co/unsloth/Llama-3.2-3B-Instruct) 2024-09-25 and [gemma-2-9b-it](https://huggingface.co/unsloth/gemma-2-9b-it) 2024-07-03; all three were downloaded and hashed on 2026-12-24. They are one CJK-heavy reference and two Latin-heavy references chosen for vocabulary behaviour, not a ranking of model quality.

## The schema is a per-family cost, not a per-language one

The tool schema is identical bytes in both arms, so it should cost the same in both arms of one vocabulary, and it does. What it does not do is cost the same across families:

| Tokenizer | Schema tokens | System prompt | Overhead (schema + prompt) |
|---|---|---|---|
| qwen2.5-7b-instruct | 503 | 242 | 745 |
| llama-3.2-3b-instruct | 504 | 243 | 747 |
| gemma-2-9b-it | 599 | 246 | 845 |

Gemma's 256,000-entry vocabulary spends 96 more tokens on the same JSON than the 151,665-entry Qwen file and 95 more than Llama's 128,256 entries. That is 95-96 tokens off every window before anyone types, and it is a difference no bilingual effect can explain, because the JSON is pure ASCII in both arms. [The earlier count of what a tool definition costs on a live Ollama server](/posts/ollama-tool-definition-prompt-token-cost-2026/) measures the same standing cost end to end in English only; this table is what that cost looks like when you only change the vocabulary.

## Prose alone: the language axis is real, and small

Strip each turn down to its prose - no payload, no identifiers beyond what a sentence needs - and the Chinese arm is heavier on every family:

| Tokenizer | English prose tokens | Chinese prose tokens | Chinese / English |
|---|---|---|---|
| qwen2.5-7b-instruct | 309 | 333 | 1.0777 |
| llama-3.2-3b-instruct | 320 | 376 | 1.1750 |
| gemma-2-9b-it | 339 | 348 | 1.0265 |

Read the third column carefully before quoting it. These are 16 short turns totalling a few hundred tokens, so a single turn swings the ratio hard: on the Qwen file turn 7 is 15 English tokens against 11 Chinese (0.7333), and turns 11 and 12 - two consecutive turns - are 14 against 20 (1.4286) and then 12 against 14 (1.1667). The aggregate is the stable number; per-turn ratios in this fixture are noise. The direction, though, is consistent enough to state plainly - for these vocabularies, Chinese prose is not cheaper than English prose, and on the Llama file it is 17.5% dearer.

## Why the gap shrinks the moment you paste the log

Real agent turns are not prose. They carry an error log, a stack trace, a diff, a config file - and those are ASCII in either language, because that is what the tooling printed. Count each turn as prose plus its payload, identical in both arms, and the aggregate ratio moves toward 1:

| Tokenizer | English tokens (16 turns) | Chinese tokens (16 turns) | Chinese / English | Average turn |
|---|---|---|---|---|
| qwen2.5-7b-instruct | 2,469 | 2,493 | 1.0097 | 154.3 / 155.8 |
| llama-3.2-3b-instruct | 2,376 | 2,432 | 1.0236 | 148.5 / 152.0 |
| gemma-2-9b-it | 2,803 | 2,812 | 1.0032 | 175.2 / 175.8 |

This is the part that reverses the working assumption. The language effect is not amplified by realistic traffic; it is diluted by it, because the pasted output is the same bytes in both arms and it dominates the turn. A team that pastes a build log into every request should budget within 1-2% between English and Chinese. A team whose requests are three sentences and no payload should budget nearer the prose ratio above, up to 17.5%. Neither number is a universal law; both are reproducible from the same frozen corpus.

## Turns that fit, once overhead is subtracted

A window is not a turn count until you subtract what is always there. Below, overhead is the measured schema plus system prompt for that family (745, 747, 845 tokens), and the fixture is cycled so the count is not capped at 16 turns:

| Tokenizer | 4,096 (en/zh) | 8,192 (en/zh) | 16,384 (en/zh) | 32,768 (en/zh) |
|---|---|---|---|---|
| qwen2.5-7b-instruct | 21 / 21 | 48 / 47 | 101 / 100 | 207 / 205 |
| llama-3.2-3b-instruct | 22 / 21 | 49 / 48 | 105 / 102 | 215 / 210 |
| gemma-2-9b-it | 18 / 18 | 41 / 41 | 88 / 88 | 182 / 181 |

Across languages the spread is 0-1 turn at 4k and 8k, widening to 3 turns at 16k and 5 at 32k. Across families it is 3-4 turns at 4k, 7-8 at 8k, 14-17 at 16k and 29-33 at 32k. If your agent truncates and you are choosing what to change, the table says the language is not the variable that pays - the vocabulary is, and the gap widens as the window grows: doubling from 8k to 16k buys 56 more turns on Llama-3.2, 53 more on Qwen2.5 and 47 more on Gemma-2, so the family that starts 8 turns behind is 17 behind at 16k.

## The decision table: which vocabulary wins at which language mix

For language mixes from 0% to 100% Chinese traffic, an 8,192-token window, same schema and system prompt. One method difference has to be stated before the numbers: these rows divide the window remaining after overhead by the mixed average turn cost, while the fit table above cycles the discrete turn sequence, so the all-English row reads 50 turns for Llama-3.2 here against 49 for the same 8,192 tokens there; every margin quoted below compares families inside one method, where the two agree.

| Chinese share of traffic | qwen2.5-7b | llama-3.2-3b | gemma-2-9b |
|---|---|---|---|
| 0% | 48 | 50 | 41 |
| 25% | 48 | 49 | 41 |
| 50% | 48 | 49 | 41 |
| 75% | 47 | 49 | 41 |
| 100% | 47 | 48 | 41 |

Two things are worth printing explicitly. First, the loser's margin: at 50% Chinese traffic Gemma-2 fits 8 fewer complete turns than Llama-3.2 (41 against 49), and at 100% it fits 7 fewer (41 against 48). Second, the language does move the winner's own number - within this average-turn table Llama-3.2 drops from 50 to 48 turns as traffic goes from all-English to all-Chinese, while the cycled table above shows 49 to 48 - but it never reorders the table. A team that validated its budget on English traffic and then moved to a mixed staff loses at most one turn on the vocabulary it already chose; a team that picked the wrong vocabulary for its card loses eight from the start.

The practical reading: measure your schema's token count on each candidate tokenizer, subtract it plus your system prompt, divide what remains by your median turn in each language, and pick the card that keeps the number above your longest conversation. [The Qwen size guide](/posts/qwen-3-full-lineup-guide-2026/) covers which variant fits which card; this table covers what the vocabulary does to the turn count once the card is chosen.

## Why a bigger context is not the fix

Raising `num_ctx` does not create memory; it re-allocates it. The KV cache per token is a property of the model's layer count, head count and head dimension, so a larger window on a larger model is not one purchase but two, and on a 16GB card they compete. The gap this post measures - 7-8 turns in 8k between two vocabularies - is available for free by changing which file you load, before any memory decision. Ollama's own FAQ documents the default `num_ctx` as 4096 ([Ollama FAQ](https://docs.ollama.com/faq)), which is why teams notice the wall early and reach for the wrong dial first.

## What this does not measure

No model was run. Nothing here reproduces truncation, schema breakage or a wrong answer; it counts the tokens that would have to fit, which is a necessary but not sufficient condition for the failure the reader described. Chat templates were not applied, so each family's real prompt carries a small extra constant (a few dozen tokens) that would shift every turn count slightly. The corpus is synthetic, 8,154 bytes, 16 turns, and the Chinese renderings are one author's parallel translations with no back-translation check. The Llama-3.2 and Gemma-2 tokenizer files came from unsloth mirrors because the upstream Meta and Google repositories are gated; their vocabulary sizes match the published figures (128,256 and 256,000) and both encode CJK, but byte-identity with the gated originals was not verified. And a Chinese-first vocabulary is not represented at all, so 1.1750 is not a ceiling - it is what a Latin-heavy 128k vocabulary did to this corpus. Nor is any 2025-2026 generation vocabulary in the test: Qwen3, Gemma 3 and Llama 3.3/4 vocabularies are simply absent, so the family ordering reported here is a property of these three 2024 files and says nothing about the current line-up.

The pre-registered test for this topic had two clauses: every family ratio inside 0.87-1.15, and no more than one turn of 8k spread across families. The first clause holds for Qwen2.5 and Gemma-2 and fails for Llama-3.2 at 1.1750; the second fails outright at 7-8 turns. So the topic survives, but not in the shape it was proposed: the headline had to move from "Chinese breaks your window" to "the vocabulary decides, the language nudges".

## Reproduce it

The corpus and the counting script travel together, so the numbers above are recomputable without trusting this page. Everything is in the repository under `research/evidence/local-llm-bilingual-tool-schema-tokens-2026/`:

- [measure.py](https://github.com/baeseokjae/baeseokjae.github.io/blob/main/research/evidence/local-llm-bilingual-tool-schema-tokens-2026/measure.py) - defines the frozen corpus and counts it.
- [measurement.json](https://github.com/baeseokjae/baeseokjae.github.io/blob/main/research/evidence/local-llm-bilingual-tool-schema-tokens-2026/measurement.json) - full raw output, every per-turn count.
- [corpus.txt](https://github.com/baeseokjae/baeseokjae.github.io/blob/main/research/evidence/local-llm-bilingual-tool-schema-tokens-2026/corpus.txt) - human-readable dump of the fixture.
- [METHOD.md](https://github.com/baeseokjae/baeseokjae.github.io/blob/main/research/evidence/local-llm-bilingual-tool-schema-tokens-2026/METHOD.md) - method notes and limits.

Frozen corpus hash: `157598800679313ac3eb8b3c157abae4452ef557b115fbb006a34eca1a3daced`, 8,154 bytes. Tokenizer files, with the sha256 each must have before any number here reproduces:

| File | sha256 | Entries |
|---|---|---|
| [Qwen/Qwen2.5-7B-Instruct tokenizer.json](https://huggingface.co/Qwen/Qwen2.5-7B-Instruct/resolve/main/tokenizer.json) | `c0382117ea329cdf097041132f6d735924b697924d6f6fc3945713e96ce87539` | 151,665 |
| [unsloth/Llama-3.2-3B-Instruct tokenizer.json](https://huggingface.co/unsloth/Llama-3.2-3B-Instruct/resolve/main/tokenizer.json) | `6b9e4e7fb171f92fd137b777cc2714bf87d11576700a1dcd7a399e7bbe39537b` | 128,256 |
| [unsloth/gemma-2-9b-it tokenizer.json](https://huggingface.co/unsloth/gemma-2-9b-it/resolve/main/tokenizer.json) | `3f289bc05132635a8bc7aca7aa21255efd5e18f3710f43e3cdb96bcd41be4922` | 256,000 |

Install `tokenizers==1.0.0`, download the three files, verify the hashes, and run `python measure.py tok_qwen.json tok_llama.json tok_gemma.json "<UTC timestamp>"`. The script recomputes the corpus hash before counting, prints the full JSON, and produces the tables above; the recorded run these numbers come from carries `generated_at_utc` 2026-12-24T02:06:40Z in measurement.json, which is the value to compare against your own timestamp. To check a single claim without the script, count your own schema on each tokenizer and compare the overhead column - that difference is the part you keep even if you never write a Chinese request.

## Related work

The closest published measurement of a tokenizer moving token counts by language is [the Opus 4.7 tokenizer cost guide](https://baeseokjae.github.io/posts/claude-opus-4-7-tokenizer-cost-guide-2026/), which found English and code inflating 1.20x-1.47x across a version boundary while CJK moved 1.005x-1.07x. That is a hosted API, priced per token, answering "why did my invoice rise". This post asks the local question instead - which file to load so that more turns fit in the window the card already has - and finds the same asymmetry running the other way: on this corpus the Latin-heavy vocabularies charge the prose more, and the payload washes most of it out.
