# Evidence: ollama-quant-level-tool-call-fidelity-2026

Bounded pilot measuring whether the GGUF quant level changes tool-call fidelity in
Ollama `/api/chat`, holding model family, chat template, fixture and sampler constant.

## What was actually run (2026-11-11, UTC)

- Host: 2 vCPU / 11 GB RAM, CPU-only, no GPU. Ollama 0.20.3.
- Models: three published quant tags of the same 0.6B family (`ollama show` verified):
  - `qwen3:0.6b` — Q4_K_M, 522 MB
  - `qwen3:0.6b-q8_0` — Q8_0, 832 MB
  - `qwen3:0.6b-fp16` — F16, 1.5 GB
  - Chat template sha256 `ae370d884f...` is identical for all three. Parameters sha256 is
    `15cf2525c2...` for Q4_K_M and Q8_0 but `8c53b93185...` for F16, so F16 is a confounded
    arm, not a clean reference (see `control_check.txt` and the correction note below).
  - 751.63M params, 40,960 context, capabilities `completion tools thinking` for all three.
- Fixture: 4 cases (`fixture_pilot.json`) — required arg + enum, integer-vs-string
  coercion trap, nested object + array of objects, and one abstain case where no
  offered tool applies.
- Requests: `4 cases x 3 levels x 1 repeat = 12`, sequential.
- Sampler: `temperature 0, seed 42, num_ctx 4096, num_predict 256, think=false, stream=false`.
- Recorded wall time (`pilot_summary.json`, n=12): mean 21.61 s, max 41.99 s; the four
  Q4_K_M requests took 7.17-30.20 s. The selection's full matrix (12 cases x 3 levels x
  2 repeats = 72 requests) would need ~26 minutes at that measured mean (72 x 21.61 s)
  and does not fit a 900 s stage, so this pilot is the policy's reduced-n fallback. An
  earlier version of this line quoted "~46 s per Q4_K_M request" and "~55 minutes"; 46 s
  was the pre-run feasibility probe's estimate, not a measured per-request mean.

## Files

| file | what it is |
|---|---|
| `quant_toolcall_pilot.py` | the harness that issued the requests; writes JSONL incrementally |
| `score_pilot.py` | mechanical scorer; exact tool name, type-strict argument equality, abstain rule; Wilson 95% intervals |
| `fixture_pilot.json` | the 4 cases, prompts, tool schemas and expected calls |
| `pilot_raw.jsonl` | raw per-request records: full `tool_calls`, `content`, `prompt_eval_count`, `eval_count`, wall time |
| `pilot_summary.json` | scored counts per model, per-request verdicts, interval bounds |
| `control_check.txt` | `ollama show` template and parameter hashes per tag: the chat-template hash is identical for all three, and the parameter hash is identical for Q4_K_M and Q8_0 (`15cf2525...`) but different for F16 (`8c53b931...`), so F16 is a confounded arm rather than a clean weights-only contrast |

## Scoring rule

A call case is correct only if (a) the response contains `tool_calls`, (b) `function.name`
matches exactly, and (c) every expected argument is present with an equal value *and* the
expected JSON type — `25` is accepted for `minutes`, `"25"` is not. The abstain case is
correct only when zero `tool_calls` are returned. Rates are reported as counts out of n
with Wilson 95% intervals; no bare percentage is published.

## Reproduce

```bash
ollama pull qwen3:0.6b-q8_0
ollama pull qwen3:0.6b-fp16
PILOT_HARD_STOP=$(date -u -d '+15 min' +%s) python3 quant_toolcall_pilot.py
python3 score_pilot.py
```

`PILOT_HARD_STOP` is an epoch-seconds cutoff: the harness stops cleanly and leaves every
completed record on disk instead of being killed mid-matrix.

## Known limits

- One 0.6B family, one seed, one repeat per cell: intervals are wide and this cannot
  support a general "Q4 costs X%" claim.
- fp16 is the reference level and is the slowest; if the stage deadline cuts the run, the
  per-cell n differs — the summary reports the actual n, never the planned n.
- Ollama parses generated text into `tool_calls` server-side, so a defect can show up as
  a missing call rather than as visibly invalid JSON.
- No perplexity or KL-divergence measurement was taken.

## Recheck 2026-11-24 (source currency + host state)

Everything in the section above is a **historical record of what ran on 2026-11-11**. It has
not been re-run, and it must not be described as currently reproducible on this host.

- **Registry facts re-verified live on 2026-11-24T13:05:48Z-13:05:53Z**: `qwen3:0.6b` is still
  Q4_K_M (blob `7df6b6e09427`, 523MB, arch qwen3, 752M params); the tag endpoint still returns
  `0.6b-q4_K_M`, `0.6b-q8_0`, `0.6b-fp16`; `qwen3:0.6b-q8_0` still resolves to its own manifest
  (`f6358994266d`, 832MB, Q8_0).
- **Host state changed**: `ollama show qwen3:0.6b-q8_0` and `ollama show qwen3:0.6b-fp16` now return
  `Error: model ... not found`. Only `qwen3:0.6b` (Q4_K_M) is still installed. The two non-Q4 arms
  would have to be re-pulled (~832MB + ~1.5GB) to replay this pilot; per run policy no model was
  downloaded to replay a completed measurement. `ollama version is 0.20.3` (unchanged).
- **Control check correction**: the earlier claim that the parameter hash was identical across all
  three tags was wrong. `control_check.txt` shows Q4_K_M and Q8_0 both at
  `parameters_sha256=15cf2525...`, while F16 is at `8c53b931...`. The F16 arm therefore carries an
  unresolved confound and is reported as a confounded arm, not a clean baseline.

## What this pilot does not cover

4 of the 12 planned cases; 1 of the 2 planned repeats (n=4 per tag); one 0.6B family; one runtime
(Ollama 0.20.3 `/api/chat`); thinking disabled; no perplexity/KLD. The 72-request matrix was never
run and no complete comparison is claimed. Verdict at this sample size: no measurable fidelity
difference between Q4_K_M and Q8_0 (2/4 vs 3/4 exact tool names, overlapping intervals) - which is
not the same as "Q4 is safe".
