---
title: "Ollama's Empty-Input Embedding: Five Whitespace Variants, One Vector, and the 0.50 Floor It Can Slip Past"
date: 2026-12-03T08:30:00+00:00
lastmod: 2026-12-03T08:30:00+00:00
tags:
  - ollama empty input embedding
  - blank chunk ingestion
  - ollama api embed
  - vector store duplicate rows
  - similarity threshold admission
  - markdown chunking empty chunk
  - batch alignment embeddings
  - nomic-embed-text
  - all-minilm embedding
  - snowflake arctic embed
  - agent memory hygiene
  - ingest validation
description: "Ollama 0.20.3 returns HTTP 200 and one unit vector for an empty string, and five whitespace variants collapse to cosine 1.000. Measure where that vector sits before trusting a similarity floor: it is admitted on nomic-embed-text, and near-orthogonal on all-minilm."
draft: false
cover:
  image: "/images/ollama-blank-chunk-embedding-2026-presentation.svg"
  alt: "Two-panel diagram. Left: five whitespace-only inputs (empty, spaces, newline, tab, mixed) each map to the same single point labelled cosine 1.000. Right: a 0.00 to 0.80 cosine axis with a dashed 0.50 relevance floor; nomic-embed-text blank-vs-fact range 0.482 to 0.546 straddles the floor, snowflake-arctic-embed 0.562 to 0.630 sits above it, all-minilm minus 0.017 to 0.129 sits far below it, with fact-to-fact means marked at 0.498, 0.712 and 0.172."
  relative: false
schema: "schema-ollama-blank-chunk-embedding-2026"
---

An ingest pipeline that splits markdown or extracted PDF text on blank lines will eventually hand its embedding call a chunk that contains nothing. The call succeeds. The response is well formed: HTTP 200, one vector, the model's full width, unit length. Nothing in the client's error handling fires, and a `len(vectors) == len(inputs)` assertion passes, because the server returned one vector per input exactly as promised.

That is the whole problem. A failed chunk is easy to reason about; a chunk that embeds into a perfectly normal-looking vector is not. This article measures what Ollama actually returns for empty and whitespace-only input across three local embedders and both of its embedding endpoints, then measures where that vector lands relative to real prose, because that distance is what decides whether a similarity floor protects a store or quietly waves the blank through.

