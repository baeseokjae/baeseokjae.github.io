---
title: "A Stalled Local Agent Still Looks Healthy: Detecting Silent Generation Stalls"
description: "A 1,361-token prefill left an Ollama stream byte-silent for 77.98 s and a queued second request waited 12.33 s for its first chunk, so a fixed 30 s 'no token' watchdog kills healthy runs. Four measured runs support a phase split instead: a prompt-sized prefill budget, then a 10 s decode gap, with zero false positives and a true-positive rate that is still unmeasured."
date: 2026-12-03T08:15:00+00:00
lastmod: 2026-12-03T08:15:00+00:00
draft: false
schema: schema-local-agent-stall-watchdog-2026
tags:
  - local agent stall
  - ollama stream timeout
  - agent watchdog
  - silent generation stall
  - prefill versus decode
  - ollama api chat streaming
  - agent cron overlap
  - llm observability
  - phase aware timeout
  - qwen3 local model
cover:
  image: /images/local-agent-stall-watchdog-2026.png
  alt: "Log-scale chart of the longest silence in four local Ollama runs, split into silence before the first token (orange, 0.90 to 77.98 seconds) and the longest gap between decoded chunks (blue, 0.06 to 0.66 seconds). A dashed red line at 30 seconds crosses the healthy 1,361-token prefill bar, and a dashed green line at 10 seconds sits well above every decode gap."
  caption: "Measured silence, not a benchmark: one healthy long prefill is quieter than any stall rule would tolerate. Data: research/evidence/local-agent-stall-watchdog-2026/summary.json."
  relative: false
  hidden: false
images:
  - /images/local-agent-stall-watchdog-2026.png
---

An agent turn against a local model can stop producing tokens and never raise an error. The HTTP stream stays open, the process stays alive, the scheduler sees work in progress, and the turn budget drains in silence. When the next scheduled run starts, it does not fail fast either: it lands in the same queue and both requests now wait on each other's shadow.

Here is the answer this article can defend with measurement. A fixed "no token for N seconds" rule cannot be calibrated safely on a local model, because most of a request's silence is legitimate. In four runs on a CPU-only Ollama 0.20.3 server, a healthy 1,361-token prompt produced 77.98 s of byte-silence before its first chunk, and a second request queued behind an active generation waited 12.33 s before its first chunk. A 30 s rule false-positived on 1 of those 4 runs — every long-prompt run — and a 10 s rule on 2 of 4. What survives is a phase split: a prefill budget sized from the prompt token count, then a much tighter decode-gap budget armed only when the first token arrives. On the same four runs that split produced zero false positives, with the 10 s decode budget sitting 15.2x above the worst observed decode gap. It has not been validated against a real stall, and the last section is explicit about why.

## The failure mode: silence that no component classifies

The client holds an open chunked response and a socket that has sent nothing for a minute. Nothing in that state distinguishes "the model is still reading a large prompt" from "the runtime died holding the slot" from "this request is second in line." An agent supervisor that watches for process exit sees a healthy child; a watchdog that watches for HTTP errors sees a 200. The only signal available is time, which is why operators reach for a constant — and why the constant is the thing that breaks.

