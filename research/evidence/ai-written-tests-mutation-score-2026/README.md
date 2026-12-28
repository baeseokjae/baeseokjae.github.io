# ai-written-tests-mutation-score-2026 — first-party evidence

All files here are first-party outputs of the write run for
`/posts/ai-written-tests-mutation-score-2026/`. No third-party source is
redistributed.

## What is measured

One module (`pricing.py`, 274 lines, 60 decision points, pure functions only),
36 static mutant patches (24 behaviour-changing, 12 hand-inspected equivalent
controls), three test suites, and a kill harness whose only kill criterion is the
test process exit status.

| Suite | Killed | Score | Coverage | Tests | Asserts | Runtime (first run) |
|---|---|---|---|---|---|---|
| human | 22/24 | 91.7% | 88.7% | 83 | 88 | 0.063 s |
| ai | 14/24 | 58.3% | 76.5% | 42 | 42 | 0.061 s |
| ai_edited | 18/24 | 75.0% | 81.0% | 54 | 54 | 0.062 s |

Two repeats per cell, 216 runs total, no mutant flipped between repeats, and all
12 equivalent controls survived all three suites. The runtime column is the first
of the two baseline repeats for each suite (`results.json` → `baseline`); the
two-repeat mean that `run_matrix.py` writes into `summary.json` is 0.060 / 0.059 /
0.059 s, and it is not a ranking — see the article's variance paragraph.

## Reproduce

```bash
python3 make_mutants.py   # writes mutants/*.patch from mutants_def.py
python3 run_matrix.py     # writes results.json and summary.json
```

CPython 3.12.3, standard library only (`unittest`, `trace`). The harness copies
one mutated `pricing.py` plus one suite into a fresh directory per cell; the
source tree is never mutated in place. Coverage is computed with `trace` against
the ast statement-line set of `pricing.py`, so it is statement-line coverage, not
branch coverage.

## Hand inspection of the two mutants no suite killed

`M04` (negative half-up rounding constant) and `M10` (weight validation bound)
survive every suite. Both were inspected: `round_half_up(-1.2)` returns -1
unmutated and -2 mutated, and a weight list of `[-2, 5]` raises unmutated and
returns shares mutated. They are reachable and non-equivalent, so they are
counted as survivors in all three scores rather than excluded.

## Files

- `pricing.py` — module under test
- `suite_human.py`, `suite_ai.py`, `suite_ai_edited.py`, `suite_ai_edited.diff` — the three suites and the recorded edit
- `mutants_def.py`, `make_mutants.py`, `mutants/*.patch`, `mutants/index.json` — the fixed mutant set
- `run_matrix.py` — kill harness and coverage measurement
- `results.json`, `summary.json` — raw per-mutant exit codes and aggregates
- `PROMPT.md` — generation prompt and sampling limits
- `MANIFEST.sha256` — SHA-256 of every file in this directory
