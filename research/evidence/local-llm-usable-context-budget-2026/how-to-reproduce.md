# Rebuild the GGUF cache estimates

Use Python 3.10+ with the three Python files in one directory. No packages or network access are required. The generator writes beside its script unless given an explicit output path.

```sh
python3 -B test_budget.py
python3 -B kv_budget_table.py
python3 -B kv_budget_table.py --reserve 2 --output reserve2.json
```

The tests create synthetic v2 and v3 metadata in memory (36 layers, eight KV heads, 128 each for K and V). Expect 147456 f16 and 78336 q8_0 bytes per token. They also exercise invalid versions, truncation, unsupported architecture and widths, absent or invalid sizes, zero floor and 24 GiB caps. These fixtures contain no weights.

For a complete local file, substitute its path:

```sh
python3 -B gguf_kv_probe.py model.gguf --card 24 --reserve 1 --trial 12288
```

The reader expects explicit scalar dimensions, one file, little-endian v2/v3 and one of qwen3, qwen3moe, llama or gpt-oss. It rejects nested arrays and metadata above 64 MiB. Do not use a partial download: size comes from the filesystem, and the reader does not validate tensor integrity. Only apply the calculation to uniform KV geometry. Sum K and V widths, multiply by KV heads and layers, then multiply by 2 for f16 or 34/32 for q8_0 (whole blocks). This is payload at full retention. The result does not model padding, sliding eviction, CPU placement, multimodal inputs or shared prefixes.

For each precision divide nonnegative remaining bytes after file and reserve by the rate, floor the result, then cap at header context. Trial margin instead subtracts the requested cache from the signed remainder. Check above_cap separately. The table uses a 16384-token trial, distinct from the article's 12288 starting point.

## Checks on 2026-12-28 UTC

Between 08:45 and 08:49, compared five HTTP 206 prefixes with pinned config files and repeated the range reads at immutable revisions. To audit any row, request bytes 0 through prefix_bytes minus one from its url. Check prefix_sha256 and the Content-Range total against file_bytes, then parse the prefix with the reader's parse function on a binary stream. Compare against config_url (use text_config for Mistral) and config_sha256. The generator records both sets of fields and checks layers, both head counts, widths and sliding window. Qwen's header cap is 32768 despite 40960 config positions. The gpt-oss metadata ends at byte offset 12980918, beyond 12 MiB; the 32 MiB prefix covers it. Other prefixes were 12 MiB.

Use the article's Hugging Face listings: match rfilename, size and lfs.sha256, not the final CDN ETag. The listing can move; use the commit in the download URL for the exact revision. No full weight digest was recomputed here.

At 08:51 UTC all three test groups passed. Regeneration matched the JSON byte for byte. With a 2 GiB reserve the 32B estimate was 14725. The CLI ran on all five verified prefixes in sparse files extended to published lengths for the size calculation, not on complete weights. Qwen3-32B at 12288 gave a 1.595064 GiB f16 margin. No inference or device measurement.

SHA-256 of the files used:

- gguf_kv_probe.py: `8abc37ad395f6f344997274c74aef2e1e1297f96d7c755569a4f042aa1bf2f53`
- kv_budget_table.py: `c6fb6db80f4bf8c4371a78d63bf14d91fe0bd850cff78f4e33a47057f153cc34`
- test_budget.py: `f51c642701919cff5fbdb7b0eb7daf2e882ee77a5735cbd1e763b8f642ef83f0`
- kv_budget_table.json: `924c113721d3feca3e0d833e09c0e1cb7fbc203d7002c68eb246efba6a9625be`
