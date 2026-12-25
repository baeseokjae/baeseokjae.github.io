# Evidence: local-llm-bilingual-tool-schema-tokens-2026

Deterministic token counting only. No weights, no inference, no server, no GPU.

## Files

- `measure.py` - defines the frozen corpus and does the counting. Corpus and code travel together.
- `measurement.json` - full raw output of the recorded run (`generated_at_utc` 2026-12-24T02:06:40Z).
- `corpus.txt` - human-readable dump of the frozen corpus (schema, system prompt, 12 turns x 2 languages, 4 mixed turns x 2 languages, 4 shared ASCII payload blocks).

## Reproduction

```
python -m venv .venv && .venv/bin/pip install tokenizers==1.0.0
curl -sSL -o tok_qwen.json  https://huggingface.co/Qwen/Qwen2.5-7B-Instruct/resolve/main/tokenizer.json
curl -sSL -o tok_llama.json https://huggingface.co/unsloth/Llama-3.2-3B-Instruct/resolve/main/tokenizer.json
curl -sSL -o tok_gemma.json https://huggingface.co/unsloth/gemma-2-9b-it/resolve/main/tokenizer.json
sha256sum tok_*.json
.venv/bin/python measure.py tok_qwen.json tok_llama.json tok_gemma.json "$(date -u +%Y-%m-%dT%H:%M:%SZ)"
```

Expected sha256 (recorded at download, 2026-12-24T02:04:59Z):

```
c0382117ea329cdf097041132f6d735924b697924d6f6fc3945713e96ce87539  tok_qwen.json   (7,031,645 bytes, vocab 151,665)
6b9e4e7fb171f92fd137b777cc2714bf87d11576700a1dcd7a399e7bbe39537b  tok_llama.json  (17,209,920 bytes, vocab 128,256)
3f289bc05132635a8bc7aca7aa21255efd5e18f3710f43e3cdb96bcd41be4922  tok_gemma.json  (17,525,357 bytes, vocab 256,000)
```

Frozen corpus: sha256 `157598800679313ac3eb8b3c157abae4452ef557b115fbb006a34eca1a3daced`, 8,154 bytes.

## Method notes

- Token counts are raw vocabulary tokens with no chat template and no special tokens, so they isolate the vocabulary from the template.
- Each of the 16 turns is counted twice: prose only, and prose plus the ASCII payload block the turn would realistically carry. The payload is identical in both language arms, which is what keeps the comparison fair; it also means the payload dilutes the measured language ratio (reported, not hidden).
- `fit_turns` cycles the frozen corpus so the number of turns that fit is not capped by the 16 turns in the fixture.
- `mix_8k` divides the window remaining after overhead by the mixed average turn cost, which is a different arithmetic from `fit_turns`; the two agree on family margins but not on every cell (llama-3.2 at 0% Chinese reads 50 in `mix_8k` against 49 in `fits` for 8,192 tokens). Both are published, and the article states the difference.
- Overhead subtracted per family: schema + system prompt, measured, not assumed (745 / 747 / 845 tokens).
- `tokenizers` 1.0.0 uses a compiled tokenizer (`Tokenizer.from_file(...).compile()`); counts were cross-checked against the earlier per-call API run of the same corpus (prose ratios identical to four decimals).

## What this evidence does not show

No model was run. Nothing here proves that a server truncates at these boundaries or that a tool call breaks; it counts the tokens that would have to fit. Llama-3.2 and Gemma-2 tokenizer files come from unsloth mirrors (upstream Meta and Google repositories are gated); vocab sizes match the published figures but byte-identity with the gated originals was not verified.
