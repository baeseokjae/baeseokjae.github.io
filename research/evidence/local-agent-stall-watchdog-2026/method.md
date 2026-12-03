# Method: local-agent-stall-watchdog-2026

Captured: 2026-12-03T06:52:28Z .. 2026-12-03T06:54:22Z (run wall clock 105.0 s)
Host: 2 vCPU, 11,927 MB RAM, Linux 6.17.0-1019-oracle (shared; other agent processes active)
Server: Ollama 0.20.3 at http://127.0.0.1:11434
Model: qwen3:0.6b, 751.63M params, Q4_K_M, file size 522,653,767 B; loaded instance reported by
GET /api/ps: size 1,017,908,224 B, size_vram 0 (CPU-only), expires_at 2026-12-03T06:59:22Z.

## Instrument
streamwatch2.py (in run TMPDIR, reproduced below in behaviour) issues POST /api/chat with
stream=true, temperature=0, keep_alive=5m, and records a wall-clock timestamp for every NDJSON
line. ttft_s = time from request write to first chunk. Gaps are deltas between consecutive chunk
timestamps (decode phase only, because there is only one chunk before the first token).
longest_silence_s = max(ttft_s, max gap). Final-chunk counters (prompt_eval_count, eval_count,
load_duration, prompt_eval_duration, eval_duration, total_duration) are taken from the done object.

## Workloads
1. baseline_tiny - 20 prompt tokens, num_predict=40. Warm start after a previous request.
2. long_prefill - 1,361 prompt tokens (a repeated paragraph, ~6.3 kB), num_predict=6. Chosen to push
   prompt processing into the tens of seconds so that a fixed "no token for N seconds" rule can be
   tested against a healthy run.
3. queued_follower - a small request (20 prompt tokens, num_predict=12) issued 1.0 s after
   queue_head_long started, same model, single server.
4. queue_head_long - 22 prompt tokens, num_predict=200, started 1.0 s before the follower.

## Raw files
raw_baseline.json, raw_long_prefill.json, raw_queued_follower.json, raw_queue_head.json,
raw_ps_after.json, summary.json. Each raw file holds the full per-chunk timestamp series, so a
reader can replay gap statistics without a model.

## Derived numbers used in the brief
- long_prefill prefill throughput: 1,361 prompt tokens / 77.501 s = 17.6 tok/s (one sample).
- Fixed-threshold false positives over the 4 measured runs:
  30 s -> 1/4 (long_prefill, 77.98 s of silence);
  10 s -> 2/4 (long_prefill; queued_follower, 12.33 s);
  decode-phase-only 10 s (timer armed at first token) -> 0/4, healthy max gap 0.66 s (15.2x margin).

## What was NOT measured
- No genuine stall was induced. The Ollama serve process runs as user `ollama` (pid 1029915) and
  this run has no signal permission over it, so SIGSTOP-based stall induction was not attempted
  further. Consequently there is no measured true-positive rate and no validated kill policy.
- Client-side only. No server log inspection (slot/queue messages) was performed, so the claim that
  server logs can attribute phase is a documentation-level inference, not a measurement.
- One sample per workload, shared 2-vCPU host, so absolute prefill and TTFT values are
  load-dependent; the ratio between decode gaps (<=0.66 s) and prefill silence (77.98 s) is the
  robust part of the result.
