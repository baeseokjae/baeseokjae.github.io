---
title: "Best local LLMs for 8, 16 or 24 GiB of VRAM"
description: "Try Qwen3.5 4B at 8 GiB, Gemma 4 12B at 16 GiB or Qwen3.8 27B Q4 at 24 GiB. These picks use file sizes, not measured GPU memory."
date: 2026-05-06 12:04:16+00:00
lastmod: 2026-12-30T15:53:50+00:00
draft: false
schema: schema-best-local-llm-models-2026
tags: [local LLM, Ollama, Qwen, Gemma, AI hardware]
cover:
  image: /images/best-local-llm-models-2026.png
  alt: "Qwen3.8 27B model and projector files: Q4 at 16.52 GiB falls below a 21 GiB example budget, while Q8 at 27.92 GiB exceeds it."
  relative: false
  hidden: false
  hiddenInSingle: false
---

For short chats on an 8 GiB graphics card, start with **Qwen3.5 4B**. For document work on 16 GiB, try **Gemma 4 12B**. On 24 GiB, try **Qwen3.8 27B Q4** if a smaller model misses details you need. The Q8 version of that same model exceeds 24 GiB before you even add the conversation.

## Which Ollama tag should you download?

These are first choices for one user trying to keep the model on a discrete GPU. The December 30, 2026 comparison uses Ollama's file listings. It doesn't measure speed, answer quality or peak memory.

