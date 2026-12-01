# METHOD - EXP-MEMORY-BUDGET-2026-11-05, write stage r1

Measurement date: 2026-11-24 (UTC). This file describes the run whose outputs
sit beside it. The research-stage fetch records in the parent directory are
dated 2026-11-06 and are not part of this measurement.

## Host and models

* 2 vCPU aarch64 Linux host, 11 GB RAM, no GPU used.
* Ollama 0.20.3 on 127.0.0.1:11434.
* Embedding model `all-minilm:latest`, digest `1b226e2802db`, 384 dimensions
  (measured from the returned vectors).
* Token-counting model `qwen2.5:0.5b`, digest `a8b0c5157701`. It is used only as
  a tokenizer via `prompt_eval_count`; it never answers a question.
* Both models were already installed. Nothing was downloaded for this run.

## Fixture

`build_fixture.py` (stdlib only, seed 20261105) writes `fixture.json` and
`questions.json`:

* 50 topics x 10 entries = 500 entries.
* Per topic: 1 answer entry (current value), 4 superseded entries for the same
  entity and attribute recorded earlier, 3 sibling entries for a different
  attribute of the same entity (the builder draws the update at 0.4 probability;
  the realized fixture has one sibling newer than the answer on 18 of 50 topics,
  36%), and 2 entries that share the attribute but belong to another entity.
* Topics 1-25 use short distilled facts (75-94 characters). Topics 26-50 use
  session summaries (897-1006 characters). Length is a fixture parameter.
* One question per topic, four phrasings, each naming entity and attribute, and
  each carrying the answer entry id and a unique answer value
  (`VTQ-<topic>-<seq>`) so the packed block can be string-checked.

Fixture SHA256 (the value `measure.py` records in `run_meta.json`):
`440e2cc8bf1b6fb1145f24460f35163f6cce2437a2ef71040f6ffd7dad0e5a17`. It matches
the hash the round-0 planning run recorded for the same seed, so the fixture is
reproducible byte for byte.

## Procedure

`measure.py`:

1. Embed all 500 entries and 50 questions through `POST /api/embed` in batches
   of 64. Vectors are cached to `embeddings.json` in the work directory so a
   retry inside one session does not re-pay the embedding cost.
2. Rank by exact cosine similarity over all 500 entries. No approximate index,
   no reranker, no hosted vector database. Ties break on entry id.
3. Price each entry's prompt cost. Two exact assembled-prompt anchors counted
   with `prompt_eval_count` (181 tokens with three short entries, 77 without)
   give a marginal cost of 34.67 tokens per distilled-fact entry; the fixed
   20-entry single-line sample gives medians of 64 (fact) and 238 (summary)
   tokens, so the fixed template is 64 - 34.67 = 29.33 and the summary marginal
   is 238 - 29.33 = 208.67. Each entry is priced as
   `marginal_family x (chars + 2) / median_chars_family` (median chars 86 and
   951), rounded. `calibration.json` records the anchors, the sample, per-family
   token ranges and this `token_model_correction`. The earlier pooled
   characters-per-token fit (3.4992 chars/token) is superseded: exact counts
   showed it predicted 23-28 tokens for a fact line that counts 63-66 and about
   272 for a summary line that counts 224-245. The token columns of
   `results.jsonl`/`summary.csv` were re-costed from the cached embeddings with
   no new embedding calls; recall columns do not depend on token cost and are
   unchanged. `RESULT-CORRECTION-2026-11-24.md` preserves the superseded values.
4. Run the grid: `top_k` in {3, 5, 10, 20} x memory budget in {2000, 4000, 8000}
   tokens x rule in {naive_topk_truncate, score_per_token, recency_weighted
   (90-day half-life)}. Each cell greedily fills the budget in rule order,
   skipping entries that do not fit, and records whether the answer-bearing
   entry ended up in the block.
5. Verify the estimate on assembled prompts (system text + memory block +
   question) by counting them exactly and comparing with the estimated total;
   `calibration.json` holds the per-prompt rows and the maximum relative error.
6. Write `results.jsonl` (one row per question x cell), `summary.csv` (per-cell
   aggregates), `calibration.json` and `run_meta.json`.

Wall clock on this host: embedding 550 texts dominated (batches of 64, about 3.5
minutes); calibration and verification are one tokenizer call per sampled text;
ranking and the grid (36 cells per family, 72 in total) are seconds.

## What is measured, and what is not

Measured: retrieval survival - whether the entry holding the answer is inside
the packed memory block - and the prompt-token cost of that block on the
tokenizer of the answering model.

Not measured: answer accuracy, latency, money. No generator was run over these
prompts, so no accuracy claim is made anywhere in the article, and the fixture's
unique answer values make string survival checkable without a reader model.

## Round history

Round 0 (2026-11-06) built the fixture and found two defects in `measure.py`
before the sweep could run: the ranking index was keyed by score instead of
entry id (fatal `KeyError`), and every retry re-embedded all 550 texts. Both are
fixed in the file beside this one: rankings are lists of `(score, entry_id)`
tuples, and embeddings are cached. `BENCH_STATUS.md` in this directory is the
round-0 status note kept for provenance; it describes the state before this run
and is not a description of the results now present.

## Deviations from the plan in the research brief

* The brief proposed a 50-question answering pass with `qwen2.5:0.5b` and an
  answer-correctness field. This run did not answer questions. The recall
  columns are retrieval survival only. Recording a generator's answers would
  have added a second, independent source of noise (a 0.5B model's obedience to
  a memory block) on top of the question being measured, and the per-cell token
  arithmetic does not need it.
* `score_per_token` was expected to recover recall lost to truncation, but under
  the corrected token model it lost none. Question q38 at `top_k=20`, budget
  2000 fits under all three rules (kept_count 13/17/17 at 2,000/1,969/1,967
  tokens; `kept_contains_answer=true`), and zero of the 1,800 rows dropped an
  answer that had been retrieved. The earlier statement that `score_per_token`
  lost one answer is superseded by `calibration.json` `token_model_correction`
  and `RESULT-CORRECTION-2026-11-24.md`.
* The brief's failure condition "answer recall is 100% at every cell" does not
  hold: recall is 0.36-1.00 depending on top_k and family. The dominant loss is
  the k-slot cut, not the token cut.
