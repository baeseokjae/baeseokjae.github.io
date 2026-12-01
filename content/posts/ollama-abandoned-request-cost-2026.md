---
title: "Ollama Client Timeout: What Actually Stops When Your Agent Gives Up"
date: 2026-11-22 16:52:00+00:00
lastmod: 2026-11-26 06:43:27+00:00
description: "Measured on ollama 0.20.3 with qwen3:0.6b on one 2-vCPU CPU-only box: when the client closes the socket the generation is cancelled and the retry returns to idle speed (0.79-0.98 s by cell median, against quiet baselines of 0.37-1.02 s), but when the socket is left open the same retry waits 6.20-6.36 s, and behind a live client 11.29-41.19 s. Includes the server-side handler durations, the one-command check and the limits of a single-host run."
draft: false
tags:
  - ollama request timeout
  - ollama client disconnect
  - abandoned request local llm
  - ollama retry queue cost
  - agent turn timeout
  - qwen3 0.6b cpu
  - ollama api streaming
  - local llm latency troubleshooting
cover:
  image: /images/ollama-abandoned-request-cost-2026-presentation.png
  alt: 'Horizontal bar chart of retry wall time in seconds on a log scale for the same 16-token request after seven different first-request outcomes. Idle baseline 0.37 s; socket closed then immediate retry 0.98 s, +1 s 0.79 s, +5 s 0.81 s, +6 s 0.80 s; socket left open with a 96-token generation 6.28 s; socket held open with a 160-token generation while the client reads only the first chunk 11.29 s, and the same arm re-run 41.19 s. No arm drained the stream.'
  caption: 'Retry cost of the same 16-token request · ollama 0.20.3, qwen3:0.6b, 2 vCPU, no GPU · median of 2-3 runs per cell'
schema: "schema-ollama-abandoned-request-cost-2026"
---

Your agent harness logs `timeout after 60s` and moves on. On a hosted API that line means the work was billed and finished somewhere you cannot see. On a local Ollama box it can mean two opposite things: the server stopped the moment the connection died, or the 512-token generation is still running and the retry you are about to send queues behind it. The retry's own latency is what tells you which one happened — and it only tells you if something else is not already competing for the slot.

This article answers one narrow question with a measurement on a single CPU-only host: after a client-side timeout, what is still running on the server, how long does it keep the slot, and what should the harness do instead of retrying immediately. The short answer from this run: closing the TCP connection is a real cancel on ollama 0.20.3, and a client that merely stops reading is not.

## Three cases the timeout log line cannot distinguish

An HTTP timeout is a client-side decision. What the server does next depends on what happened to the connection, and there are three distinct states, not two.

| What the client did | What the server sees | What this run measured |
| --- | --- | --- |
| Raised a read timeout and tore the connection down | The request context is cancelled | Generation stops; the retry runs at idle speed |
| Gave up on the response but kept the socket open | Nothing — the connection is alive | Generation continues; the retry queues behind it |
| Held the connection open with a longer generation (the control) | The first request is still active on the slot | The retry waits for the whole remaining generation |

The first row is the one operators assume, and it is also the one a poorly written harness fails to produce: many HTTP clients treat a read timeout as "stop waiting for bytes" while leaving the connection in the pool. That distinction is the whole mechanism, so the run below measures the closed-socket and socket-left-open arms against the same idle baseline on the same box, plus a held-open control whose first request is simply longer (160 tokens against 96). No arm drains the stream: every arm that keeps the connection open reads one chunk and then stops reading, so a client that keeps consuming its response to the end is not measured here.

## What the server code says should happen