| VRAM | Exact tag | Download layers |
|---|---|---:|
| 8 GiB | [qwen3.5:4b-q4_K_M](https://ollama.com/library/qwen3.5:4b-q4_K_M) | [3.324 GB](https://registry.ollama.ai/v2/library/qwen3.5/manifests/4b-q4_K_M) |
| 16 GiB | [gemma4:12b-it-qat](https://ollama.com/library/gemma4:12b-it-qat) | [7.151 GB](https://registry.ollama.ai/v2/library/gemma4/manifests/12b-it-qat) |
| 24 GiB | [qwen3.8:27b-q4_K_M](https://ollama.com/library/qwen3.8:27b-q4_K_M) | [17.742 GB](https://registry.ollama.ai/v2/library/qwen3.8/manifests/27b-q4_K_M) |

The links in the last column open Ollama's manifests, the lists of files behind each tag. Add the sizes of all layers and divide by a billion for decimal GB. A local copy of a layer can reduce the actual transfer. Check the manifest again before a large download because tags can change.

For memory planning, count just the model and its companion projector, even if your task uses only text. Divide their combined bytes by 1,073,741,824 for GiB. That gives **3.10, 6.66 and 16.52 GiB** respectively. I set aside 3 GiB on each card for the runtime, context cache and other GPU use. That's a planning assumption. A long document or multiple sessions may need more.

**Why Gemma on 16 GiB?** It leaves 6.34 GiB after that reserve. If your task is text reasoning, [gpt-oss:20b](https://ollama.com/library/gpt-oss:20b) is another candidate, but its [MXFP4 model layer](https://registry.ollama.ai/v2/library/gpt-oss/manifests/20b) takes about 12.85 GiB on disk. That leaves only 0.15 GiB against the same 13 GiB budget. I'd try Gemma first if keeping a whole document in context matters.

**On a shared-memory laptop**, the operating system and your other apps draw from the same pool. Suppose you leave 6 GiB for them and runtime overhead. On a 16 GiB laptop that leaves 10 GiB, enough on paper for Gemma but not the gpt-oss file. At 32 GiB, a 26 GiB budget puts Qwen3.8 Q4 on the shortlist. If you see heavy swapping with your usual apps open, step down a size.

## Why Q4 and Q8 change the 24 GiB decision

With 3 GiB set aside, the files have a 21 GiB budget. Compare the two builds of Qwen3.8 27B:

- [Q4_K_M manifest](https://registry.ollama.ai/v2/library/qwen3.8/manifests/27b-q4_K_M): add 16,810,714,464 model bytes and 931,146,016 projector bytes. That's 16.52 GiB, leaving 4.48 GiB inside the budget.
- [Q8_0 manifest](https://registry.ollama.ai/v2/library/qwen3.8/manifests/27b-q8_0): add 29,047,084,384 model bytes and the same 931,146,016 projector bytes. That's 27.92 GiB. Even without the projector, the [Q8 build](https://ollama.com/library/qwen3.8:27b-q8_0) needs 27.05 GiB just to store the model file.

That rules out Q8 for this full-GPU estimate. You could split the work between CPU and GPU if the longer wait is acceptable. The file comparison can't tell you whether Q8 would improve an answer.

A newer release doesn't necessarily fit either. [Qwen's December 7 update](https://huggingface.co/Qwen/Qwen4-35B-A3B) changed the multi-token prediction module without changing the main weights. The [Qwen4 35B-A3B Q4 build](https://ollama.com/library/qwen4:35b-a3b-q4_K_M) has a [33.60 GiB model file](https://registry.ollama.ai/v2/library/qwen4/manifests/35b-a3b-q4_K_M). If two downloads with similar names differ sharply in size, [check the quantization behind the tag](/posts/ollama-tag-quant-bits-per-weight-audit-2026/) before choosing.

## Try one task with a known answer

With Ollama installed, use the [Ollama CLI](https://docs.ollama.com/cli) to start the small candidate. Substitute the exact tag from your row if you prefer.

```bash
ollama run qwen3.5:4b-q4_K_M
```

Give it a short note: "Order A17 ships Friday. Correction: A17 ships Tuesday. Order B20 still ships Friday." Ask for the final shipping day of each order and the sentence that changed A17. A useful answer keeps B20 on Friday and quotes the Tuesday correction.

Now put the original dates near the start of a document as long as your usual input, with the correction near the end. Ask again in a fresh chat. Record the answer and time to completion for each candidate. If both get it right, use the smaller one unless the larger one earns its extra memory on harder examples from your work.

For code, use a failing test in a disposable checkout instead. Keep the same starting revision and check for regressions. If you already use [Qwen2.5-Coder 7B](https://ollama.com/library/qwen2.5-coder:7b), keep it as a baseline and [compare coding models on the same repository task](/posts/best-ollama-models-coding-2026/).

## When a short prompt works but a full document fails

Run `ollama ps` in another terminal while the model is loaded. Record the PROCESSOR split and allocated CONTEXT alongside the model ID and Ollama version.

- If you want GPU-only operation but see a CPU split, lower the slider in [Ollama's context settings](https://docs.ollama.com/context-length) only if your prompt and reply will still fit. Reload the model, repeat the same prompt and run `ollama ps` again. Compare PROCESSOR and CONTEXT with your first reading. If you need the full context, try a smaller model instead.
- If the model misses the first date, don't assume it forgot. [Check whether Ollama dropped part of the prompt](/posts/ollama-silent-context-truncation-2026/) before switching models. A wrong answer alone doesn't prove truncation.

The [Qwen3 example of estimating context from a GGUF header](/posts/local-llm-usable-context-budget-2026/) shows how cache size affects the calculation. Its reader doesn't support any of the three picks above.

## What stays local?

[Ollama's FAQ](https://docs.ollama.com/faq) describes how to disable cloud features with `OLLAMA_NO_CLOUD=1` and restart Ollama. Check the client separately for remote search, logging and file uploads before using private documents. Running the model on your computer doesn't establish what a connected app sends elsewhere.

## Is a bigger GPU worth buying?

Suppose an API charged $2 per million input tokens and $10 per million output tokens in US dollars. Four million in and one million out would cost $18 per month (4 × $2 + $10). At 40 million in and 10 million out, that becomes $180. These hypothetical rates exclude tools, storage and discounts.

Only count API work the local model can replace at acceptable quality. If you still send long documents to the API, exclude them from expected savings before you [compare hardware payback and electricity costs](/posts/local-llm-rig-cost-payback-2026/).

## Correction to the original model list

On October 7, 2026, this guide corrected [Llama 3.3](https://ollama.com/library/llama3.3:70b) from 8B to 70B and [Mistral Small 3](https://mistral.ai/news/mistral-small-3/) from 7B to 24B. It also removed the unsupported speed table and revised the privacy and cost claims.

For older downloads, [Phi-4](https://huggingface.co/microsoft/phi-4) is 14B and [full DeepSeek-R1](https://huggingface.co/deepseek-ai/DeepSeek-R1) has 671B total parameters. Its smaller distills are separate models. The [original Qwen3 lineup](/posts/qwen-3-full-lineup-guide-2026/) also has its own size names, distinct from the Qwen3.5 and Qwen3.8 tags above.
