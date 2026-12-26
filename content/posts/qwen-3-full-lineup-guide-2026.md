---
cover:
  alt: 'Dark cover card reading Qwen 3 Model Guide 2026 — original lineup, six dense
    and two MoE from 0.6B to 235B, native 32,768 versus YaRN 131,072 tokens, KV cache
    per token and what fits your GPU'
  image: /images/qwen-3-full-lineup-guide-2026.png
  relative: false
date: 2026-05-01 00:05:54+00:00
description: 'The original Qwen3 lineup: verified dense and MoE sizes, context limits,
  thinking controls, and memory estimates for local deployment.'
draft: false
lastmod: 2026-12-24T16:26:00+00:00
schema: schema-qwen-3-full-lineup-guide-2026
tags:
- qwen3
- open-source-llm
- ai-models
- local-ai
- mixture-of-experts
title: 'Qwen 3 Model Guide 2026: Original Lineup, Sizes, Context and Memory'
---

Qwen3's original open-weight release is dated 29 April 2025 on the Qwen blog. It contains six dense models and two mixture-of-experts (MoE) models. This guide covers that release only. Later Qwen3 refreshes and the Qwen3.x families have their own cards, sizes and licenses, and a tag name you copy from this page today may not resolve to the checkpoint described here. [Source: Qwen's release announcement](https://qwenlm.github.io/blog/qwen3/).

> **Refresh note — 24 December 2026:** The lineup table still reproduces the launch material, but the context section now separates each dense checkpoint's native window from the launch table's 128K extension figure, and a KV-cache section derives per-token cache size from the published configs, including a decision table you can recompute for your own GPU. The Ollama snapshot was re-read on 24 December 2026. The earlier correction — wrong release year, wrong dense-model count and size range, and advertised context mixed with runtime memory — still applies to versions of this page published before 7 October 2026. A second pass on the same day removed an unverified publication date from the successors note and restated the licence position from each checkpoint's own card metadata.

## The Original Qwen3 Lineup

The launch table prints layer counts and a context value for every checkpoint. Those values are reproduced below as published; the MoE rows also list 128 experts total with 8 activated.

| Model | Architecture | Total / active parameters | Layers | Context in the launch table |
|---|---|---|---|---|
| Qwen3-0.6B | Dense | 0.6B | 28 | 32K |
| Qwen3-1.7B | Dense | 1.7B | 28 | 32K |
| Qwen3-4B | Dense | 4B | 36 | 32K |
| Qwen3-8B | Dense | 8B | 36 | 128K |
| Qwen3-14B | Dense | 14B | 40 | 128K |
| Qwen3-32B | Dense | 32B | 64 | 128K |
| Qwen3-30B-A3B | MoE | 30B total / 3B active | 48 | 128K |
| Qwen3-235B-A22B | MoE | 235B total / 22B active | 94 | 128K |

The launch post states Apache 2.0 for the six dense checkpoints. Every checkpoint in the table declares the same licence on its own card: the repository metadata for all eight returns `apache-2.0` when checked on 24 December 2026, including the two mixture-of-experts cards, [Qwen3-235B-A22B](https://huggingface.co/Qwen/Qwen3-235B-A22B) and [Qwen3-30B-A3B](https://huggingface.co/Qwen/Qwen3-30B-A3B). Read the card for the exact repository and revision you plan to host, because a licence value covers the repository that declares it rather than a family name.

The launch list does not contain a Qwen3-72B. A reference to Qwen2.5-72B in a comparison is a different family, not another row here.

### The 128K column is the extension figure, not the default window

The 32K in the table for 0.6B, 1.7B and 4B is not a placeholder for "128K with extension". Those three checkpoints are advertised at 32K. For the dense 128K rows, the model cards give two numbers rather than one. The [Qwen3-8B model card](https://huggingface.co/Qwen/Qwen3-8B) states 32,768 tokens natively and 131,072 tokens with YaRN; the [Qwen3-32B model card](https://huggingface.co/Qwen/Qwen3-32B) states the same pair. So 128K is one checkpoint in an extended configuration, and 32,768 is the window you get when nothing has been configured.

That distinction changes a memory budget. A reader who sizes a 32B deployment for 128K of context on the strength of the launch table is budgeting for a configuration the runtime may not have enabled, and paying roughly four times the cache of the native window for it. Enabling YaRN is a server-side change to the serving runtime; it is not a property the model turns on by itself, and the runtime you use may ship a shorter default. This revision re-opened the 8B and 32B cards. The 14B card and the remaining dense cards were not re-read in this window, so this page does not assert a native figure for them; treat the launch table value as the published claim and check that checkpoint's card before you rely on it.

Treat both numbers as advertised capacity, not as measured long-context recall. A runtime that accepts a 128K prompt has not been shown to retrieve an instruction placed near the start of one. If your application depends on the long window, test retrieval at the depth you actually use before committing to it.

## Dense and MoE Models: Compute and Memory Are Different Constraints

The active-parameter count estimates how much of the model takes part in computing one token. It says nothing about how many weights you must store. A 30B-total MoE is not a 3B download, and a large model does not become small because few experts fire per token.

The Qwen3-2507 refresh makes the gap easy to see. The [Qwen3-30B-A3B-Instruct-2507 card](https://huggingface.co/Qwen/Qwen3-30B-A3B-Instruct-2507) reports 30.5B parameters in total and 3.3B activated, with 29.9B non-embedding, 48 layers, 128 experts, and 262,144 tokens of native context. The activated figure stayed near the 2025 model's shape; the footprint did not shrink.

Plan separately for weight storage, resident weights, KV cache, temporary buffers and the rest of the application. Offloading moves weights to host memory rather than deleting them, and it changes the latency and throughput trade-off. Do not assume the speed of a dense model with the same active-parameter count without measuring on the hardware you intend to use.

### Weight-only arithmetic for planning

The figures below come from a short arithmetic check: parameters × bits per weight ÷ 8, in decimal GB; the decision table further down converts the 4-bit column to GiB so it can be added to the cache figures. It was computed with Python 3 on 2026-12-24, with no CUDA device and no model weights downloaded. It is a private local author check of the formula, not a published dataset, and it reports no VRAM, bandwidth or throughput result.

| Checkpoint | Parameter count used | 16-bit weights | 4-bit weights |
|---|---|---|---|
| Qwen3-4B | 4.0B (label) | 8.0 GB | 2.0 GB |
| Qwen3-8B | 8.2B (card) | 16.4 GB | 4.1 GB |
| Qwen3-14B | 14.0B (label) | 28.0 GB | 7.0 GB |
| Qwen3-32B | 32.8B (card) | 65.6 GB | 16.4 GB |
| Qwen3-30B-A3B | 30.0B (label, total) | 60.0 GB | 15.0 GB |
| Qwen3-30B-A3B-Instruct-2507 | 30.5B (card, total) | 61.0 GB | 15.3 GB |
| Qwen3-235B-A22B | 235.0B (label) | 470.0 GB | 117.5 GB |

Rows marked "card" use a model-card total; the rest use rounded label sizes. Every row excludes KV cache, activation buffers, tokenizer and framework overhead, and real quantized formats add per-block scales and may mix precisions, so a GGUF file will not match the 4-bit column exactly. The arithmetic is one line, so redo it with your own numbers rather than trusting the table.

The practical consequence: a 14B checkpoint's roughly 28 GB of 16-bit weights cannot fit in a machine with 16 GB of total memory, and a 30B MoE's 60 GB of 16-bit weights does not fit in 64 GB of VRAM once the cache and the rest of the stack are counted. On unified-memory hardware the operating system shares that pool; on a discrete GPU, system RAM and VRAM are separate resources.

## What a Context Window Costs in KV Cache

Weights are the easy half of the budget. The cache that holds attention keys and values is the half that turns a model that "just fits" into one that spills. For these checkpoints the per-token cost follows from three published config fields — layer count, KV head count and head dimension — with no benchmark needed:

```
bytes_per_token = 2 (K and V) × layers × kv_heads × head_dim × bytes_per_element
```

The configs behind the three rows below were fetched from the model repositories on 2026-12-24: [8B config.json](https://huggingface.co/Qwen/Qwen3-8B/raw/main/config.json), [32B config.json](https://huggingface.co/Qwen/Qwen3-32B/raw/main/config.json) and [30B-A3B-Instruct-2507 config.json](https://huggingface.co/Qwen/Qwen3-30B-A3B-Instruct-2507/raw/main/config.json).

| Checkpoint | Layers | KV heads | head_dim | fp16 cache per token | at 8K | at 32,768 | at 131,072 |
|---|---|---|---|---|---|---|---|
| Qwen3-8B | 36 | 8 | 128 | 144 KiB | 1.1 GiB | 4.5 GiB | 18.0 GiB |
| Qwen3-32B | 64 | 8 | 128 | 256 KiB | 2.0 GiB | 8.0 GiB | 32.0 GiB |
| Qwen3-30B-A3B-Instruct-2507 | 48 | 4 | 128 | 96 KiB | 0.8 GiB | 3.0 GiB | 12.0 GiB |

Four assumptions are baked into every cell, and all four matter: the cache is fp16 at two bytes per element; no sliding window is applied (the configs report none); the figure is for a single sequence; and activation buffers, allocator fragmentation and framework overhead are excluded. Concurrency multiplies the cache. Four concurrent 32K sequences on the 32B are about 32 GiB of cache before a single weight is placed, which is why batch size is a memory decision as much as a throughput one.

The same arithmetic, generalised to a model whose config you can read, is walked through in [how to budget VRAM and KV cache for a local LLM](/posts/local-llm-vram-kv-cache-sizing-2026/) — use that page if you want the method for a checkpoint not listed here. What this table gives you is the per-token constant so you can multiply, not a measurement of your GPU.

### A decision table you can recompute

Combining the two halves, using 4-bit weight arithmetic from the table above, fp16 cache, a single sequence and a 2 GiB allowance for everything that is not weights or cache. The 2 GiB is an explicit placeholder for buffers and framework overhead, not a measured figure; if you know your runtime's real overhead, substitute it.

| Checkpoint | 4-bit weights | + KV at 8K | + KV at 32,768 | + KV at 131,072 |
|---|---|---|---|---|
| Qwen3-8B | 3.8 GiB | 4.9 GiB | 8.3 GiB | 21.8 GiB |
| Qwen3-32B | 15.3 GiB | 17.3 GiB | 23.3 GiB | 47.3 GiB |
| Qwen3-30B-A3B-Instruct-2507 | 14.2 GiB | 15.0 GiB | 17.2 GiB | 26.2 GiB |

Add the 2 GiB allowance and the reading is concrete. On a 24 GB card, the 8B at 32,768 tokens lands near 10 GiB and the 30B-A3B-2507 near 19 GiB, while the 32B at 32,768 reaches about 25 GiB and does not fit. On 48 GB, the 32B fits at 32,768 with room to spare but not at 131,072, where the same model needs roughly 49 GiB. The 8B at 131,072 sits just under 24 GiB, which means it fits a 24 GB card only if the rest of your stack stays under the 2 GiB allowance.

These are arithmetic outcomes, not recommendations, and they deliberately stop short of ranking the models. A 0.6B, 1.7B or 4B checkpoint will fit far below every row above; their KV cost is lower still and their cards are the place to confirm the native window. What the table answers is the first question a GPU owner asks — what is the largest context I can hold at a given size — and it answers it for exactly the three checkpoints whose configs were read.

## The Q4 or Q8 Question for Tool Calls

A common plan is to drop to a 4-bit quantisation to make a bigger checkpoint fit a smaller card, then worry about whether tool calls got worse. This site has one bounded measurement on that question: an n=4 CPU pilot on a single 0.6B model that found 2/4 versus 3/4 exact tool names for Q4_K_M and Q8_0 with overlapping Wilson intervals. That is [the Q4 versus Q8 tool-call pilot](/posts/ollama-quant-level-tool-call-fidelity-2026/), and it is the right place to read the caveats.

What it cannot establish is a fidelity ranking for the checkpoints in this guide. One 0.6B model, four cases, overlapping intervals and a CPU-only run do not support a claim about a 32B at 4-bit, and this page does not make one. If tool-call reliability decides your quantisation, hold the model, the prompt set and the runtime constant, run your own cases at both levels, and keep the failures. The decision table above is about whether a model fits at all; quantisation choice on top of that is a separate, measurable question.

## Thinking Controls Depend on the Backend

The original Transformers chat template for Qwen3-8B contains a branch that writes an empty think block when `enable_thinking` is defined and set to false. That is a template-level switch. The `/think` and `/no_think` markers used with the same template are prompt-level switches. Neither is a universal request parameter, and a hosted API may expose something else entirely.

Ollama handles it differently: thinking-capable models emit a `thinking` field that separates the reasoning trace from the final answer, and the available controls are declared per model. `POST /api/show` returns a top-level `thinking` object with the supported `values` and a `default`, and `values: [false]` means the model does not support thinking at all. Query the model you loaded instead of assuming a boolean flag. [Source: Ollama thinking documentation](https://docs.ollama.com/capabilities/thinking.md), which the documentation site serves as Markdown.

Longer reasoning spends more tokens and time and does not guarantee a better answer. For a coding task, judge the patch and its tests, not the explanation of the patch.

## Running an Original Qwen3 Model with Ollama

Ollama's library page is a live surface: the tag you type resolves to whatever artifact the library serves at that moment. On 24 December 2026 the [qwen3 tag list](https://ollama.com/library/qwen3/tags) reported `qwen3:30b` at 19GB with a 256K context window, `qwen3:235b` at 142GB with 256K, `qwen3:32b` at 20GB with 40K, `qwen3:14b` at 9.3GB with 40K, `qwen3:4b` at 2.5GB with 256K, and `qwen3:8b` at 5.2GB with 40K. Those numbers are a single-day observation, not a specification, and the page's download counter read 49M when it was fetched on 24 December 2026.

Note the mismatch worth caring about: the 32B card advertises 32,768 native tokens, while the `qwen3:32b` artifact on that day reported 40K. A tag is a packaging decision by the library, not a synonym for the checkpoint. The `30b` and `235b` tags report 256K and the `4b` tag 256K, which is longer than the 2025 launch values, because they now serve later artifacts under the same name. The `8b` tag also shares its digest with `qwen3:latest`, so "latest" and "8b" are the same artifact on that day rather than two choices.

So pin what you actually ran. Install from the [Ollama download page](https://ollama.com/download), pull an explicit tag, and record the digest:

```bash
ollama pull qwen3:8b
ollama run qwen3:8b
ollama ps
```

The tag list prints a digest beside each tag — `500a1f067a9f` sits next to `qwen3:8b`, `030ee887880f` next to `qwen3:32b`, `ad815644918f` next to `qwen3:30b`, and `359d7dd4bcda` next to `qwen3:4b` — so quote the digest shown for the tag you pulled whenever you compare results, because the tag name alone can resolve to a different artifact later; `ollama ps` shows what is loaded and its CPU/GPU split. Download time and generation speed depend on the artifact, connection and hardware, so no setup-time or tokens-per-second number is claimed here.

A single request, as documented rather than as a performance test:

```bash
curl http://localhost:11434/api/chat -d '{
  "model": "qwen3:8b",
  "messages": [{"role": "user", "content": "Explain a binary search boundary case."}],
  "think": true,
  "stream": false
}'
```

For MoE checkpoints use the exact tag from the list and check which checkpoint it resolves to before you publish results. If you need the April 2025 weights specifically, look for a tag or a Hugging Face revision that still points at them rather than assuming the family name does.

If you want to run one dense checkpoint end to end, the [Qwen3-32B local deployment guide](/posts/qwen-3-32b-local-guide-2026/) walks through that path; for a wider shortlist, see the [Ollama coding model options](/posts/best-ollama-models-coding-2026/).

## Later Refreshes and Families (bounded note)

Two things sit outside the table above and are worth knowing before you quote this page.

Qwen3-2507 is a refresh with separate checkpoints rather than an update to the April files. Of that refresh only Qwen3-30B-A3B-Instruct-2507 was re-opened for this revision, where it reports 30.5B total, 3.3B activated, 48 layers, 4 KV heads and 262,144 native context, and where the card notes that it supports only non-thinking mode. Other 2507 variants, their sizes, their context limits and their dates were not re-verified here, so this page does not state them, and the 262,144 figure should not be carried across the refresh as a family property.

The [Qwen organisation listing](https://huggingface.co/Qwen) also carries later families, including Qwen3.8-27B and a [Qwen3.8-Flash-Next collection](https://huggingface.co/collections/Qwen/qwen38-flash-next) whose page displayed `updated Nov 23` — the collection record reads 2026-11-23T10:47:11Z — when it was fetched on 24 December 2026, while the collection's Qwen3.8-Flash-Next model entry carries a lastModified of 2026-11-07T04:42:40Z. A collection update stamp is not an announcement date, so nothing here should be read as a Qwen3.8 specification.

## How to Choose a Size Without Inventing a Ranking

Work through constraints in this order: does the checkpoint fit in the memory you can dedicate after the OS and the rest of the stack; does its native context cover your prompts without an extension you cannot verify; is the license acceptable for how you redistribute or serve it; does your runtime expose the thinking control you need. Only then compare quality.

For each candidate, save the prompt, the exact checkpoint and digest, the quantization, the runtime version, the configured context and output limits, elapsed time, peak memory and the result. Keep failed runs. Separate first-token delay from completion time, and single-request behaviour from concurrent serving. A smaller model that fits and passes your tests beats a larger one that spills to host memory, and this page makes no claim about which size wins on any benchmark.

## FAQ

### Does every original Qwen3 model have the same context window?

No. The 0.6B, 1.7B and 4B checkpoints are advertised at 32K; the 8B, 14B, 32B and both MoE checkpoints at 128K. For the 8B and 32B, the cards restate that as 32,768 native tokens and 131,072 with YaRN, which requires a runtime setting — so the window you actually get is usually the smaller number.

### Does a low active-parameter count mean low memory use?

No. Active parameters describe compute per token; the stored weights still scale with the total. A 30B-total MoE needs roughly the memory of a 30B dense model for weights alone, and its KV cache depends on its layer and KV-head counts, not on how many experts fire.

### Does `qwen3:30b` still mean the April 2025 MoE model?

Not necessarily. On 24 December 2026 that tag reported 19GB and a 256K context window, which does not match the 2025 launch values. Compare the digest the tag page currently lists against the one you recorded, or pull from a pinned revision.

### Can I get 128K context on an 8B or 32B on a 24 GB card?

Run the arithmetic before you try. At 32,768 tokens the 8B's cache is about 4.5 GiB; at 131,072 it is about 18 GiB, which on a 24 GB card leaves very little for weights and everything else. The 32B needs about 32 GiB of cache at 131,072 tokens alone, so 128K on that checkpoint is a 48 GB-class proposition once weights are counted.

### Is local inference automatically private?

A local model can keep inference on the machine, but tools, remote backends and integrations may still transmit data. Check the whole application and its network behaviour rather than inferring privacy from a model name.

### Where should a team start if it needs agent-grade output?

That is a task-fit question, not a lineup question. The [local coding model task-success notes](/posts/local-coding-model-agent-task-success-2026/) cover how to decide whether a local checkpoint is good enough for agent work, and the [local LLM size and memory guide](/posts/best-local-llm-models-2026/) covers the memory side across families.
