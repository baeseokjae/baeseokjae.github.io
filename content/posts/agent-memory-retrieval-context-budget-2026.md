---
title: "Agent Memory Retrieval Cost: Sizing Top-k Against Your Token Budget"
date: 2026-11-24T11:58:00+00:00
lastmod: 2026-11-30T14:56:00+00:00
description: "A 500-entry fixture, one planted answer per question, a local embedder and exact cosine ranking: at top_k=10 ten distilled facts cost an estimated 556 prompt tokens and ten session summaries 1,622, 81% of a 2,000-token budget. Recall saturates at k=10; no budgeted cell dropped an answer it had retrieved."
draft: false
tags:
  - agent memory retrieval cost
  - top_k token budget
  - memory prompt tokens
  - agent memory recall measurement
  - ollama embedding local retrieval
  - context window budget memory
  - session summary memory bloat
  - score per token selection
  - mem0 top_k threshold
  - zep context block
cover:
  image: /images/agent-memory-retrieval-context-budget-2026-cover.png
  alt: 'Two measured panels from the corrected fixture. Left: estimated memory-block cost at top_k=10 against a 2,000-token budget, drawn as two bars; ten distilled facts cost 556 tokens, 28% of the budget, and ten session summaries cost 1,622 tokens, 81%, the summary bar filling most of the frame. Right: answer survival by slot cut over 50 questions, drawn as three bars; the answer-bearing entry is inside the block for 28 of 50 questions at k=3, 39 of 50 at k=5 and 50 of 50 at k=10. A note states that k=20 costs 2,838 estimated tokens for the summaries family against 1,622 at k=10. All values are means and counts from the published fixture; token costs are per-entry estimates, not exact assembled-prompt counts.'
  caption: 'Estimated memory-block cost at top_k=10 and answer survival by slot cut · means and counts over 50 questions'
schema: "schema-agent-memory-retrieval-context-budget-2026"
---

Your agent stores a few hundred facts, retrieves the top ten on every turn, and gets quietly worse. It forgets a system instruction that is still in the prompt, prefers a constraint that was superseded two months ago, or answers from a neighbouring project's number. Raising `top_k` makes the answers longer and no better; lowering it makes the right fact vanish. The framework exposes result count and a context limit as two separate knobs, and nothing in the stack reports what a retrieved memory costs.

The cost is measurable, and it changes the decision. On a published 500-entry fixture with one planted answer per question, at `top_k = 10`, ten short distilled facts occupied an estimated 556 prompt tokens, while ten session summaries occupied 1,622 — 81% of a 2,000-token memory budget. The same `k` spans a 2.9-fold difference in cost depending on how verbose the memories in your store are.

The more surprising result is about which cut actually loses answers. On this fixture every answer-bearing entry ranked inside the top ten, so the k-slot cut, not the token cap, did the damage: 11 of 50 answers sat between rank 6 and rank 10, invisible at `top_k = 5` and visible at 10. In all 1,800 measured rows, an answer that had been retrieved also survived the budget: zero did not.

## Two knobs, one budget

