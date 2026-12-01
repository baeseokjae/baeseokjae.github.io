# Method — ollama-abandoned-request-cost-2026

Collected 2026-11-22T16:47:02Z on the assigned host: 2 vCPU, 11 GiB RAM, no GPU (ollama 0.20.3,
`/api/ps` reports size_vram=0), model qwen3:0.6b (id 7df6b6e09427, 522 MB), server
already running with the model resident.

All arms use the same two prompts, temperature 0, `think:false`, and stdlib
`http.client` only (no third-party client). The long request streams NDJSON; the
first line is read (prompt eval finished, generation started), then the arm decides
what to do with the socket. The short request is then timed end to end from the
client. Raw records are the JSONL files in this directory; `summary.json` holds the
aggregates produced from them by `build_brief.py`-style code (nothing hand-typed).

Arms:

1. baseline — short request only, nothing else on the server
   (`control_probe.py`, `abandon_probe.py`).
2. abandoned_closed — `shutdown(SHUT_RDWR)` on the socket after the first chunk, then
   retry immediately and at +1 s, +5 s and +6 s (past the abandoned generation's
   natural length). `abandon_probe.py`, `probe2.jsonl`, and the treatment arm of
   `control_probe.py`.
3. socket_left_open — read the first NDJSON line, then stop reading and keep the
   connection object and socket open; time the short retry against that open
   connection; close afterwards. Long generation `num_predict` 96 at temperature 0,
   seed 7. File: `open_socket_probe.py`, records in `open_socket.jsonl`.
4. live_control — keep the connection open and **read only the first chunk**, then
   time the short retry while the 160-token generation is still running; the stream is
   not drained. This arm exists to prove the probe can detect queueing at all, and the
   server journal shows the two 160-token generation handlers running 12.15 s and 41.97 s
   while that arm's 16-token retries logged 11.28 s and 41.18 s, so the unread stream did
   not stall the server. File: `control_probe.py`.

## Provenance of the socket-left-open arm

`open_socket.jsonl` (16:46Z, `retry_wait_s` 6.361 and 6.197) was written by an inline
variant of the procedure above run from the shell during the first session; that
variant was not saved as a file, an omission corrected after review. `open_socket_probe.py`
now implements exactly that arm with the recorded parameters (model, `num_predict` 96 on
the long prompt, temperature 0, seed 7, short request `num_predict` 16, seed 42) and
writes the same record shape. `open_socket_recheck.jsonl` is a re-run of that shipped
script on the same host at 17:07:38-17:08:09Z, which returned 6.265 s and 6.352 s
against the historical 6.361 s and 6.197 s; the warm-up generation paid the 8.9 s model
load so neither retry did (`load_duration_s` 0.395 and 0.368). The historical records are
kept unedited; the re-run is a separate file rather than a replacement.

## Reproduce

```
python3 abandon_probe.py probe.jsonl 3 <epoch-budget>     # closed socket + delay cells
python3 control_probe.py control.jsonl 2                  # baseline + live control
python3 open_socket_probe.py open_socket_rerun.jsonl 2     # socket left open
```

`src_routes.go` and `src_api.md` are the upstream files fetched for the code claims
(URLs and check timestamps are in the brief's `sources`).

Known limits: single host, single model, CPU only, OLLAMA_NUM_PARALLEL not
explicitly set (one runner process observed), HTTP/1.1, sockets and generation
lengths small. Absolute seconds are host-specific; only the direction and the
orders of magnitude should be reused.
