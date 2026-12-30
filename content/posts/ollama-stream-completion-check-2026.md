---
title: 'Ollama Returned HTTP 200. Did the Stream Finish?'
description: 'Decide when to save an Ollama chat reply. Check done and done_reason, then replay five streams that show how partial text can slip into chat history.'
date: 2026-12-29T06:25:37+00:00
lastmod: 2026-12-29T06:25:37+00:00
draft: false
tags: ["Ollama", "streaming", "NDJSON", "Python", "local LLM"]
schema: schema-ollama-stream-completion-check-2026
cover:
  image: /images/ollama-stream-completion-check-2026.png
  alt: 'Ollama chat history after HTTP 200 and a clean read: save a normal stop, flag a length limit, discard a reply without done: true.'
  hidden: false
  hiddenInSingle: false
  relative: false
---

Keep the text on screen provisional until Ollama sends `done: true`. Then check `done_reason` separately. For a plain text reply, I’d add the assistant turn to the next request only after the body finishes without errors and the reason is `stop`.

HTTP 200 can look convincing right up to the last line. Once the response starts, Ollama can send an `error` object without changing the status. The body can also end quietly after a valid line of text. [Ollama’s v0.40.26 error guide](https://github.com/ollama/ollama/blob/v0.40.26/docs/api/errors.mdx#L43-L55) calls a stream without `done: true` incomplete in that case.

## Which replies belong in chat history?

This policy is for native streaming `POST /api/chat` text generation. For the request and the `messages` array, see the [Ollama integration guide’s native chat example](/posts/ollama-api-local-llm-integration-developer-guide-2026/). The reader below doesn’t handle tool calls or the OpenAI-compatible event stream.

In all five synthetic responses the first line puts `Café` on screen. A client that saves on HTTP 200 alone accepts all five. Here’s what changes when the client reads the rest of the body.

| What follows `Café` | History decision |
| --- | --- |
| `done: true`, reason `stop`, content `.` | Save `Café.` |
| `done: true`, reason `length`, empty content | Flag `Café` as possibly cut short |
| An `error` object | Discard the failed turn |
| Clean end of body after `done: false` | Discard the interrupted turn |
| A final object missing its closing brace and newline | Discard the incomplete record and turn |

“Discard” means leave the reply out of `messages`. You can still show the preview with an interruption notice. A flagged reply stays out too, but the user can see why generation ended and decide whether to ask for more.

The distinction matters for `length`. The [v0.40.26 llama runner](https://github.com/ollama/ollama/blob/v0.40.26/llm/llama_server.go#L2015-L2031) sets `Done` to true even when it hits a limit. Ollama [maps that reason to `length`](https://github.com/ollama/ollama/blob/v0.40.26/llm/server.go#L275-L293). The stream finished, but the answer might not have. If the reason is absent or unfamiliar, flag it rather than guessing `stop`. Even a normal stop says nothing about whether the answer is correct.

## Keep the last bit of text

The [native chat response](https://github.com/ollama/ollama/blob/v0.40.26/docs/openapi.yaml#L3510-L3539) uses newline-delimited JSON. Here’s the normal replay case with metadata omitted:

```jsonl
{"message":{"role":"assistant","content":"Café"},"done":false}
{"message":{"role":"assistant","content":"."},"done":true,"done_reason":"stop"}
```

If you break out of the loop as soon as you see `done`, you lose the period. [The chat handler](https://github.com/ollama/ollama/blob/v0.40.26/server/routes.go#L3450-L3473) carries content and completion state on the same response. Parse a whole line, reject errors, then collect its `message.content` before recording the stop reason.

Keep that buffer separate from conversation history. If a read fails or the user cancels, skip the history write. On a clean return, append just one assistant message with the joined text for a `save` decision. Don’t put the append in a `finally` block that runs on failure too.

If you use the v0.40.26 Go client, [streaming Chat](https://github.com/ollama/ollama/blob/v0.40.26/api/client.go#L328-L346) already [returns an error for a premature end of body](https://github.com/ollama/ollama/blob/v0.40.26/api/client.go#L292-L306) on ordinary generation requests. Check the call’s return value before saving what the callback displayed. You still need the stop reason to distinguish a length limit.

## Replay the five endings offline

Save the [Python replay script](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ollama-stream-completion-check-2026/replay.py) as `replay.py` and run it with Python 3.12. It builds the inputs locally with the standard library. HTTP 200 is a fixed input, not a measurement from a running server or model.

```sh
python3 replay.py > results.jsonl
```

The [recorded output](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ollama-stream-completion-check-2026/results.jsonl) has two rows per case. Compare `whole` with `split_inside_utf8`: the second read starts halfway through the two bytes of `é`. The reader waits for a newline before decoding UTF-8, so both reads together produce the same text as one read. Across all 1,136 possible ways to split the five bodies into two pieces, neither the text nor the verdict changed.

The torn record is the case I’d keep as a regression test. Its bytes still contain `"done":true` and `"done_reason":"stop"`. A substring search would accept both. The parser never gets a complete final object, so the last valid line still says `done: false`.

The [replay method](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ollama-stream-completion-check-2026/METHOD.md) follows [Ollama’s newline writer](https://github.com/ollama/ollama/blob/v0.40.26/server/routes.go#L2688-L2734) strictly: even a complete object without its final newline fails this sample reader. That’s a client choice. For a live connection, also cap the line buffer and set a read timeout so a missing newline can’t leave the preview waiting indefinitely.