mem0 documents `top_k` with `threshold` as the pair that "controls how many memories return and the minimum similarity score", and states that `rerank` is the only lever that changes result order, while `filters`, `top_k` and `threshold` change which memories come back ([mem0 search](https://docs.mem0.ai/core-concepts/memory-operations/search), [mem0 advanced retrieval](https://docs.mem0.ai/platform/features/advanced-retrieval)). Result count is a first-class parameter, and its ordering effect is explicitly delegated to a second stage.

Zep's graph edge search takes a `page_size` whose documented default is 50, and its documentation explains that search ranks a limited result set, so a caller who wants the top N sets `page_size` to N and reads the first page ([Zep search-edges reference](https://help.getzep.com/v4/sdk-reference/graph/search-edges)). Zep's Context Block is described as preferring recall over precision, deliberately including more facts on the argument that the model will ignore the irrelevant ones ([Zep retrieving context](https://help.getzep.com/v4/retrieving-context)).

Put together, the documented default posture is over-retrieval: fetch up to fifty ranked items, trust the model to ignore the noise. Neither page states what one retrieved item costs in prompt tokens, and neither states how recall falls when the caller caps the block by tokens instead of by count. That silence is the gap this fixture fills.

One adjacent truncation is worth separating out now, because it is a different failure. Ollama's embedding endpoint truncates inputs that exceed the model context window by default (`truncate` defaults to true), and exposes `num_ctx` for the input length ([Ollama /api/embed](https://docs.ollama.com/api/embed)). That is a single memory being clipped on the way into the vector store. The measurement here is about many memories competing for space on the way out.

## Why over-retrieval ships, and what it shifts

If you retrieve fifty items and the model ignores most of them, the design has moved a decision from the retriever to the prompt. The retriever no longer has to be precise; the model has to be good at ignoring. The bill for that decision is paid in the context window, and it is paid on every turn.

That bill is not linear in `k`, which is what makes the two knobs impossible to tune separately. Ten distilled facts fit almost anywhere. Ten session summaries at the observed lengths consume 1,622 tokens, so a 2,000-token memory ceiling gives them 81% of the window and leaves the system prompt, the question and the conversation the rest. An operator who sets `top_k = 10` from a tutorial and a 2,000-token memory budget from a cost sheet has configured a block that eats four-fifths of the budget before any other text arrives.

## The fixture

The measurement needs a store where the right answer is known, the distractors are plausible, and verbosity is a controlled variable rather than an accident. The fixture builds 50 topics with 10 entries each, 500 entries total:

- One answer entry per topic holding the current value.
- Four superseded entries for the same attribute and entity, recorded earlier.
- Three sibling entries for the same entity and a different attribute, one of which is newer than the answer on 18 of the 50 topics (36%); the builder draws the update at a 0.4 probability.
- Two cross-entity entries sharing the attribute but not the entity.

Topics 1-25 hold short distilled facts of 75-94 characters; topics 26-50 hold session summaries of 897-1,006 characters. That split is a fixture parameter, not a finding: it lets the same `k` be priced at two memory verbosities. Every answer value is a unique token (`VTQ-<topic>-<seq>`) so a packed memory block can be string-checked rather than eyeballed.

The build is deterministic from seed 20261105 and reproduces to fixture SHA256 `440e2cc8bf1b6fb1145f24460f35163f6cce2437a2ef71040f6ffd7dad0e5a17`, which is the same hash the planning run recorded for the same seed. The question set is one templated question per topic, four phrasings across the 50, each naming the entity and the attribute.

## How it was measured

Embeddings came from `all-minilm:latest` (Ollama 0.20.3, 384 dimensions) through `/api/embed`, and ranking is exact cosine similarity in pure Python over all 500 entries — no approximate index, no reranker, no hosted vector database.

Token costs are per-entry estimates anchored to exact counts at two points, not a fixed characters-per-token guess and not exact counts of every assembled prompt. `qwen2.5:0.5b` reports `prompt_eval_count`, so the anchors are exact: an assembled prompt holding three short entries counted 181 tokens, and the same prompt with no memory block counted 77, so the marginal cost of a distilled-fact entry is (181 - 77) / 3 = 34.67 tokens. The median single fact line counts 64 tokens, so the fixed request template takes the remaining 29.33. For session summaries the median single line counts 238, which leaves a marginal cost of 208.67. Each entry is then priced as `marginal_family × (chars + 2) / median_chars_family`, rounded.

That model was checked against two assembled prompts, system text, memory block and question together, and the largest relative error was 19.2%. The check is small, and the reason is recorded rather than hidden: the first attempt counted eight assembled prompts, including `top_k = 10` and `20` blocks, and aborted on this host's 120-second request timeout on a multi-thousand-token prompt. `calibration.json` holds the two rows, the anchors and that failure. The distinction matters for reading the tables: the per-entry costs are estimates, the whole-prompt figures are exact counts, and no cell's total below is claimed to be an exact assembled-prompt count.

An earlier pass had fitted one pooled characters-per-token ratio across both families and absorbed the fixed template into it. Exact counts showed the ratio was not transferable: it predicted 23-28 tokens for a fact line that counts 63-66, and about 272 for a summary line that counts 224-245. The per-family marginal model above replaced it. All 1,800 rows and 72 cells were re-costed from the cached embeddings with no new embedding calls. Ranking does not depend on token cost, so every recall column is unchanged; the token columns and the truncation cells moved. The superseded values and the correction procedure are preserved in `RESULT-CORRECTION-2026-11-24.md` beside the other evidence.

The grid is `top_k ∈ {3, 5, 10, 20}` × memory budget `∈ {2,000, 4,000, 8,000}` tokens × three selection rules, run per family. The rules are the ones a framework gives you: naive top-k in score order with truncation when the budget runs out; score-per-token, which sorts the retrieved set by similarity per token so short entries win; and recency-weighted score with a 90-day half-life. Each cell aggregates 25 questions, and every per-question row — rank, whether the answer was retrieved, tokens in the block, whether the answer survived, how many distractors ranked above it — is in `results.jsonl`.

No answering model was run against these prompts, so this article reports retrieval survival: whether the entry holding the answer is inside the packed memory block. It does not report answer accuracy, and no accuracy, latency or money figure is claimed.

## The curve

Two numbers per cell are enough: how many prompt tokens the memory block consumed, and how often the answer-bearing entry survived into the block. Unbudgeted costs, taken from the 8,000-token cells where nothing was truncated:

| top_k | facts: tokens | facts: answer in block | summaries: tokens | summaries: answer in block |
|---|---|---|---|---|
| 3 | 104 | 0.76 | 468 | 0.36 |
| 5 | 173 | 1.00 | 824 | 0.56 |
| 10 | 556 | 1.00 | 1,622 | 1.00 |
| 20 | 1,594 | 1.00 | 2,838 | 1.00 |

Read the two right-hand columns together, because they are the whole argument for keeping `k` small. Recall reaches 1.00 at `k = 10` for both families and cannot improve after that — there is nothing left to retrieve. Going from 10 to 20 therefore buys zero additional recall, while the memory block grows from 556 to 1,594 tokens for distilled facts (2.9×) and from 1,622 to 2,838 for summaries (1.8×). That is a large increase in cost for a change in none of the benefit.

The knee is at `k = 10`, and the reason it is the knee is the rank distribution rather than the token arithmetic. All 50 answer-bearing entries ranked inside the top ten; the mean rank of the answer was 2.7 for facts and 5.3 for summaries. At `k = 5`, 39 of 50 answers were inside the block. At `k = 3`, 28 of 50 were.

The gap between the two families is a second, larger effect. Ten distilled facts at `k = 10` consumed 556 tokens, 28% of a 2,000-token budget. Ten session summaries consumed 1,622 tokens — 81% of that budget, and at a 2,000-token cap the summaries family kept 9.92 of ten entries on average, for 1,605.8 tokens. Two stores with the same `top_k`, the same embedder and the same question count are not in the same regime; the memory verbosity decides which one is. The per-entry gap is steeper than the ten-entry gap: the marginal cost of one summary entry is 208.67 tokens against 34.67 for one fact, a 6.0-fold difference between a median 84-character fact row and a median 949-character summary row.

## The cut that loses answers is the slot cut

The published plan for this fixture expected truncation to be the villain: retrieve ten verbose memories, blow the budget, drop the answer. The corrected measurement does not support that on this store, and the difference matters for what you change.

At `k = 5` the summaries family recalled 14 of 25 answers. At `k = 3`, 9 of 25. Those losses happen before any budget is applied — the answer was ranked 6th or later and never entered the retrieved set, so a token cap is not what dropped it. The 11 questions whose answer sat between rank 6 and rank 10 are the population that a well-chosen `k = 10` recovers and a `k = 5` loses, at a cost of about 798 extra tokens for the summaries family.

Under the corrected token model, truncation never bit. In all 1,800 rows, whenever the answer-bearing entry was retrieved, it survived the budget: 0 exceptions. That is not because the three rules agree. It is because wherever the budget bound, the answer ranked high enough to be kept before the budget filled. At `k = 20` with a 2,000-token cap on the summaries family, naive order kept only 13.68 of 20 entries on average, at 1,951.7 tokens, and recall was still 1.00: the slots that were dropped held distractors.

The budget-aware rules still change packing density. At the same `k = 20` and 2,000-token cap, score-per-token kept 15.44 summary entries for 1,887.6 tokens where naive kept 13.68 for 1,951.7. More entries, fewer tokens, same recall. Density is a real property of the selection rule; on this fixture it is not a recall lever. A token cap alone does not protect recall here, and what does protect it is choosing `k` above the observed answer-rank tail; the token count then tells you whether that `k` fits the prompt budget you actually have.

An earlier draft of this page reported a single case where score-per-token discarded the answer-bearing entry. That was an artifact of the superseded token model. Under the corrected model the question fits under all three rules at `k = 20` and a 2,000-token cap — 13, 17 and 17 entries, at 2,000, 1,969 and 1,967 tokens — and the claim has been removed rather than softened. The failure record and the superseded numbers remain in the evidence directory so the correction can be checked.

## What to change, concretely

Audit the two numbers you have never measured: tokens per retrieved memory, and the rank distribution of answers you know are in the store.

1. Price your memories by family. Two `k` values that look comparable differ by 2.9× in block cost here because one family's rows are long, and the per-entry gap is 6.0×. Pull a hundred of your own rows, count tokens with your model's tokenizer, and take a median per family. If your median row is 250 tokens, your 2,000-token memory budget holds eight entries and no amount of `top_k` tuning changes that.
2. Set `k` from the rank distribution, not from habit. Take twenty questions whose answers you know, retrieve without a cap, and record where the answer-bearing row ranks. If the maximum rank is 10, `k = 10` is defensible and `k = 20` is waste; if half the ranks are beyond 10, your problem is ranking quality and a bigger `k` is the expensive way to hide it.
3. Cap by tokens, then by count, in that order. A fill loop that stops on a token count is four lines and gives you a real ceiling:

```python
def fill(ranked, budget, tokens_of):
    kept, used = [], 0
    for eid, score in ranked:
        cost = tokens_of[eid]
        if used + cost <= budget:
            kept.append((eid, score))
            used += cost
    return kept, used          # used is what the memory block actually costs
```

4. Do not read a token cap as recall protection. On this fixture it removed no retrieved answer; the recall loss was all above the cut, in the ranks that never entered the retrieved set. Use the token count to check whether your chosen `k` fits, and measure the rank tail to choose `k` in the first place.

The related problem on the same budget is the write side: what gets recorded, updated and superseded decides what the retriever can even rank. That protocol is a separate measurement in [agent memory write-path reliability](https://baeseokjae.github.io/posts/agent-memory-write-path-reliability-2026/), and the read path measured here assumes it was followed. For framework defaults in the same space, see [the agent memory framework comparison](https://baeseokjae.github.io/posts/agent-memory-comparison-2026/) and [the Zep review](https://baeseokjae.github.io/posts/zep-ai-agent-memory-review-2026/) that raises retrieval budgets without a fixture. If your budget pressure comes from conversation history rather than retrieved memory, [context compaction fidelity](https://baeseokjae.github.io/posts/agent-context-compaction-fidelity-2026/) measures the other consumer of the same window, and [the embedder context ceiling](https://baeseokjae.github.io/posts/local-embedding-context-ceiling-2026/) covers the input-side truncation this fixture avoids. The strategy-level version of the argument is in [bigger context windows versus smarter retrieval](https://baeseokjae.github.io/posts/bigger-context-windows-rag-smarter-2026/).

## Position is a second axis

Survival in the block is necessary, not sufficient. Liu et al. observed that retrieval-augmented accuracy is highest when the relevant passage sits at the beginning or end of the input and degrades when it must be found in the middle, including for models advertised as long-context ([Lost in the Middle, arXiv:2307.03172](https://arxiv.org/abs/2307.03172)). The fixture here measures inclusion and nothing about position: a packed block's ordering is deterministic from the rule, but no reader was run, so no claim is made that a surviving entry was used.

That paper is often cited as if it settled token budgets. It did not measure truncation of a k-item memory block; it measured where a passage sits. The same discipline applies to the retrieval numbers most often quoted in this area: Anthropic's contextual retrieval post reports a top-20-chunk retrieval failure rate falling from 5.7% to 3.7% with contextual embeddings, and to 1.9% with contextual embeddings plus contextual BM25 and reranking ([Anthropic, contextual retrieval](https://www.anthropic.com/news/contextual-retrieval)). That is document-chunk retrieval failure at top 20, not agent-memory recall and not a token budget. It is a real result about a different task, and it cannot be restated as a memory improvement.

## What this fixture does not tell you

- Token costs are per-entry estimates calibrated against two short assembled prompts, not exact counts of every prompt. The largest measured relative error on those two prompts was 19.2%; the sample is small because the larger verification pass hit a 120-second timeout.
- One embedder family, one model size. `all-minilm` is 384-dimensional and small; a larger embedder would change the rank distribution, and rank distribution is what set the knee at 10 here.
- The store is scanned exactly. A production store with an approximate index adds a second, unmeasured recall loss before ranking starts.
- The facts are synthetic and templated, four phrasings per question. Real user questions carry more surface variation, and real stores carry near-duplicate rows that inflate apparent recall.
- No reader model was run. Every recall figure is retrieval survival inside the memory block; none is answer accuracy.
- One host, one run, no retries, 50 questions per family. These are mechanism results with per-question rows published, not benchmark scores for any product.
- The two families differ in length by construction, so the 2.9× block-cost gap is a fixture parameter measured at two settings, not a survey of real memory stores.
- Nothing here was paid for. All inference ran locally on the host's own models, and unknown monetary cost stays unknown rather than being recorded as zero.

## Evidence and reproduction

First-party artifacts are published under this repository's `research/evidence/agent-memory-retrieval-context-budget-2026/bench/` directory:

- [`build_fixture.py`](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-retrieval-context-budget-2026/bench/build_fixture.py) — deterministic 500-entry store and 50 questions, stdlib only.
- [`measure.py`](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-retrieval-context-budget-2026/bench/measure.py) — Ollama embedding calls, exact cosine ranking, token calibration, the 72-cell matrix, assembled-prompt verification.
- [`fixture.json`](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-retrieval-context-budget-2026/bench/fixture.json) — the 500 entries with ids, dates and families.
- [`questions.json`](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-retrieval-context-budget-2026/bench/questions.json) — the 50 questions, each with its answer id and answer value.
- [`summary.csv`](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-retrieval-context-budget-2026/bench/summary.csv) — the 72 aggregated cells behind every table above.
- [`results.jsonl`](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-retrieval-context-budget-2026/bench/results.jsonl) — 1,800 per-question rows: rank, retrieved, kept, tokens, answer survival.
- [`calibration.json`](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-retrieval-context-budget-2026/bench/calibration.json) — both token models, the exact anchors, the assembled-prompt checks and their small sample.
- [`RESULT-CORRECTION-2026-11-24.md`](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-retrieval-context-budget-2026/bench/RESULT-CORRECTION-2026-11-24.md) — what the superseded model got wrong, the corrected cells and the removed claim.
- [`METHOD.md`](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-memory-retrieval-context-budget-2026/bench/METHOD.md) — host, model digests, the two defects fixed before this run and the deviations from the plan.

Reproduce it on any host with Ollama and the two models pulled:

```
python3 build_fixture.py ./bench-run
python3 measure.py ./bench-run --deadline-seconds 900
```

`measure.py` caches embeddings to `embeddings.json`, so a second attempt inside one session pays the embedding cost once. On the 2-vCPU host used here, embedding 550 texts took a few minutes and dominated the wall clock; the ranking and cell arithmetic are seconds. To measure your own store instead, replace the fixture texts and keep the token-counting path — the curve is the output, and the embedder name is the only line that has to change.

The useful conclusion is not that retrieval budgets are broken. It is that `top_k` and the memory budget are one decision and only the rank distribution tells you where to cut: on a store of short facts, ten memories cost 28% of a small budget; on a store of session summaries, the same ten are 81% of it, and raising `k` to 20 adds 75% more cost for no extra recall. The token cap tells you whether your chosen `k` fits; it did not, on this fixture, decide which answers survived.