In ollama's `server/routes.go`, the generate handler builds a client and passes the inbound HTTP request's own context into the generation call: `client.Generate(c.Request.Context(), &req, fn)` ([routes.go](https://github.com/ollama/ollama/blob/main/server/routes.go)). The Go standard library documents what that context does on a closed connection: for incoming server requests it "is canceled when the client's connection closes, the request is canceled (with HTTP/2), or when the ServeHTTP method returns" ([net/http request.go](https://raw.githubusercontent.com/golang/go/master/src/net/http/request.go)). So the design intent is clear: a closed socket is a cancellation signal, and the server is expected to act on it.

What the code does not tell you is how quickly that cancellation reaches the sampler, whether the slot frees at the same instant, or what a client that stops reading but keeps the connection open looks like from the server's side. Those are timing questions, and the numbers below come from the run.

## How the measurement was set up

The host is a 2 vCPU, 11 GiB RAM machine with no GPU: `/api/ps` reported `size_vram=0` for the only loaded model. The server is ollama 0.20.3, the version reported by `/api/version` ([release page](https://github.com/ollama/ollama/releases/tag/v0.20.3)), and the model is qwen3:0.6b (id `7df6b6e09427`, 522 MB), already resident before the run started.

Every arm uses the same two prompts at temperature 0. The long prompt asks for 40 numbered facts about the printing press; the short prompt is `Reply with exactly one word: ready` with `num_predict: 16`. The long request streams as NDJSON, so the client can tell "prompt evaluated, generation started" from "request accepted" — in this run the first chunk arrived 1.41-2.27 s after the request. Only then does the arm decide what to do with the socket. The short request is timed end to end afterwards.

There are four arms. The idle baseline sends only the short request. The closed-socket arm shuts the connection down with `shutdown(SHUT_RDWR)` after the first chunk and then retries immediately and at +1 s, +5 s and +6 s — the last delay is past the point where a 48-token generation would have finished on this host. The socket-left-open arm reads the first chunk, then stops reading and keeps the socket open while the retry is timed, with a 96-token generation still in flight. The held-open control does the same thing with a longer generation: it also holds the connection open and reads only the first chunk before timing the retry, while a 160-token generation is still running. Neither arm drains the stream, so the two differ in generation length, not in how much of the response the client consumed.

The control arm is not decoration. Without it, a fast retry is indistinguishable from a probe that never managed to queue anything at all. All scripts are standard-library Python over `http.client`; there is no third-party client in the loop.

## Result 1: a closed socket is a cancel, and the retry costs the baseline

The same 16-token request, measured with nothing else on the server and then immediately after the connection was torn down:

| Arm | Retry wall time (s) | n |
| --- | --- | --- |
| Idle baseline, nothing else running | 0.372 (0.369-0.478) | 3 |
| Closed socket, retry immediately | 0.982 (0.895-1.062) | 3 |
| Closed socket, retry at +1 s | 0.788 (0.773-0.802) | 3 |
| Closed socket, retry at +5 s | 0.807 (0.795-0.813) | 3 |
| Closed socket, retry at +6 s | 0.804 (0.793-1.165) | 3 |

The immediate retry is roughly half a second slower than the idle baseline, and the three later cells agree with each other within 0.02 s while sitting 0.17-0.19 s below the immediate retry. How much of that gap is queueing and how much is the box is answered by the session's own spread: the baseline in the second probe run, taken later in the same session, was 0.535-1.019 s with a median of 0.573 s — a 0.48 s spread on a request that returns in well under a second — and the immediate retry's 0.982 s falls inside that range. The 0.61 s gap between the first baseline and the immediate retry is therefore the same order of magnitude as this box's own run-to-run variation. What is not in that range is the queued arm below: the identical request behind an unread, unclosed stream pays 6.2-6.4 s. Read as a whole, the column says the abandoned generation did not survive the socket close: a 48-token generation that takes 5.425 s end to end at 12.24 tok/s left no residue that a retry could measure.

## Independent check: the server's own handler durations

The client-side timings above are one instrument. The ollama server logs every finished request on its own clock, so the same window was read back from the journal and kept as a plain-text extract.

In the 45 `POST /api/generate` entries covering the run, the closed-socket cells appear at 1.41-2.27 s — the time at which the client closed, not the length the generation would have reached. The baseline requests in the same window are the two groups quoted above: 0.37-0.47 s from the control run and 0.53-1.02 s from the probe2 run. Requests made while the socket was deliberately left open sit at 6.20-6.76 s, and in the held-open control the two 160-token generation handlers ran 12.15 s and 41.97 s while their two 16-token retries logged 11.28 s and 41.18 s. The server's own accounting therefore agrees with the client: for the closed-socket arm the handler returned when the caller left, and for the two arms where the caller stayed, the handler ran to the end.

## Result 2: stop reading but keep the socket open, and the retry pays

The identical experiment with one change — the client stops reading the stream but does not close the connection — produces a completely different retry:

| Arm | First-request length | Retry wall time (s) | n |
| --- | --- | --- | --- |
| Socket left open | 96 tokens | 6.361 / 6.197 | 2 |
| Socket held open, 160 tokens (control) | 160 tokens | 11.285 / 41.193 | 2 |

The open-socket retries land at 6.2-6.4 s, close to the 5.4 s a full 48-token generation takes on this host and matching the 6.20-6.76 s handler durations in the server log for that arm. Nothing was cancelled, because from the server's point of view nothing was cancelled: an open connection is an open request, and the second request waits in line. This is the mechanism behind the report that "the retry took longer than the first attempt" — and it is a client bug, not a server one.

A re-run of the shipped socket-left-open probe on the same host after this correction returned 6.265 s and 6.352 s, against the 6.361 s and 6.197 s above: the same band, twenty minutes later.

The 160-token held-open arm is the same effect with a witness. The two control retries wait 11.29 s and 41.19 s, the second one almost exactly the length of the 160-token generation that was still streaming. The 3.6x spread between those two values is the decode rate on this CPU host varying between runs, which is why the article quotes both values instead of a mean. That control reads only the first chunk on the client side, so it is a "connection held open" witness rather than a drain; the server's own journal settles what happened next: the two generation handlers ran 12.15 s and 41.97 s while their 16-token retries logged 11.28 s and 41.18 s, so the unread stream did not stall the generation.

## What a harness should do

Three changes, in order of how much they matter on this stack.

Close the connection, do not just stop reading. A read timeout on the response object is not a request cancellation. Whatever client the harness uses, the timeout path has to destroy the underlying TCP connection — `req.destroy()` in Node's `http` module, `response.close()` plus a non-pooled session in Python's `requests`, an aborted signal that actually shuts the socket in `httpx`. If the connection goes back into a keep-alive pool after a timeout, the next request reuses a stream the server still considers active.

Retry only after the connection is gone. The closed-socket numbers above say a retry is cheap once the socket is down. If the harness retries on the same pooled connection, it is in the open-socket row and paying 6.3 s for a request that should have cost 0.8 s. If the timeout is enforced with `asyncio.wait_for` around an `httpx` stream without aborting the request, this is exactly what happens.

Check the box before changing the timeout. One command distinguishes "the server is idle, my retry is slow for another reason" from "something is still generating":

```bash
curl -s http://127.0.0.1:11434/api/generate \
  -H 'Content-Type: application/json' \
  -d '{"model":"qwen3:0.6b","prompt":"Reply with exactly one word: ready","stream":false,"options":{"num_predict":16,"temperature":0}}' \
  -w '\nwall=%{time_total}s\n'
```

Run it once when the box is quiet to get your own baseline, then again immediately after a timeout fires. On this host the quiet baselines across the session ran 0.37-1.02 s and a queued retry is 6 s or more, so the two are not close. `/api/ps` alongside it shows whether the model is still resident: in this run `load_duration` stayed between 0.18 s and 0.46 s across twelve retries and the model never left memory, because `keep_alive` defaults to five minutes ([API docs](https://github.com/ollama/ollama/blob/main/docs/api.md)). A cancelled request therefore costs no reload — which removes model loading as an explanation for the slow retry.

## When the retry is slow and nothing was abandoned

If your numbers look like the closed-socket row and the retry is still slow, the cause is elsewhere, and each candidate has a measured page behind it. A second live client or a higher `OLLAMA_NUM_PARALLEL` turns that held-open row into your normal case; that queue is measured in [Ollama concurrent requests and latency](/posts/ollama-concurrent-requests-latency-2026/). A long prompt is paid before the first token arrives, and the arithmetic of prefill plus decode plus tool overhead against a 600 s client timeout is in [the agent turn time budget](/posts/local-agent-turn-time-budget-2026/). A model swap inside the turn costs a load, measured in [keep-alive and model switch latency](/posts/ollama-keep-alive-model-switch-latency-2026/), and a changing prompt prefix costs a cache rebuild, measured in [prompt cache invalidation](/posts/local-agent-prompt-cache-invalidation-2026/). Where the timeout itself is configured on the client side is covered in the [Ollama API integration guide](/posts/ollama-api-local-llm-integration-developer-guide-2026/); if the fix is to shrink the generation instead, [the coding-model comparison](/posts/best-ollama-models-coding-2026/) covers that trade.

One more limit is worth stating plainly: this run never abandoned a request during prompt evaluation. Every abandoned request here had already produced its first chunk, so the measured cancellation happens during decode. A client that times out while a long prompt is still being prefilled is a different case and is not covered by these numbers.

## Limits and what was not tested

One host, one model, CPU only. Decode rate moved between roughly 4 and 12 tok/s across runs, so the absolute seconds are specific to this machine and should not be quoted as an ollama benchmark; the direction — close is cheap, open is not — is what transfers.

`OLLAMA_NUM_PARALLEL` was not set explicitly and could not be read from the server process environment; one runner process was observed. Nothing here should be generalised to `num_parallel` greater than 1, where a cancelled request and a queued one can occupy different slots. Endpoint coverage is narrow in both directions: every abandoned generation was an `/api/generate` request with `stream: true`, while every timed retry was an `/api/generate` request with `stream: false`; `/api/chat`, embeddings and other endpoints were not tested at all. No arm read a stream to completion either, so a client that drains its response to the end is untested. The socket-left-open arm has two repetitions and one generation length, and the HTTP-level detail (RST versus FIN) was not instrumented. Memory beyond `/api/ps` residency was not sampled.

## Reproduce it

The probe scripts, the raw JSONL records, the aggregate summary and the server-log extract are in the site repository under `research/evidence/ollama-abandoned-request-cost-2026/`, published so the numbers above can be re-derived rather than trusted:

- [abandon_probe.py](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ollama-abandoned-request-cost-2026/abandon_probe.py) — closed-socket arm and the +0/+1/+5/+6 s retry cells, standard library only
- [open_socket_probe.py](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ollama-abandoned-request-cost-2026/open_socket_probe.py) — the socket-left-open arm: reads one chunk, stops reading, keeps the socket open, times the retry; 96-token generation, temperature 0
- [control_probe.py](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ollama-abandoned-request-cost-2026/control_probe.py) — idle baseline and the held-open control: reads one chunk, keeps the connection open while a 160-token generation runs, then times the retry
- [probe2.jsonl](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ollama-abandoned-request-cost-2026/probe2.jsonl) — per-request records including `load_duration`, `prompt_eval_duration` and `eval_count`
- [control.jsonl](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ollama-abandoned-request-cost-2026/control.jsonl) and [open_socket.jsonl](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ollama-abandoned-request-cost-2026/open_socket.jsonl) — the control arm and the original socket-left-open records
- [open_socket_recheck.jsonl](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ollama-abandoned-request-cost-2026/open_socket_recheck.jsonl) — a re-run of `open_socket_probe.py` at 17:07Z that returned 6.265 s and 6.352 s
- [summary.json](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ollama-abandoned-request-cost-2026/summary.json) — the aggregates every table cell above is taken from
- [server_journal_generate.txt](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ollama-abandoned-request-cost-2026/server_journal_generate.txt) — the 45 handler-duration lines read back from the ollama journal
- [METHOD.md](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ollama-abandoned-request-cost-2026/METHOD.md) — arm-by-arm procedure, including how the original socket-left-open records were produced

The scripts talk to `127.0.0.1:11434` only and contain no credentials or third-party downloads. Each needs a resident `qwen3:0.6b` and takes a minute or two on this host.

The result that matters for the decision that prompted this piece is small and unglamorous: a client timeout is a cancel on this stack only if the client actually closes the connection, and a harness that leaks the socket pays for the abandoned generation twice — once in the turn that timed out, and again in the retry that queued behind it.
