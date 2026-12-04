# Method — blank-chunk embedding probe (2026-12-03)

Environment: Ollama 0.20.3 (`GET /api/version`), local daemon at 127.0.0.1:11434,
CPU only, no GPU. Models already present locally: `nomic-embed-text:latest`
(0a109f422b47), `snowflake-arctic-embed:33m` (e8db018629b4), `all-minilm:latest`
(1b226e2802db).

Fixture (in `blank_probe_raw.json` under `fixture`): five blank variants
(`""`, `"   "`, `"\n"`, `"\t"`, `"  \n "`) and twelve ordinary operational facts.

Procedure (`probe.py`, copied from the run scratch dir, unmodified):
1. One batched call per model/endpoint with the 5 blanks followed by the 12 facts,
   asserting `len(embeddings) == len(input)`, recording dimensions and wall time.
2. Pairwise cosine among the five blank vectors; L2 norm of each.
3. Cosine of each blank vector against each fact; min/max. Fact-fact cosine mean.
4. `input: [""]` alone — status, count, dimension, norm.
5. `input: []` — status and returned count (recorded as an error when the client
   raised, with the HTTP status in the message).
6. Interleaved batch `[fact, "", fact, "   ", fact]` — count returned and whether
   the two blank slots collapse to cosine 1.0.

Endpoints: `POST /api/embed` (`{"model","input":[str,...]}`) and
`POST /v1/embeddings` (same body shape, response read from `data[i].embedding`).

Collection time: 2026-12-03T08:25:13Z, 6 conditions, ~50 s total wall time.

Limitations: 12 facts and 17 inputs per call — this is a contract probe, not the
200-fact ranking fixture. It does not measure recall, top-k entry, or threshold
admission counts; those come from the planning-run pilot dated 2026-11-25 and are
labelled as reused rather than re-measured. The 400 on `input: []` over
`/v1/embeddings` was observed once per model, not characterized further.
