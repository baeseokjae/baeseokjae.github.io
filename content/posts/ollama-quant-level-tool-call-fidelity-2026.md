---
title: "Ollama Q4 vs Q8 Tool Calls: Same Weights, No Measurable Difference at n=4"
date: 2026-11-24T13:10:00+00:00
lastmod: 2026-11-24T13:10:00+00:00
description: "A CPU-only pilot on one 0.6B Ollama model: Q4_K_M and Q8_0 share identical chat templates and parameter hashes. Four tool-call cases, one repeat each: 2/4 vs 3/4 exact tool names with overlapping Wilson intervals. One model family, reduced n, no percentage claimed."
draft: false
tags:
  - ollama quantization tool calling
  - q4 vs q8 tool call accuracy
  - gguf quant level agent reliability
  - local llm structured output
  - ollama api chat tools schema
  - quantization fidelity measurement
  - qwen3 0.6b tool calls
  - small model function calling
  - wilson interval reduced n pilot
  - cpu only local llm evaluation
cover:
  image: /images/ollama-quant-level-tool-call-fidelity-2026-cover.png
  alt: 'Three-column measured chart. Q4_K_M (qwen3:0.6b, 522 MB): exact tool name 2 of 4, typed arguments 2 of 4, abstain case 1 of 1. Q8_0 (qwen3:0.6b-q8_0, 832 MB, not installed now): 3 of 4, 3 of 4, 1 of 1. F16 (qwen3:0.6b-fp16, 1.5 GB, not installed now) marked confounded because its parameter hash differs: 3 of 4, 3 of 4, 1 of 1. A lower band lists what is not shown: 8 of 12 planned cases never run, no second repeat, overlapping Q4/Q8 intervals, one 0.6B family only, and the verdict that no measured difference at this sample size is not evidence that Q4 is safe.'
  caption: 'Measured counts from the 2026-11-11 pilot · four cases per level, one repeat each'
schema: "schema-ollama-quant-level-tool-call-fidelity-2026"
---

Your agent starts failing quietly after you swap the planner model to a Q4 tag so it fits in RAM. No exception, no stack trace: the tool call the next step needed simply never arrives, and the run continues on a worse plan. You are left asking whether the quantization did this or whether the model was always this weak.

This is a deliberately small pilot, not a benchmark. It holds the model family, chat template, tool schemas, sampler and host fixed and varies only the published quant tag, then scores the replies mechanically. At four cases per level it found no measurable fidelity difference between Q4_K_M and Q8_0 — which is not the same sentence as "Q4 is safe", and the rest of this page is mostly about why that distinction matters.

## What a quant tag actually changes

