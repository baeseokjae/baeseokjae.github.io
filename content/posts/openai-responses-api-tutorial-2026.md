---
cover:
  alt: 'Diagram of ten Responses API server-sent events for one function call: created, in_progress, output_item.added, four function_call_arguments deltas, function_call_arguments.done, output_item.done, and completed'
  image: /images/openai-responses-api-tutorial-2026.png
  relative: false
date: 2026-04-21 00:11:38+00:00
description: Every server-sent event type the Responses API streams in 2026, the function_call_arguments delta-to-done contract, and a runnable local SSE fixture parser.
draft: false
schema: schema-openai-responses-api-tutorial-2026
tags:
- openai
- api
- python
- streaming
- sse
- ai-agents
title: 'OpenAI Responses API 2026: The Streaming Event Reference (Including function_call_arguments.delta)'
lastmod: '2026-12-04T09:15:00+00:00'
---

If you are streaming a Responses API call and you need the function call's arguments, two events carry them: [`response.function_call_arguments.delta`](https://developers.openai.com/api/reference/resources/responses/streaming-events.md#response.function_call_arguments.delta) streams partial argument strings, and [`response.function_call_arguments.done`](https://developers.openai.com/api/reference/resources/responses/streaming-events.md#response.function_call_arguments.done) delivers the finalized `arguments` value. The deltas are fragments, not JSON documents. Accumulate them per `item_id`, order them by `sequence_number`, and parse only after `.done`.

That is the short answer. The rest of this page is the reference the page previously lacked: the event families OpenAI documents, field-level schemas for the function-call pair, and a replayable SSE transcript you can parse without an API key.

## What `stream: true` returns

