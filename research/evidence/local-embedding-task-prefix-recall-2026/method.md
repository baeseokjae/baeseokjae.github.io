# Method - local embedding task-prefix recall (2026-12-03)

Everything below ran on the assigned tree's local machine (CPU only, no GPU,
no paid services, scratch only under the task's $TMPDIR). The models are the
local Ollama daemon at http://127.0.0.1:11434.

## Exact commands

    cd research/evidence/local-embedding-task-prefix-recall-2026
    python3 scripts/run_experiment.py --out results.json \
        --deadline $(date -u -d '2026-12-03 07:09:30' +%s)

The script writes `fixtures/facts_60.json` (60 facts, 3 paraphrase documents
each = 180 documents, 30 probes), embeds every text through `POST /api/embed`
in batches of 16 (`input` is a list of strings), and scores exact cosine
between each probe vector and all 180 document vectors. It records recall@1,
recall@5, MRR, the mean/minimum gap between the correct fact's cosine and the
best-scoring distractor's cosine, per-probe rows, per-call `prompt_eval_count`,
and per-condition wall time.

## Conditions actually run (2026-12-03T06:59:54Z - 07:03:35Z)

| model | document prefix | query prefix | recall@1 | recall@5 | MRR | mean gap | min gap | sec |
|---|---|---|---|---|---|---|---|---|
| nomic-embed-text:latest | none | none | 0.7000 | 1.0000 | 0.8222 | 0.009718 | -0.041908 | 99.8 |
| nomic-embed-text:latest | none | `search_query: ` | 0.7333 | 1.0000 | 0.8389 | 0.009347 | -0.042756 | 22.0 |
| nomic-embed-text:latest | `search_document: ` | none | 0.7333 | 0.9333 | 0.8148 | 0.008910 | -0.020567 | 69.6 |
| nomic-embed-text:latest | `search_document: ` | `search_query: ` | 0.7333 | 0.9333 | 0.8094 | 0.008128 | -0.019606 | 24.9 |
| all-minilm:latest | none | none | 0.3667 | 0.7000 | 0.5272 | -0.009607 | -0.078539 | 3.4 |

The first nomic condition includes model load, and the daemon was shared with
the concurrent stage, so the wall times are not a benchmark of the models.

Model digests from `GET /api/tags` in the same session:
nomic-embed-text:latest `0a109f422b47`, all-minilm:latest `1b226e2802db`.
`snowflake-arctic-embed:33m` (`e8db018629b4`) was present but its conditions
were not run.

## Not run

- The 800-fact crowd condition (`fixtures/crowd_800.json`) and every arctic
  condition were cut to meet the attempt deadline. No result below depends on
  them, and no claim asserts anything about them.
- No repeat of any condition, so this run does not independently verify
  bit-stability of embeddings; only the planning note asserted it.
- No ANN index, reranker, chunking or production ingest path.

## Files

- `fixtures/facts_60.json` - generated fixture (facts, documents, probes).
- `scripts/run_experiment.py` - fixture generator, embed client, scorer.
- `results.json` - per-condition summary plus per-probe rank, correct cosine,
  best-distractor cosine and gap.
- `raw/*.md` - primary sources fetched 2026-12-03T06:58Z (nomic model card,
  Ollama API reference, all-MiniLM card; the snowflake-arctic-embed fetch
  returned an auth error and is recorded as failed, not used).
- `evidence-manifest.json` - file sizes and SHA256 digests.
