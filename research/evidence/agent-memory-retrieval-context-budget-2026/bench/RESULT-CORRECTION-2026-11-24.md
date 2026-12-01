# Result correction, 2026-11-24 (read before using the article draft)

Status: the sweep finished, then the token-cost model was found to be wrong. The
numbers in `content/posts/agent-memory-retrieval-context-budget-2026.md` as of this
handoff were computed with the superseded model and must be re-derived before the
article is reviewed or published. `summary.csv`, `results.jsonl` and
`calibration.json` in this directory already hold the corrected numbers.

## What was wrong

The first pass fitted one characters-per-token ratio pooled over both families and
applied it to every entry. Exact tokenizer counts show the pooled ratio is not
transferable:

| shape | exact `prompt_eval_count` | pooled-ratio estimate |
|---|---|---|
| one distilled-fact line | 63-66 tokens (median 64) | 23-28 tokens |
| one session-summary line | 224-245 tokens (median 238) | ~272 tokens |

The single-line counts also include a fixed per-request template that does not
scale with the memory block.

## What replaced it

Marginal anchors measured in this run (`calibration.json`, key
`token_model_correction`):

* exact assembled prompt with three short entries: 181 tokens; the same prompt
  with no memory block: 77 tokens -> 34.67 tokens per distilled-fact entry.
* fixed template = median single fact line (64) - 34.67 = 29.33 tokens;
  summary marginal = median single summary line (238) - 29.33 = 208.67 tokens.

Per-entry cost = marginal_family x (chars + 2) / median_chars_family, rounded.
`recost` re-derived all 1,800 rows and 72 cells from the cached embeddings with no
new API calls. Ranking is unaffected by token cost, so every recall column is
unchanged; the token columns and the truncation cells changed.

## Corrected headline cells

| family | top_k | tokens, untruncated | recall | share of a 2,000-token budget |
|---|---|---|---|---|
| distilled_fact | 3 | 104 | 0.76 | 5% |
| distilled_fact | 5 | 173 | 1.00 | 9% |
| distilled_fact | 10 | 556 | 1.00 | 28% |
| distilled_fact | 20 | 1,594 | 1.00 | 80% |
| session_summary | 3 | 468 | 0.36 | 23% |
| session_summary | 5 | 824 | 0.56 | 41% |
| session_summary | 10 | 1,622 | 1.00 | 81% |
| session_summary | 20 | 2,838 | 1.00 | 142% |

Per-entry cost differs 6.0x between a 86-character fact and a 951-character
summary; ten memories differ 2.9x; raising `top_k` from 10 to 20 costs 2.9x
(facts) and 1.8x (summaries) for zero additional recall, because recall already
saturates at `k = 10`.

## The claim that must be dropped

Under the corrected model, **zero** of the 1,800 cells dropped an answer after
retrieving it. Question q38, which the draft used to show a budget-aware rule
discarding the answer, now fits under all three rules at top_k=20/budget=2000
(13, 17 and 17 entries kept, 2,000 / 1,969 / 1,967 tokens). The draft's
"truncation bit once" section and its lesson that score-per-token is actively
worse are therefore unsupported and must be removed, not softened.

What survives, and what the rewrite should argue:

1. Total cost of the memory block is a function of memory verbosity, not of `k`
   alone: the same `k = 10` is 28% of a 2,000-token budget on short facts and 81%
   on session summaries, and `k = 20` on summaries no longer fits that budget
   (1,952 tokens with 13.68 of 20 entries kept).
2. On this fixture the k-slot cut is the only measured loss: 28/50 answers inside
   the block at `k = 3`, 39/50 at `k = 5`, 50/50 at `k = 10`, with 11 answers
   ranking 6-10. No budgeted cell lost an answer that had been retrieved.
3. A token cap alone does not protect recall here; what protects it is choosing
   `k` above the observed answer-rank tail. The token number tells you whether
   that `k` fits the prompt budget you actually have.

## What is still missing

A rewrite of the affected sections against the corrected cells, regeneration of
the cover PNG (`bench/make_cover.py` still hard-codes 548/2,062 and the q38
story), and a fresh receipt whose claim notes quote the corrected means.