Chunk-size tuning is a different lever. The earlier [chunk-granularity experiment](https://baeseokjae.github.io/posts/agent-memory-chunk-granularity-recall-2026/) varies how much text each chunk holds and measures what that does to recall; this article holds the split rule fixed and varies only whether the resulting text is empty.

The short answer: the response contract is uniform for the inputs tested — all five whitespace variants become the *same* point, at cosine 1.000 with every other blank — but the consequence is not. On `nomic-embed-text` the blank sits inside the ordinary fact-to-fact similarity range and a 0.50 floor admits it for most queries. On `all-minilm` it is near-orthogonal and the same floor rejects it. Treating the second observation as the general rule is how a store acquires a row that competes with every real memory.

## What the API documents, and what it does not

Ollama's embedding endpoint takes `model` and `input`, where `input` is "one of string, array of string" — "Text or array of texts to generate embeddings for" — and answers with `embeddings`, an array of vectors ([Ollama embedding API reference](https://docs.ollama.com/api/embed)). The repository documentation describes batched requests the same way, including a mixed-modality batch of text, image and audio objects, and it documents `truncate` (default true) for inputs that exceed the context window ([ollama/docs/api.md](https://raw.githubusercontent.com/ollama/ollama/main/docs/api.md)). Neither page places any constraint on empty strings, and neither mentions whitespace-only input at all.

So an empty chunk is not an error case the documentation covers. It is an input that falls through the documented shape into whatever the model does with no tokens. The OpenAI-compatible surface adds a second path to the same models: pointed at `base_url="http://localhost:11434/v1/"` with the placeholder key `ollama`, clients that speak the OpenAI API reach embeddings through `/v1/embeddings` ([Ollama OpenAI compatibility](https://docs.ollama.com/api/openai-compatibility)). That page describes the surface as a supported subset, and says nothing specific about embedding error behaviour.

## Six conditions, one vector

A probe run on 2026-12-03 against Ollama 0.20.3 on a CPU-only host sent the same fixture to three locally installed embedders over both endpoints: five blank variants (`""`, `"   "`, `"\n"`, `"\t"`, `"  \n "`) followed by twelve ordinary operational facts, seventeen inputs in one batch. The script, raw output and method note are published: [probe.py](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ollama-blank-chunk-embedding-2026/probe.py), [blank_probe_raw.json](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ollama-blank-chunk-embedding-2026/blank_probe_raw.json), [METHOD.md](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ollama-blank-chunk-embedding-2026/METHOD.md).

| Condition | Dims | Vectors returned | Max cosine among blanks | Blank L2 norm | Empty batch `input: []` |
| --- | --- | --- | --- | --- | --- |
| nomic-embed-text / `/api/embed` | 768 | 17/17 | 1.000000 | 1.000000 | 200, 0 embeddings |
| nomic-embed-text / `/v1/embeddings` | 768 | 17/17 | 1.000000 | 1.000000 | HTTP 400 |
| snowflake-arctic-embed:33m / `/api/embed` | 384 | 17/17 | 1.000000 | 1.000000 | 200, 0 embeddings |
| snowflake-arctic-embed:33m / `/v1/embeddings` | 384 | 17/17 | 1.000000 | 1.000000 | HTTP 400 |
| all-minilm / `/api/embed` | 384 | 17/17 | 1.000000 | 1.000000 | 200, 0 embeddings |
| all-minilm / `/v1/embeddings` | 384 | 17/17 | 1.000000 | 1.000000 | HTTP 400 |

Three facts follow directly from that table and the raw record behind it. First, a single `input: [""]` returns one unit-norm vector at the model's full width, so there is no null, no zero vector and no missing element to test for. Second, all five whitespace variants are the same point: pairwise cosine 1.000000 means |1 − cos| < 5 × 10⁻⁷ given the six-decimal rounding in the record, so the variants tested here — empty string, spaces, newline, tab and a mixed sequence — land in one place; other Unicode whitespace was not measured. Because they are one point, they are one row that survives deduplication rather than many that might be noticed as volume. Third, positional alignment is preserved: an interleaved batch of `[fact, "", fact, "   ", fact]` returned five vectors with the two blank slots again at cosine 1.0, and the seventeen-input batch returned seventeen vectors containing five blanks. A count assertion is therefore blind to exactly the input a validation step would want to catch.

The one place the two endpoints disagree is the empty *batch*. `input: []` returns HTTP 200 with zero embeddings through `/api/embed`, but the OpenAI-compatible path raised HTTP 400 on all three models. That is a validation difference, not a vector difference: the measured 17-input batch, which contains five empty strings, succeeded 17/17 on both endpoints, so a batch with real inputs behaves identically on the two paths; the 400 is confined to an entirely empty list. It was observed once per model and is not characterised further here.

## Where the blank actually lands

Cosine to a blank tells you nothing on its own. The number that matters is the blank's cosine to ordinary facts relative to the distribution of fact-to-fact cosines in the same model, because that is the scale a relevance threshold is tuned against. The same probe measured both.

| Embedder | Blank vs fact (min–max) | Fact vs fact (mean) | Verdict at a 0.50 floor |
| --- | --- | --- | --- |
| nomic-embed-text (768d) | 0.482 – 0.546 | 0.498 | Admitted: inside the fact-fact range |
| snowflake-arctic-embed:33m (384d) | 0.562 – 0.630 | 0.712 | Admitted: below fact-fact, above 0.50 |
| all-minilm (384d) | −0.017 – 0.129 | 0.172 | Rejected by a wide margin |

For `nomic-embed-text`, the blank's whole range brackets the mean similarity between two unrelated facts (0.498). A 0.50 cutoff tuned so that real facts pass will admit the blank for a meaningful share of queries, and it is not close enough to the boundary to be caught by nudging the threshold up or down. The earlier [similarity-threshold experiment](https://baeseokjae.github.io/posts/agent-memory-similarity-threshold-drops-constraints-2026/) measures the same kind of cutoff against real constraint facts; here the row the cutoff fails to exclude is empty, and a floor tight enough to exclude it would also drop real facts that score in the same range. The 200-fact pilot recorded on 2026-11-25 puts numbers on that: with the five blanks stored as rows, the blank's median rank among 200 facts was 63 (min 43, max 80) across twenty paraphrase queries, it passed a 0.50 floor for 18 of 20 queries and a 0.45 floor for 20 of 20 — while recall@5 stayed at 20/20 with and without the blank rows and the blank never entered the top five. That combination is the honest shape of this failure: a retrieval-damage-free, ranking-invisible row that nevertheless qualifies as a match.

`snowflake-arctic-embed:33m` is the same story with more headroom: blank-to-fact similarity runs 0.562–0.630, comfortably above 0.50, but still well below the 0.712 mean between two facts, so the blank passes a floor without ever resembling the best answer. `all-minilm` is the counter-example that keeps the claim from becoming a general rule. There the blank sits at −0.017–0.129 against a fact-fact mean of 0.172; a 0.50 floor rejects it outright and the mechanism above simply does not apply.

## Deduplication does not remove the row, it elects one

A reasonable first instinct is that a store that deduplicates embeddings will clean this up. It will not. Duplicate detection over vectors either merges exact or near-duplicates by keeping one representative, or refuses the second insert; both outcomes leave exactly one blank row in place, because all five whitespace variants are the same point (cosine 1.000). The merge is working as designed: five inputs collapse to one vector, which is correct arithmetic and the opposite of what the store needs. What readers should take from this is arithmetic, not a store measurement — this probe did not run a database, so the merge behaviour is a consequence of the measured identity, and the row count after dedupe is one, not zero.

The second instinct — "the blank will be crowded out by real matches, so it does not matter" — holds for ranking and fails for gating. Rank order is decided by the top of the list, and the pilot found no top-5 intrusion at all. But an "any match" gate asks a different question: did anything clear the floor? In the pilot, the blank cleared 0.50 for 18 of the 20 queries, so for those 18 a gate that only asks whether some row cleared the floor returns a match even though the blank is not the target. The pilot did not include queries whose answer is absent from the corpus, so how often such a gate would be satisfied when nothing relevant exists is untested; what it does establish is that on ordinary in-corpus queries the blank already clears the floor, and a downstream step that reads "any row above 0.50" as evidence of relevance cannot rely on that signal. That consequence is scoped by the table above: it holds where the blank clears the floor (nomic-embed-text, and by cosine geometry snowflake-arctic-embed:33m), and it does not hold for `all-minilm`, where the blank is far below any useful floor and an empty result set remains reachable.

None of this is visible in logs. The request succeeded, the response had the documented shape, the vector count matched the input count, and the stored row has no field that says "this chunk was whitespace". The only place the failure is legible is the input text — which is exactly what an ingest pipeline discards after embedding. The [context-ceiling experiment](https://baeseokjae.github.io/posts/local-embedding-context-ceiling-2026/) covers the adjacent failure — input silently truncated at the model's context limit; there the text is cut, here it is empty, and in both cases the write looks successful.

## The guard: reject empties before they become vectors

The fix belongs in the client, at the point where chunk text becomes a request. A dozen lines cover the four failures this probe demonstrated: whitespace-only chunks reaching the API, count assertions that cannot see them, batch misalignment being assumed rather than checked, and the same blank being stored repeatedly under different whitespace.

```python
import hashlib

def prepare(chunks):
    kept, seen = [], set()
    for chunk in chunks:
        text = chunk.strip()                      # 1. whitespace-only -> ""
        if not text:                              # 2. skip instead of embedding
            continue
        key = hashlib.sha256(" ".join(text.split()).encode()).hexdigest()
        if key in seen:                           # 3. dedupe on normalized text
            continue
        seen.add(key)
        kept.append((key, text))
    return kept

def embed_batch(client, model, prepared):
    inputs = [text for _, text in prepared]
    if not inputs:
        return []                                 # 4. never send an empty batch
    vectors = client.embed(model=model, input=inputs)["embeddings"]
    assert len(vectors) == len(inputs), "alignment lost"   # 5. still assert
    return [(key, vec) for (key, _), vec in zip(prepared, vectors)]
```

Three details matter more than the line count. The emptiness test runs on `strip()`ped text, because `"\n"` and `"  \n "` are the variants a markdown splitter produces and a bare `if not chunk` will not catch them. The dedupe key is computed over normalized text rather than the vector, so a legitimate near-duplicate sentence is not silently dropped — the store keeps both, and only exact whitespace-equivalent text is skipped. And the length assertion stays, because it is still the cheapest way to catch a provider that changes its batching behaviour; it just cannot be the only check.

If a store must keep a row for every source chunk (for traceability, say), the alternative to skipping is storing the chunk with no embedding and an explicit `embedded: false` flag, so retrieval queries never consider it. Storing a placeholder vector — zeros, or a copy of the chunk hash — is the option to avoid: a zero vector has undefined cosine similarity in many index implementations and a synthetic vector re-introduces the competition this whole exercise is about.

## Reproducing the measurement

The probe is standard-library Python against a local daemon, and the raw record is the exact JSON the article's tables were built from. With Ollama running and the three model tags pulled, `probe.py` reproduces six conditions and prints the counts, dimensions, blank-pair cosines, norms and blank-versus-fact ranges. The expected values are the ones in the two tables above; the fastest check is that every condition prints `17/17` and `1.000000` for the maximum pairwise cosine, and that `all-minilm` prints a negative minimum blank-versus-fact cosine while the other two print positive ranges near 0.5 and 0.6.

Two honest limits on that recipe. The probe establishes the response contract and the cosine geometry with twelve facts; it does not reproduce the 200-fact ranking or the per-query admission counts, which come from the 2026-11-25 pilot and are labelled as reused rather than re-measured. And the run covers one Ollama build (0.20.3) on CPU with three small local embedders; a hosted embedding service, a frontier model, or a different Ollama release may return something else for an empty string, which is why the version is named everywhere the numbers appear.

## What would change the conclusion

If a future build rejects empty input with a 4xx, or returns a zero vector instead of a unit vector, the contract claim disappears and the guard becomes a nicety rather than a requirement. If a model places the blank near the corpus centroid — as `nomic-embed-text` and `snowflake-arctic-embed:33m` do relative to their own fact distributions — a floor tuned on real pairs will keep admitting it, and the dedupe argument still holds because there is only ever one such point. If a model places it near zero, as `all-minilm` does, the row is inert and the failure is confined to stores that accept every vector without a floor at all.

What the evidence does not support is a claim that blank rows damage top-5 retrieval. The pilot found no such damage at 200 facts, and this article does not assert one. The damage measured here is narrower and easier to miss: a row that is indistinguishable from a real memory, that survives deduplication by design, and that can answer "did anything match?" with a truthful-sounding yes.
