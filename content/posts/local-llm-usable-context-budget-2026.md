---
cover:
  alt: 'Estimated f16 KV cache per token at full retention from GGUF headers: Qwen3-8B 144 KiB and Qwen3-32B 256 KiB. Not measured VRAM.'
  image: /images/local-llm-usable-context-budget-2026.png
  relative: false
date: 2026-12-28T08:51:08+00:00
lastmod: 2026-12-28T08:51:08+00:00
title: 'Local LLM context: estimate num_ctx from a GGUF file'
description: 'Estimate KV cache per token from a GGUF header, compare five models on 8–64 GiB cards and choose a trial context setting for Ollama or llama.cpp.'
draft: false
schema: schema-local-llm-usable-context-budget-2026
tags: [local LLM, KV cache, context window, GGUF, llama.cpp, Ollama, VRAM, Qwen3]
---

On a 24 GiB card, try **`num_ctx 12288`** for Qwen3-32B Q4_K_M before you try 32,768. The [GGUF file](https://huggingface.co/bartowski/Qwen_Qwen3-32B-GGUF/resolve/533fbb1ae5f2ce96c9171acc169e1f68f9352eca/Qwen_Qwen3-32B-Q4_K_M.gguf) gives the dimensions for an estimated 256 KiB of f16 KV cache per token. The advertised window tells you how long a conversation the model supports, not how much memory to set aside.

At 32,768 tokens the cache alone costs 8 GiB. Add the 18.405 GiB file and you're already over 24 GiB. At 12,288 tokens the cache costs 3 GiB, leaving **1.595 GiB** after a further 1 GiB reserve. That's a starting point for one conversation. No GPU run validated these estimates.

## Check your file offline

Save the [Python reader](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/local-llm-usable-context-budget-2026/gguf_kv_probe.py) beside your model. Replace `model.gguf` with its filename. The reader uses Python 3's standard library and never sends your file anywhere.

```sh
python3 -B gguf_kv_probe.py model.gguf --card 24 --reserve 1 --trial 12288
```

Read `trial_margin_gib` under `f16`. A negative number means the trial exceeds the memory budget. If `above_cap` is true, shorten the context even if the margin is positive. Count chat history, tool results and the reply toward that limit. For example, allowing 2,048 tokens for an answer leaves 10,240 for everything else in a 12,288-token session.

In an [Ollama session](https://raw.githubusercontent.com/ollama/ollama/main/docs/faq.mdx), enter `/set parameter num_ctx 12288` with the matching model loaded. In [llama.cpp's server](https://raw.githubusercontent.com/ggml-org/llama.cpp/master/tools/server/README.md), use `-c 12288 -np 1 -ctk f16 -ctv f16` for one slot with f16 keys and values. Check the runtime log for the allocated context, cache type and device placement. In Ollama, `ollama ps` also shows the processor split.

Run a representative long prompt and generate the full reply you need. Check for truncation, peak device memory and unexpected CPU placement. If memory runs short, retry at 8,192, which frees another GiB in this example. If the prompt itself is too long, split the document first. When [serving several agents on one model](/posts/local-ai-agents-guide-2026/), budget for simultaneous sequences: two independent 12,288-token caches at this rate cost 6 GiB. Ollama documents how parallel requests increase context allocation. Don't assume each server slot gets the entire configured context.

## Which model leaves more room on 16 GiB?

[Mistral Small 3.1](https://huggingface.co/mistralai/Mistral-Small-3.1-24B-Instruct-2503/raw/main/README.md) advertises 128K, well above [Qwen3-8B's native 32,768](https://huggingface.co/Qwen/Qwen3-8B/raw/main/README.md). On 16 GiB the order reverses. Mistral's 13.3495 GiB file leaves only 1.6505 GiB after the reserve, enough for an estimated **10,816 tokens**. Qwen3-8B leaves 10.3175 GiB and reaches its 32,768 cap. Even with reserves of 0 or 2 GiB, Mistral gets 17,370 or 4,263 while Qwen stays at 32,768.

The table gives **capped token estimates** for one sequence with f16 keys and values. Each column is a memory budget in GiB (2³⁰ bytes). Assume the whole Q4_K_M file occupies device memory, reserve 1 GiB for other allocations and retain every layer's cache. Zero means the file plus reserve exhausts the budget under those assumptions.

| Model | 8 | 12 | 16 | 24 | 48 | 64 |
|---|---:|---:|---:|---:|---:|---:|
| Qwen3-8B | 16,875 | 32,768 | 32,768 | 32,768 | 32,768 | 32,768 |
| Qwen3-32B | 0 | 0 | 0 | 18,821 | 32,768 | 32,768 |
| Qwen3-30B-A3B | 0 | 0 | 0 | 32,768 | 32,768 | 32,768 |
| gpt-oss-20b¹ | 0 | 3,792 | 91,173 | 131,072 | 131,072 | 131,072 |
| Mistral Small 3.1 24B | 0 | 0 | 10,816 | 63,245 | 131,072 | 131,072 |

¹ The [gpt-oss-20b config](https://huggingface.co/openai/gpt-oss-20b/raw/6cee5e81ee83917806bbde320786a8fb61efebee/config.json) alternates 12 full-attention layers with 12 sliding layers. Charging all 24 for every token overstates storage if the runtime keeps only the last 128 positions in sliding layers. At 32,768 tokens that policy would cost about 0.753 GiB of f16 payload instead of 1.5 GiB. The table assumes full retention for comparison, not a particular backend's allocation policy.

Use the [Qwen3 size and memory guide](/posts/qwen-3-full-lineup-guide-2026/) to distinguish the dense 32B model from 30B-A3B. All three Qwen files here say 32,768, even though their configs list 40,960 positions. This calculation uses the files without YaRN extension. A memory estimate also says nothing about recall near the end of a document; see [advertised versus effective context windows](/posts/llm-context-window-comparison-2026/).

## Why the cap changes the comparison

The [GGUF metadata fields](https://raw.githubusercontent.com/ggml-org/ggml/master/docs/gguf.md) give the layer count, KV head count and key and value widths. A token stores a key and a value for each KV head in each retained layer. For the 32B file that's 64 layers × 8 KV heads × (128 + 128) elements × 2 bytes = 262,144 bytes per token, or 250 MiB per 1,000 tokens. Using its 64 query heads instead of 8 KV heads would overcount eightfold.

```text
cache bytes = max(0, (card GiB - reserve GiB) × 2^30 - file bytes)
raw tokens  = floor(cache bytes / bytes per token)
estimate    = min(raw tokens, GGUF context length)
```

Here is the intermediate arithmetic at **24 GiB**. The cost column is f16 KiB per token. Raw tokens express the cache budget in token units, even when the model can't use that many. Calculations use exact file bytes before rounding.

| Model | KiB | Cache GiB | Raw tokens | Capped |
|---|---:|---:|---:|---:|
| Qwen3-8B | 144 | 18.318 | 133,384 | 32,768 |
| Qwen3-32B | 256 | 4.595 | 18,821 | 18,821 |
| Qwen3-30B-A3B | 96 | 5.647 | 61,684 | 32,768 |
| gpt-oss-20b¹ | 48 | 12.174 | 265,936 | 131,072 |
| Mistral Small 3.1 24B | 160 | 9.651 | 63,245 | 63,245 |

After caps, gpt-oss-20b gets 131,072 / 63,245 ≈ **2.07×** the Mistral estimate. Qwen3-8B gets 32,768 / 18,821 ≈ **1.74×** the 32B estimate. Neither ratio measures throughput or successful retrieval.

The 1 GiB reserve is an adjustable assumption for buffers and other device use. Even the raw ranking can change: with no reserve, 30B-A3B leads Mistral 72,607 to 69,799. With 1 GiB it trails 61,684 to 63,245. Mistral leads after caps in both cases. For Qwen3-32B, raising the reserve to 2 GiB drops the estimate to 14,725, below a 16,384 trial but still above 12,288.

Weight quantization and cache precision are separate choices. [GGML's q8_0 block](https://raw.githubusercontent.com/ggml-org/llama.cpp/master/ggml/src/ggml-common.h) stores 32 values plus a two-byte scale in 34 bytes. With both caches in that format, the 32B payload falls to 139,264 bytes per token before padding. Check backend support and output quality before relying on that saving. The file size itself is a proxy: placement, alignment and runtime buffers can change [weights-only memory estimates](/posts/best-local-llm-models-2026/). For a larger model, compare the [70B cache calculation](/posts/local-llm-rig-cost-payback-2026/).

## Reproduce the estimates

Download the [table generator](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/local-llm-usable-context-budget-2026/kv_budget_table.py), [fixture tests](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/local-llm-usable-context-budget-2026/test_budget.py) and reader into one directory. The [generated JSON](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/local-llm-usable-context-budget-2026/kv_budget_table.json) includes both precisions and a 16,384-token comparison trial. The [method and run record](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/local-llm-usable-context-budget-2026/how-to-reproduce.md) explains the header checks and limits.

```sh
python3 -B test_budget.py
python3 -B kv_budget_table.py
python3 -B kv_budget_table.py --reserve 2 --output reserve2.json
```

The reader supports single-file, little-endian GGUF v2 and v3 with explicit, uniform head dimensions for the architectures here. It reads metadata, not tensor contents. The generator uses saved header fields and file sizes, so you can rebuild the tables without downloading weights.

Each row below links a specific Q4_K_M download and the matching upstream geometry. All five headers agree with the configs on layers, attention heads, KV heads and head width. Compare your complete file's SHA-256 with the repository's LFS digest before using its row. The checks here covered byte ranges, not whole-file downloads.

- [Qwen3-8B](https://huggingface.co/bartowski/Qwen_Qwen3-8B-GGUF/resolve/0b69f75b7472688e6808490aa2b85efdb81b5ce7/Qwen_Qwen3-8B-Q4_K_M.gguf) ([config](https://huggingface.co/Qwen/Qwen3-8B/raw/b968826d9c46dd6066d109eabc6255188de91218/config.json), [LFS listing](https://huggingface.co/api/models/bartowski/Qwen_Qwen3-8B-GGUF?blobs=true)): `54fffa050078e984116639c83dfb64b5aa6d4cd474e018b076777c632bbccccd`
- [Qwen3-32B](https://huggingface.co/bartowski/Qwen_Qwen3-32B-GGUF/resolve/533fbb1ae5f2ce96c9171acc169e1f68f9352eca/Qwen_Qwen3-32B-Q4_K_M.gguf) ([config](https://huggingface.co/Qwen/Qwen3-32B/raw/9216db5781bf21249d130ec9da846c4624c16137/config.json), [LFS listing](https://huggingface.co/api/models/bartowski/Qwen_Qwen3-32B-GGUF?blobs=true)): `e41ec56ddd376963a116da97506fadfccb50fb402bb6f3cb4be0bc179a582bd6`
- [Qwen3-30B-A3B](https://huggingface.co/bartowski/Qwen_Qwen3-30B-A3B-GGUF/resolve/46f17e079cba70b04390bef39b57d2783e9fd015/Qwen_Qwen3-30B-A3B-Q4_K_M.gguf) ([config](https://huggingface.co/Qwen/Qwen3-30B-A3B/raw/ad44e777bcd18fa416d9da3bd8f70d33ebb85d39/config.json), [LFS listing](https://huggingface.co/api/models/bartowski/Qwen_Qwen3-30B-A3B-GGUF?blobs=true)): `a015794bfb1d69cb03dbb86b185fb2b9b339f757df5f8f9dd9ebdab8f6ed5d32`
- [gpt-oss-20b](https://huggingface.co/unsloth/gpt-oss-20b-GGUF/resolve/d449b42d93e1c2c7bda5312f5c25c8fb91dfa9b4/gpt-oss-20b-Q4_K_M.gguf) ([config](https://huggingface.co/openai/gpt-oss-20b/raw/6cee5e81ee83917806bbde320786a8fb61efebee/config.json), [LFS listing](https://huggingface.co/api/models/unsloth/gpt-oss-20b-GGUF?blobs=true)): `c27536640e410032865dc68781d80a08b98f8db5e93575919af8ccc0568aeb4f`
- [Mistral-Small-3.1-24B](https://huggingface.co/unsloth/Mistral-Small-3.1-24B-Instruct-2503-GGUF/resolve/d63ca9416f5db4f54a78145fb9a025317a57289f/Mistral-Small-3.1-24B-Instruct-2503-Q4_K_M.gguf) ([config](https://huggingface.co/mistralai/Mistral-Small-3.1-24B-Instruct-2503/raw/6422280d08bb8453a133c022ef110d6fdef41559/config.json), [LFS listing](https://huggingface.co/api/models/unsloth/Mistral-Small-3.1-24B-Instruct-2503-GGUF?blobs=true)): `6d670773c3908584349d41a5048d1472226b593c881fd394e8ac196c802e81e2`