`keep_alive` makes the second half of the problem worse. Ollama keeps a model resident for [5 minutes by default](https://docs.ollama.com/faq), so a stalled turn does not release memory and the next cron tick queues behind it instead of reusing a free server. The `/api/ps` snapshot taken right after the runs below reported `expires_at` 2026-12-03T06:59:22Z against a last request near 06:54:22Z, which is that default doing its job.

## What a fixed threshold does to healthy runs

Four single-shot streaming requests were issued to `/api/chat` on one localhost server: a small baseline, a long prompt built to push prefill into the tens of seconds, and a pair of overlapping requests to create a queue. Every NDJSON line was timestamped. "Silence before first chunk" is the time from request write to the first byte; "longest decode gap" is the largest delta between consecutive chunks after that.

| Run | Prompt tokens | Decoded tokens | Silence before first chunk | Longest decode gap |
| --- | --- | --- | --- | --- |
| baseline, small prompt | 20 | 40 | 6.10 s | 0.66 s |
| long prompt (1,361 tokens) | 1,361 | 6 | 77.98 s | 0.13 s |
| follower behind an active run | 20 | 12 | 12.33 s | 0.06 s |
| head of the overlapping pair | 22 | 200 | 0.90 s | 0.12 s |

The long-prompt run is healthy by every other measure. Its final chunk reports `done_reason: "length"`, `prompt_eval_count: 1361`, `prompt_eval_duration: 77501051332` nanoseconds, and a 78.37 s total; the model read the whole prompt at roughly 17.6 tokens per second and then decoded normally. The 77.98 s gap is prefill, not failure. Any rule that fires at 30 s or below kills it: 1 of 4 runs, which is 100% of the long-prompt runs in this sample. At 10 s the follower's 12.33 s queue wait is caught too, so the rule false-positives on half the sample.

The absolute seconds are the least portable part of this. They come from one 2-vCPU shared host running other agent work, with `qwen3:0.6b` (Q4_K_M) loaded entirely in system memory — `/api/ps` reported `size_vram: 0`. On faster hardware the prefill shrinks. What does not shrink is the ratio: in these runs the decode gaps never exceeded 0.66 s while pre-silence reached 12–78 s, two orders of magnitude apart.

## What the stream reports, and when

Ollama's [`POST /api/chat`](https://raw.githubusercontent.com/ollama/ollama/main/docs/api.md) is a streaming endpoint that emits a series of NDJSON objects and, when `stream` is false, a single object. The statistics live in the terminating object only: `done_reason`, plus `total_duration`, `load_duration`, `prompt_eval_count`, `prompt_eval_duration`, `eval_count` and `eval_duration`, all in nanoseconds. That is enough to attribute a completed request after the fact — this run used `prompt_eval_duration` to prove the 77.98 s was prefill — but it is useless to a live watchdog, which sees those counters only when the request it wanted to kill has already ended.

Neither does the model inventory help during the wait. `/api/ps` returns loaded-model facts — `name`, `model`, `size`, `digest`, `details`, `expires_at`, `size_vram` — and the 0.20.3 response here also carried `context_length: 4096`. There is no per-request, phase or queue field in that schema. A loaded model at `size_vram: 0` tells you inference is on CPU; it does not tell you which of two open streams is decoding.

So the client is left with one usable signal, arrival time, and it has to interpret arrival time differently before and after the first token.

## Why a queue wait is legitimate silence

The follower's 12.33 s was not a fault either. Ollama's documentation states that for a given model, parallel request processing depends on available memory, and that if memory is insufficient "all new requests will be queued until the new model can be loaded" with queued requests processed in order. `OLLAMA_NUM_PARALLEL` defaults to 1 on backends other than MLX on Metal, and the server only rejects with a 503 overloaded error once `OLLAMA_MAX_QUEUE` — default 512 — is exceeded. Under those defaults, a second agent turn on a single-model server is *supposed* to be silent for the length of the request ahead of it.

That bounding is what makes a prefill/queue budget defensible at all: silence during the wait is bounded by the head request's duration plus the queue depth, not unbounded. It also means a queue wait cannot be separated from a stall by timing alone. A 12 s decode-gap budget would have killed the follower; a 12 s budget armed only after its first token would not.

The queueing mechanism itself was inferred from the documented defaults rather than instrumented: this run overrode neither `OLLAMA_NUM_PARALLEL` nor `OLLAMA_MAX_QUEUE`, and it did not read server logs, so no claim is made that the slot state was observed directly.

## The phase split: two budgets, one threshold each

The detector that follows from the measurements does three things.

1. **Before the first token**, compute a ceiling from the prompt itself. Take the prompt token count (from your tokenizer, or a conservative characters/4 estimate) and divide by a prefill floor you are willing to defend — not the fast number you hope for. At the observed 17.6 tokens/s, 1,361 prompt tokens cost 77.5 s; a 5 tokens/s floor would have allowed 272 s for the same prompt, and adding a 30 s startup allowance gives a ~302 s prefill budget. This is deliberately loose: the cost of a false positive here is a killed healthy run.
2. **At the first chunk**, arm a decode budget of seconds, not minutes. The worst decode gap across the four runs was 0.66 s; 10 s leaves a 15.2x margin and stays inside the 12.33 s queue wait that a single flat threshold would have tripped.
3. **On expiry**, record the phase, the elapsed silence, the prompt token count and the model digest, then cancel the request and let the retry policy decide what happens next.

```python
def phase_aware_watchdog(prompt_tokens: int,
                         prefill_floor_tps: float = 5.0,
                         startup_grace_s: float = 30.0,
                         decode_budget_s: float = 10.0):
    prefill_budget = prompt_tokens / prefill_floor_tps + startup_grace_s
    silent = 0.0            # seconds since the last byte
    first_token_seen = False
    while True:
        if not first_token_seen:
            if silent > prefill_budget:
                return "stall_before_first_token"
        elif silent > decode_budget_s:
            return "stall_during_decode"
        chunk = read_with_timeout(silent_deadline())
        if chunk is None:
            continue
        silent = 0.0
        if chunk.get("message") is not None:
            first_token_seen = True
```

The decode budget is the only constant that survived measurement, and even it is a margin over four healthy runs, not a validated cut-off. Treat the 10 s as a starting value to be re-derived on your own hardware from your own gap distribution, not as a number to copy.

## What to kill when the budget expires

Cancel the request, not the daemon. Unloading a shared model or restarting `ollama serve` punishes every other agent on the box and, with `keep_alive` at its default, the model would have to be reloaded from disk before the next turn can start. Closing the client socket is enough to free the slot the stalled turn held, and it leaves the resident model in place for the retry.

Then write down enough to compare the next occurrence: the run label, prompt token count, seconds of silence, phase at expiry, model name and digest, and whether a second request was in flight. The `/api/ps` snapshot belongs in that record too — `size_vram` and `expires_at` are the two fields that tell you whether the box was oversubscribed at the time.

## Replaying the traces without a model

The four per-chunk timestamp series, the `/api/ps` snapshot and the method record ship with this article, so the gap statistics can be recomputed on a laptop with no model installed:

- [`summary.json`](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/local-agent-stall-watchdog-2026/summary.json) — per-run first-chunk time, gap median/p95/max, chunk counts and final counters
- [`raw_long_prefill.json`](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/local-agent-stall-watchdog-2026/raw_long_prefill.json) — the 77.98 s case, chunk by chunk
- [`raw_queued_follower.json`](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/local-agent-stall-watchdog-2026/raw_queued_follower.json) — the 12.33 s queue wait
- [`raw_baseline.json`](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/local-agent-stall-watchdog-2026/raw_baseline.json) and [`raw_queue_head.json`](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/local-agent-stall-watchdog-2026/raw_queue_head.json) — the 0.66 s and 0.12 s decode cases
- [`raw_ps_after.json`](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/local-agent-stall-watchdog-2026/raw_ps_after.json) — the `/api/ps` response
- [`method.md`](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/local-agent-stall-watchdog-2026/method.md) — workloads, instrument behaviour and the false-positive arithmetic

One caveat about what the fixtures contain: the instrument recorded each chunk's timestamp and content length, and the content length was 0 for every chunk. The number of stream lines is within one of `eval_count` in every run — 39 for 40 eval tokens, 5 for 6, 11 for 12 and 199 for 200 — because the terminating NDJSON line carries the done counters and no token. The files therefore support cadence analysis, not token-content analysis. Replaying them reproduces the gap statistics in the table; it does not reproduce the text.

## What this does not establish

No genuine stall was induced. The `ollama serve` process on this host runs as the user `ollama` (pid 1029915) and this run had no signal permission over it, so the deterministic experiment — `SIGSTOP` the runner mid-decode, confirm the stream stays open with no bytes, verify that the decode budget fires — was not performed. There is therefore no measured true-positive rate, and the kill policy above is design guidance rather than a validated procedure.

The rest of the sample is similarly narrow: one request per workload on a shared 2-vCPU host with concurrent agent load, a single model (`qwen3:0.6b`, Q4_K_M), CPU-only inference, localhost transport, no repetition, and no server-log inspection. All four runs ended on a client-side `num_predict` cap with `done_reason: "length"`, so natural end-of-generation is not in the sample either. The 77.98 s figure will not reproduce on faster hardware; the durable claims are the phase structure, the ratio between decode gaps and pre-token silence, and the fact that the completion counters arrive too late to classify an ongoing wait.

If your long-prompt runs trip a decode-gap budget while still emitting, the split is wrong for your workload and the number should go up. If a stalled run's silence stays below a prompt-sized budget, the budget is too generous and the false-negative mode is what you need to measure next — that is the experiment this article has not run.

Two adjacent pieces frame the rest of the problem. [A wall-clock turn budget](/posts/local-agent-turn-time-budget-2026/) bounds how long a whole turn may take, which is a different control: a turn budget kills a healthy run only when it is set below that run's prefill duration. The linked article's own example uses a 600 s per-request budget, so its 148.19 s turn fits inside that budget comfortably. This detector is what lets you keep a generous turn budget without keeping a dead one. [The server-side latency measurement](/posts/ollama-concurrent-requests-latency-2026/) covers what happens inside the queue, while [concurrent agent sessions](/posts/local-llm-concurrent-agent-sessions-2026/) explains why a second scheduled run joins that queue instead of failing. [Repeatability of tool calls](/posts/agent-tool-call-repeatability-2026/) is the other half of a healthy turn — a run that produces tokens but repeats the same call is a different failure, and a watchdog that counts bytes will not see it. [Local observability](/posts/agent-doctor-local-observability/) is where these counters belong once they exist.
