# Native Ollama chat completion: offline byte replay

Measured 2026-12-29T06:16:13Z (server UTC), Python 3.12.3, standard library only. No Ollama server, model, or network is used by the replay. HTTP `200` is fixed fixture metadata, not observed HTTP traffic. Each body is deterministic synthetic data; the unique input bodies total 1,141 bytes. No secrets or real conversations.

```sh
python3 -B research/evidence/ollama-stream-completion-check-2026/replay.py
```

The script generates the full bodies and writes ten JSONL rows to stdout. Saved in `results.jsonl`: case, mode, input sizes in bytes, exact bytes as hex, HTTP metadata, both decisions, `done` state, reason, and provisional text. The shown split is at byte offset 114 (zero-based slice boundary), between the two UTF-8 bytes of `é`. For every fixture the parser also asserts equality to the expected verdict and text at all possible two-piece split positions (1,136 positions total). The whole and explicitly split runs print the same corrected verdict and text. The torn fixture keeps the final `done:true` and reason lexemes but cuts off the closing `}` and LF, so finding a substring is not completion.

| Synthetic body, all with status 200 | Valid `done:true` parsed? | `done_reason` | Status only | Incremental reader / history decision |
| --- | --- | --- | --- | --- |
| Normal stop; terminal also adds `.` | Yes | `stop` | Save | **Save** `Café.` as a normal turn |
| Generation limit; terminal has empty content | Yes | `length` | Save | **Flag** `Café` as length-limited; do not add it as a normal turn |
| Error object after text | No | — | Save | **Discard from history**; show failed state if retaining preview |
| Clean EOF after complete nonterminal line | No | — | Save | **Discard from history**; interrupted despite clean EOF |
| EOF with an unterminated final record | No | — | Save | **Discard from history**; incomplete record |

The baseline commits whenever the status is `200`. The corrected classifier buffers bytes up to LF before decoding UTF-8 and parsing JSON; collects `message.content`, including terminal text; detects in-band errors; and requires a terminal record and clean completion of body processing. `stop` saves a normal turn; `length` is terminal but flagged; the demo also fails closed for malformed records and does not treat missing/unfamiliar reasons as normal. Only the five listed cases are counted as measurements. Discard concerns the canonical `messages` array, not whether partial text remains visible. A real client must handle read exceptions/cancellation and enforce buffering/time limits; the fixture reader does not exercise transport exceptions or a network path. Requiring LF is a conservative demo choice matching the pinned writer, not a claim about every SDK's tolerance.

## Source boundary

Checked against Ollama v0.40.26: [native chat schema and wire example](https://github.com/ollama/ollama/blob/v0.40.26/docs/openapi.yaml#L3516-L3539), [stream error and EOF docs](https://github.com/ollama/ollama/blob/v0.40.26/docs/api/errors.mdx#L43-L55), [NDJSON writer](https://github.com/ollama/ollama/blob/v0.40.26/server/routes.go#L2688-L2734), and [the llama-backed runner's terminal limit mapping](https://github.com/ollama/ollama/blob/v0.40.26/llm/llama_server.go#L2015-L2031) with [native reason strings](https://github.com/ollama/ollama/blob/v0.40.26/llm/server.go#L275-L293). Those sources support the wire interpretation; this replay evaluates the example client policy, not the Ollama executable, a proxy, or a model. Do not apply it to `/v1` SSE, tool calls, non-generation load/unload responses, or nonstreaming calls.