A quantized Ollama tag stores the same architecture at fewer bits per weight. The registry page for [qwen3:0.6b](https://ollama.com/library/qwen3:0.6b) declares `parameters 752M` with `quantization Q4_K_M` under blob `7df6b6e09427`, and the [tag endpoint](https://ollama.com/library/qwen3/tags) publishes `0.6b-q4_K_M`, `0.6b-q8_0` and `0.6b-fp16` for that same family. The [Q8 tag page](https://ollama.com/library/qwen3:0.6b-q8_0) resolves to its own manifest, blob `f6358994266d`, 832 MB. Installed sizes on this host were 522 MB, 832 MB and 1.5 GB respectively.

What a tag does not change, at least for the pair this article leans on, is the prompt format. `ollama show <tag> --template` piped to `sha256sum` and `ollama show <tag> --parameters` piped to `sha256sum` returned byte-identical values for Q4_K_M and Q8_0: template `ae370d884f108d16e7cc8fd5259ebc5773a0afa6e078b11f4ed7e39a27e0dfc4`, parameters `15cf2525c229ee6cbd3b95d9071229e47fef3f86f61a341d65c2e6a2b22f064c`. For that pair, weight precision is the only variable that moved.

The F16 tag is a different case, and this article does not present it as the clean baseline it was originally assumed to be. It shares the template hash but its parameter blob hashes to `8c53b93185037416fb3079ff82f78f95653a59cafdaaec24eb7dc08e398ecf8a`, so its runtime parameters differed in some way that was never captured before the tag was removed from this host. Read the F16 row below as a confounded arm, not as "the same configuration with less compression". An earlier draft of this work claimed all three parameter hashes matched; the raw control record shows they do not, and the correction is recorded rather than quietly patched.

## Why perplexity numbers do not settle it

[llama.cpp's quantization notes](https://github.com/ggml-org/llama.cpp/blob/master/tools/quantize/README.md) state plainly that quantization "may introduce some accuracy loss which is usually measured in Perplexity (ppl) and/or Kullback-Leibler Divergence (kld)". [QLoRA](https://arxiv.org/abs/2305.14314) reports 4-bit finetuning that preserves "full 16-bit finetuning task performance" on its benchmarks. Both statements are about text likelihood or training-time task scores. Neither tells you whether a 4-bit model emits `25` instead of `"25"` inside a JSON argument, or drops the call entirely. A model can lose a little probability mass on ordinary prose and still produce a schema-valid call, and it can keep its perplexity while mangling an enum.

Tool calling is an API surface you can score without a judge model. [Ollama's tool-calling documentation](https://docs.ollama.com/capabilities/tool-calling) puts the schemas in the request `tools` array and the result in `tool_calls[].function.name` plus `function.arguments`, with the tool output returned as a `role: tool` message. The [API reference](https://github.com/ollama/ollama/blob/main/docs/api.md) documents the request knobs used here — `tools`, `temperature`, `seed`, `num_ctx`, `num_predict` — and the `prompt_eval_count` / `eval_count` statistics returned with each reply.

## The pilot

One host: 2 vCPU, 11 GB RAM, no GPU, Ollama 0.20.3. One model family at three published quant levels. Fixed sampler settings: temperature 0, seed 42, num_ctx 4096, num_predict 256, thinking disabled (the [Qwen3-0.6B model card](https://huggingface.co/Qwen/Qwen3-0.6B) documents the thinking and non-thinking switch; this run used the non-thinking path), `stream: false`. Requests were issued sequentially, so no two levels shared a batch.

The fixture is four single-purpose tools with a prompt per tool:

- `get_weather` — a required string plus a two-value enum for the unit.
- `set_alarm` — `minutes` must be an integer; the string `"25"` is a failure, not a pass.
- `create_ticket` — a nested reporter object and an array of label objects.
- `abstain_no_tool` — three irrelevant tools offered, where the correct answer is no call at all.

Scoring is mechanical and unforgiving: exact `function.name`, every expected argument present with equal value and equal JSON type, and for the abstain case zero `tool_calls`. Counts are reported out of n with Wilson 95% intervals. The matrix as specified was 12 cases × 3 levels × 2 repeats; what actually ran on 2026-11-11 was 4 cases × 3 levels × 1 repeat, 12 requests in total.

## What the pilot found

| Level | Installed size | JSON parse | Exact tool name | Typed arguments | Abstain case |
|---|---|---|---|---|---|
| Q4_K_M (`qwen3:0.6b`) | 522 MB | 3/4 | 2/4 · [0.15, 0.85] | 2/4 · [0.15, 0.85] | 1/1 |
| Q8_0 (`qwen3:0.6b-q8_0`) | 832 MB | 4/4 | 3/4 · [0.30, 0.95] | 3/4 · [0.30, 0.95] | 1/1 |
| F16, confounded (`qwen3:0.6b-fp16`) | 1.5 GB | 4/4 | 3/4 · [0.30, 0.95] | 3/4 · [0.30, 0.95] | 1/1 |

Per case, the picture is narrower than the totals suggest. The enum case, the nested-object-plus-array case and the abstain case passed at all three levels. The integer case failed only on Q4_K_M — and not by sending `"25"`. That reply contained no `tool_calls` array and no content at all: an empty turn, which is the failure mode a harness sees as "the model said nothing", not as invalid JSON. Q8_0 and F16 both returned `{"minutes": 25}`.

So the measured gap between the two cleanly comparable arms is one case out of four. Q4_K_M scored 2/4 on exact tool names with an interval of [0.15, 0.85]; Q8_0 scored 3/4 with [0.30, 0.95]. Those intervals overlap across almost their entire range, and the difference is smaller than the two-case threshold that would let this fixture say anything. The honest verdict at this sample size: no measured fidelity difference between Q4_K_M and Q8_0 on these four cases, and no ranking of the two levels is supported.

## The limits you should apply before quoting this

Eight of the twelve planned cases never ran, and the second repeat never ran, so each case has exactly one observation at each level and there is no within-cell variance to report. A single extra success or failure moves a level by a quarter of its range.

One family, one size: 0.6B. Nothing here licenses a claim about 7B or 30B models, where a larger parameter count may absorb quantization noise differently in either direction. Other quant types (`Q4_0`, `Q5_K_M`, `IQ4_XS`, i-matrix quants), other runtimes, thinking mode and other sampler settings are all untested.

No perplexity or KLD measurement was taken, so this work says nothing about how much text quality Q4 lost. The only thing measured is whether a call arrived, with the right name, with the right argument types.

The tags are also no longer local. `ollama show qwen3:0.6b-q8_0` and `ollama show qwen3:0.6b-fp16` both return `model not found` on this host as of 2026-11-24, while the registry still serves both tags. The 2026-11-11 records stand as a historical measurement; replaying them means pulling roughly 2.3 GB again.

## If you are deciding whether to pay for Q8

Three rules that this pilot actually supports, and one that it does not.

**Rule out the cheaper causes first.** Malformed arguments with intact intent usually come from transport or parser layers, not from weight precision. If your calls arrive with mangled JSON or truncated streams, start with [tool-call history corruption in Ollama](https://baeseokjae.github.io/posts/ollama-tool-call-history-corruption-2026/) and the sibling piece on [streaming parser corruption in vLLM](https://baeseokjae.github.io/posts/vllm-streaming-tool-call-parser-corruption-2026/) before you spend RAM on a higher quant.

**If your failures are type-level, this pilot gives you no evidence that Q8 fixes them.** The one failure it found at Q4 was a missing call, not a wrong type, and Q8 moved exactly one case. Paying for Q8 on the planner is a reasonable bet on a larger model, not a conclusion from these four cases.

**Check what the tag actually contains before you compare anything.** If you want to know whether a tag is really 4-bit and how many bytes you are paying for, [reading an Ollama manifest's quantization](https://baeseokjae.github.io/posts/ollama-tag-quant-bits-per-weight-audit-2026/) is the prerequisite step; the quant level is only meaningful once the file behind the tag is identified. And if you are still choosing the model itself, [the local coding model comparison](https://baeseokjae.github.io/posts/best-ollama-models-coding-2026/) covers choice, while this page covers what the quant tag does to the choice you already made.

**Do not read a four-case pilot as a safety certificate.** The correct summary of this run is "no difference detected at n=4", which is what you say when your instrument is too coarse to see the effect. A 20-case-per-level fixture on your own tool schemas is the smallest thing that could distinguish a real two-case penalty from noise.

## Reproduce or audit it

Every artifact behind the table is first-party and published with the article, under [`research/evidence/ollama-quant-level-tool-call-fidelity-2026/`](https://github.com/baeseokjae/baeseokjae.github.io/tree/main/research/evidence/ollama-quant-level-tool-call-fidelity-2026):

- [`quant_toolcall_pilot.py`](https://github.com/baeseokjae/baeseokjae.github.io/blob/main/research/evidence/ollama-quant-level-tool-call-fidelity-2026/quant_toolcall_pilot.py) — the harness; posts to `/api/chat` with `tools`, writes one JSONL record per request, honours a `PILOT_HARD_STOP` epoch cutoff so a deadline leaves completed records on disk.
- [`fixture_pilot.json`](https://github.com/baeseokjae/baeseokjae.github.io/blob/main/research/evidence/ollama-quant-level-tool-call-fidelity-2026/fixture_pilot.json) — the four cases, prompts, tool schemas and expected calls.
- [`pilot_raw.jsonl`](https://github.com/baeseokjae/baeseokjae.github.io/blob/main/research/evidence/ollama-quant-level-tool-call-fidelity-2026/pilot_raw.jsonl) — the twelve raw responses, including the empty turn.
- [`score_pilot.py`](https://github.com/baeseokjae/baeseokjae.github.io/blob/main/research/evidence/ollama-quant-level-tool-call-fidelity-2026/score_pilot.py) — the scorer, including the Wilson interval calculation.
- [`pilot_summary.json`](https://github.com/baeseokjae/baeseokjae.github.io/blob/main/research/evidence/ollama-quant-level-tool-call-fidelity-2026/pilot_summary.json) and [`control_check.txt`](https://github.com/baeseokjae/baeseokjae.github.io/blob/main/research/evidence/ollama-quant-level-tool-call-fidelity-2026/control_check.txt) — the scored counts and the template/parameter hashes quoted above.

To rerun it on CPU only, pull the two missing arms (`ollama pull qwen3:0.6b-q8_0`, `ollama pull qwen3:0.6b-fp16`), run `python3 quant_toolcall_pilot.py`, then `python3 score_pilot.py`. At the measured mean of 21.61 s per request and a maximum of 41.99 s on this 2-vCPU host, twelve requests take roughly four to eight minutes; scaling the fixture is a matter of adding cases, not of buying hardware. The scripts contain absolute workspace paths and post to the default loopback endpoint `http://127.0.0.1:11434`, both documented in the [privacy review](https://github.com/baeseokjae/baeseokjae.github.io/blob/main/research/evidence/ollama-quant-level-tool-call-fidelity-2026/PRIVACY_REVIEW.md) rather than silently rewritten after the fact.

Dates are worth separating. The measurements above are from 2026-11-11 UTC. The registry pages cited here were re-read live on 2026-11-24 between 13:05:48Z and 13:09:43Z, and the local "model not found" state was re-checked in the same window; the article's publication date is 2026-11-24. All inference ran locally, so no API spend was incurred, and any monetary cost of the host itself is outside what this measurement can attribute.