The [streaming guide](https://developers.openai.com/api/docs/guides/streaming-responses.md) describes this transport as HTTP streaming over server-sent events: set `stream=true` on the response create call, and the server emits SSE frames while the response is generated. Each frame has an `event:` line and a `data:` line, and the JSON in `data` repeats the same string in its `type` field. A separate [WebSocket mode](https://developers.openai.com/api/docs/guides/streaming-responses.md) exists for persistent transport; this page covers the SSE path only.

The [streaming reference](https://developers.openai.com/api/reference/resources/responses/streaming-events.md) listed 59 event sections when it was fetched on 2026-12-04, and the openai-python [`ResponseStreamEvent`](https://raw.githubusercontent.com/openai/openai-python/main/src/openai/types/responses/response_stream_event.py) union imports the same families on branch `main`. The page carries no document version, so treat the list as a snapshot rather than a frozen guarantee.

## Event families

The table groups every documented event name by the job it does. Names inside braces are the full set of suffixes the reference documents for that prefix; anchors on the function-call rows point at the per-event sections.

| Family | Documented event types (2026-12-04) | What it marks |
|---|---|---|
| Response lifecycle | `response.created`, `response.queued`, `response.in_progress` | The response is created, queued for processing, or started |
| Terminal | `response.completed`, `response.failed`, `response.incomplete` | The stream's end state; `completed` is the only success value |
| Output items | `response.output_item.added`, `response.output_item.done` | An entry in the response's `output` array appears or is finalized |
| Content parts | `response.content_part.added`, `response.content_part.done` | A part inside an output item is attached or closed |
| Text | `response.output_text.delta`, `response.output_text.done`, `response.output_text.annotation.added` | Text tokens, the finalized text, and annotations such as citations |
| Refusal | `response.refusal.delta`, `response.refusal.done` | A refusal message is streamed instead of an answer |
| Function-call arguments | [`response.function_call_arguments.delta`](https://developers.openai.com/api/reference/resources/responses/streaming-events.md#response.function_call_arguments.delta), [`response.function_call_arguments.done`](https://developers.openai.com/api/reference/resources/responses/streaming-events.md#response.function_call_arguments.done) | Partial argument strings, then the finalized `arguments` |
| Custom tools | `response.custom_tool_call_input.delta`, `response.custom_tool_call_input.done` | Free-form input for a custom (non-JSON) tool |
| Reasoning | `response.reasoning_summary_part.added`, `response.reasoning_summary_part.done`, `response.reasoning_summary_text.delta`, `response.reasoning_summary_text.done`, `response.reasoning_text.delta`, `response.reasoning_text.done` | Reasoning summary and reasoning text, as parts and deltas |
| Hosted tools | `response.file_search_call.{in_progress,searching,completed}`, `response.web_search_call.{in_progress,searching,completed}`, `response.code_interpreter_call.{in_progress,interpreting,completed}`, `response.code_interpreter_call_code.{delta,done}`, `response.image_generation_call.{in_progress,generating,partial_image,completed}`, `response.shell_call_command.{added,delta,done}`, `response.shell_call_output_content.{delta,done}` | Progress of tools the platform runs for you |
| MCP | `response.mcp_list_tools.{in_progress,completed,failed}`, `response.mcp_call.in_progress`, `response.mcp_call_arguments.{delta,done}`, `response.mcp_call.completed`, `response.mcp_call.failed` | Tool discovery and calls against MCP servers |
| Audio | `response.audio.delta`, `response.audio.done`, `response.audio.transcript.delta`, `response.audio.transcript.done` | Audio chunks and their transcripts |
| Compaction | `response.compaction.compacting` | A compaction pass reports newly sampled summary output |
| Error | `error` | A stream error; the only documented section whose name is not `response.*` |

Two consequences follow from the table. First, `error` is not a `response.*` event, so a client that dispatches on a `response.` prefix silently drops it. Second, hosted-tool progress arrives under its own prefixes (`response.file_search_call.*`, `response.mcp_call.*`), so a parser that only knows lifecycle, text and function-call events will ignore useful state.

## The function-call contract, field by field

The vendor schema for the delta event is a flat payload with five fields, and the Python SDK model mirrors it exactly.

| Field | `.delta` | `.done` | Meaning |
|---|---|---|---|
| `type` | `"response.function_call_arguments.delta"` | `"response.function_call_arguments.done"` | Event discriminator |
| `item_id` | string | string | ID of the function-call output item the fragment belongs to |
| `output_index` | integer | integer | Position of that item in the response's `output` array |
| `delta` | string | absent | The partial argument text added by this event |
| `arguments` | absent | string | The complete argument text once finalized |
| `sequence_number` | integer | integer | Monotonic ordering field for the stream |

The vendor's example payload for the done event is:

```json
{
  "type": "response.function_call_arguments.done",
  "item_id": "item-abc",
  "output_index": 1,
  "arguments": "{ \"arg\": 123 }",
  "sequence_number": 1
}
```

The SDK's typed model for the delta event declares the same names and types, with `type` narrowed to the literal string, in [`response_function_call_arguments_delta_event.py`](https://raw.githubusercontent.com/openai/openai-python/main/src/openai/types/responses/response_function_call_arguments_delta_event.py). Field agreement between the reference page and the SDK removes a common doubt: you are not choosing between two incompatible shapes.

## Assembling arguments without corrupting them

The rules that survive contact with a real stream are short:

1. Key accumulation on `item_id`, not on `output_index` alone; the index tells you where the item sits, the ID tells you what it is.
2. Order fragments by `sequence_number`, or accept them in arrival order and assert that `sequence_number` never goes backwards.
3. Do not parse a delta. Parse the concatenation only after `.done`, or compare the concatenation with `done.arguments` and prefer the authoritative `arguments` value.
4. Reconcile with the finalized item: `response.output_item.done` carries `item.arguments`, and the terminal `response.completed` payload carries the same item in `response.output`.
5. Do not assume a maximum fragment size or a delivery cadence. The reference documents neither, and the example values are illustrative.

## Replaying the parser against a saved SSE transcript

The article ships three files you can run offline. They are synthetic: every ID begins with `synth`, and each payload was built from the field lists in the vendor reference rather than captured from an account. The parser checks ordering and assembly, not model behaviour.

- [fixture-function-call.sse](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/openai-responses-api-tutorial-2026/fixture-function-call.sse) — 10 SSE frames for one function call: `response.created`, `response.in_progress`, `response.output_item.added`, 4 argument deltas, `.done`, `response.output_item.done`, `response.completed`.
- [parse_sse.py](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/openai-responses-api-tutorial-2026/parse_sse.py) — parses `event:`/`data:` frames, asserts that every event name equals its payload `type`, that `sequence_number` strictly increases, that deltas concatenate to `done.arguments`, that no single delta parses as standalone JSON, that the finalized item and the terminal payload agree, and that exactly one terminal event appears.
- [run-output.json](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/openai-responses-api-tutorial-2026/run-output.json) — the recorded output of the run, including the interpreter version and the per-check results.

Run it from a directory containing both files:

```bash
python3 parse_sse.py fixture-function-call.sse
```

The recorded run passed all nine checks with exit code 0, assembled `{"city":"Berlin"}` from four fragments, and confirmed that no individual fragment parses as JSON. The files live at `research/evidence/openai-responses-api-tutorial-2026/` in this site's repository, and the links above point at its raw GitHub copies, so the transcript is readable without the rendered site.

What this replay cannot tell you: whether a given account receives every event, how large fragments are in practice, or how often the API batches them. Those require an authenticated call, and this page makes no claim about them.

## Failure paths and one invented event

Three terminal events mean three different things. `response.completed` is the success path. `response.failed` and `response.incomplete` still close the stream but describe unfinished work; the reference documents `response.incomplete_details.reason` as part of the incomplete response, so read it before retrying.

There is no documented `response.done` event. If your handler waits for it, the stream ends while the handler waits, which is why a timeout counter, not a sentinel, must bound the loop. Treat a text delta as progress only, never as completion: the `response.output_text.delta` section says it carries an additional text delta, and only `.done` finalizes that text.

Also decide what an `error` event means for the request. It is a stream-level error, not a `response.*` lifecycle event, and it can arrive before any output item exists. Log the payload, close the stream, and let your retry policy — not the event name — decide whether to resend.

## State and cost still apply while streaming

Streaming changes delivery, not billing. `previous_response_id` chains a request to earlier context, and the [conversation-state guide](https://developers.openai.com/api/docs/guides/conversation-state.md) states that all previous input tokens in the chain are billed as input tokens. Repeat stable top-level `instructions` on each turn; the [migration guide](https://developers.openai.com/api/docs/guides/migrate-to-responses.md) also records that the Assistants API became unavailable on August 26, 2026.

Use the response's usage records and your pricing schedule to measure cost. A compact streamed body is a transport convenience, not evidence of reduced billable context.

## A bounded tool loop around the stream

The [function-calling guide](https://developers.openai.com/api/docs/guides/function-calling.md) documents the transport for `function_call` and `function_call_output` items. The runnable example that previously shipped with this page still applies: download [responses_example.py](/research/content-quality-2026-10/responses_example.py), [tool_boundary.py](/research/content-quality-2026-10/tool_boundary.py), [cost_calculator.py](/research/content-quality-2026-10/cost_calculator.py) and [verify_examples.py](/research/content-quality-2026-10/verify_examples.py) into one directory and run `python3 verify_examples.py`. Its [saved run record](/research/content-quality-2026-10/offline-results.json) covers call-ID correspondence, repeated instructions, request and tool budgets, duplicate call IDs, and incomplete responses against a fake transport.

Add streaming to that loop in one place: accumulate function-call arguments from the delta events, dispatch when `.done` arrives and the response is completed, and return each result as `function_call_output` with the original `call_id`. The example caps itself at four API requests and eight tool calls; those are application limits, not API limits. Validate permissions, resource ownership and argument shape in your own code — strict schema mode constrains shape, not authority.

## Production checklist

Associate conversation state with an authenticated user and a conversation identifier, and serialize concurrent writes so simultaneous turns cannot overwrite each other. Store only what your retention policy permits; review OpenAI's [data controls](https://developers.openai.com/api/docs/guides/your-data.md) before sending user data.

Handle refusal, incomplete output, timeout, rate limits and tool failure as distinct outcomes. A timeout does not prove a side effect failed, so write-capable tools need idempotency and reconciliation. Keep an API-compatible endpoint at its documented API root rather than appending `/responses` to a base URL.

Pin the SDK version in your lock file and re-run a saved transcript like the one above whenever you upgrade; the reference page's event list can change without a version bump.

## Revision note

**Updated December 4, 2026.** Added the 59-event family reference, the field-level `function_call_arguments` contract, and the runnable SSE fixture replay; replaced the generic title card with an event-sequence diagram; corrected the framing so the streaming section answers a query that names a single event. The original publication date and URL are unchanged.

## Primary sources

Checked December 4, 2026: [Responses streaming events reference](https://developers.openai.com/api/reference/resources/responses/streaming-events.md); [function_call_arguments.delta](https://developers.openai.com/api/reference/resources/responses/streaming-events.md#response.function_call_arguments.delta); [function_call_arguments.done](https://developers.openai.com/api/reference/resources/responses/streaming-events.md#response.function_call_arguments.done); [streaming guide](https://developers.openai.com/api/docs/guides/streaming-responses.md); [conversation state](https://developers.openai.com/api/docs/guides/conversation-state.md); [Responses migration](https://developers.openai.com/api/docs/guides/migrate-to-responses.md); [function calling](https://developers.openai.com/api/docs/guides/function-calling.md); [data controls](https://developers.openai.com/api/docs/guides/your-data.md); [SDK delta event model](https://raw.githubusercontent.com/openai/openai-python/main/src/openai/types/responses/response_function_call_arguments_delta_event.py); [SDK stream event union](https://raw.githubusercontent.com/openai/openai-python/main/src/openai/types/responses/response_stream_event.py).

The saved fixture is synthetic and the replay is a local parser check. No authenticated API call was made for this revision, and no live delta cadence, fragment size, or account-level event availability is claimed.
