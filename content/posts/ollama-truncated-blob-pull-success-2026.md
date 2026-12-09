---
title: "Ollama Pull Reported Success, Model Won't Load: Diagnose a Truncated Blob"
date: 2026-12-07T10:50:00+00:00
tags:
  - ollama pull success model fails to load
  - ollama truncated blob
  - ollama sha256 digest verification
  - ollama skipverify cache hit
  - ollama blob partial file
  - gguf tensor offset exceeds file size
  - ollama model corrupt download
  - ollama manifest layer size
  - ollama 500 embed error
  - ollama pull not repairing model
description: "A blob on disk can be shorter than its manifest layer while `ollama pull` keeps printing 'verifying sha256 digest' and 'success'. Measured on Ollama 0.20.3: the exact error, the file check that proves it, and the one-blob repair that worked."
draft: false
cover:
  image: "/images/ollama-truncated-blob-pull-success-2026.png"
  alt: "Two-part diagram: a manifest layer declaring 45,949,216 bytes beside an on-disk blob of 20,000,000 bytes, and the pull path where a cache-hit layer skips verification while still printing 'verifying sha256 digest' and 'success'."
  relative: false
schema: "schema-ollama-truncated-blob-pull-success-2026"
---

A pull finishes. The progress bars reach 100%, the client prints `verifying sha256 digest`, then `writing manifest`, then `success`, and exits 0. A minute later the model refuses to load, and the error talks about a tensor and a byte offset instead of a file:

```text
tensor "token_embd.weight" offset+size (24196384) exceeds file size (20000000)
```

Nothing in that message says "your download is incomplete". So the reader picks one of three explanations and usually picks wrong: the model is incompatible with this Ollama build, the GGUF published by the model author is broken, or the download is somehow still partial. Acting on the first two ends in a switched model or a bug report filed against the wrong project. Acting on the third by deleting the whole models directory re-downloads every model on the machine to fix one file.

This article answers the question at file level with three probes on one Ollama 0.20.3 host rather than a general theory: which on-disk state actually produces that error, how to prove a blob is short by comparing it to the manifest layer, why re-running pull prints success instead of repairing it, and the one-file repair, measured on the truncated store.

## The error names a tensor, not a file

Ollama reads a model file through its GGUF loader. In the 0.20.3 build measured here, the loader walks the tensor list, computes each tensor's end position as `llm.tensorOffset + tensor.Offset + tensor.Size()`, and compares that number with the file size; if the tensor would run past the end of the file, it returns a plain error carrying both byte counts ([ollama/ollama v0.20.3 fs/ggml/gguf.go](https://github.com/ollama/ollama/blob/v0.20.3/fs/ggml/gguf.go#L261)). It is a length check, not a format check. It has no idea whether the file came from a bad publisher or from a good publisher and a bad local write, so the message contains no path, no digest, and no hint that the file's length is the problem. Every source link in this article points at the v0.20.3 tag that produced these numbers, because line numbers move between releases.

In the message above, the loader computed that the tensor ends at byte 24,196,384 of the file — the model's tensor-data offset plus that tensor's own offset plus its byte size — and the file is only 20,000,000 bytes long. The tensor therefore runs 4,196,384 bytes (about 4.2 MB) past the end of the file, while the file itself is 25,949,216 bytes (about 26 MB) short of the 45,949,216-byte layer the manifest declares. Those are two different gaps against two different reference points, and it is worth reading the numbers literally. `offset+size` is an absolute end offset inside the file; `file size` is what `stat` reports. If the second number is round — 20,000,000, or 1,000,000,000, or a power of two — suspect an interrupted copy, a quota, or a restore that stopped, not a model release.

## Prove it against the manifest before blaming the model

The ground truth for a pulled model is its manifest, not the tag page and not the file's name. Ollama stores it under `~/.ollama/models/manifests/registry.ollama.ai/library/<model>/<tag>` as JSON with a `layers` array; each entry carries a `digest` of the form `sha256:…` and a `size` in bytes. For `all-minilm:latest` the model layer declares 45,949,216 bytes with digest `sha256:797b70c4edf85907fe0a49eb85811256f65fa0f7bf52166b147fd16be2be4662`. Blobs live in `~/.ollama/models/blobs/` with the digest's colon replaced by a hyphen: `sha256-797b70c4edf8…`.

Comparing the two is five lines of Python and one `stat`. Save this as `verify-blob.py`, run it as `python3 verify-blob.py <manifest.json> ~/.ollama/models`, and it reports every layer as OK, MISSING or BAD before you touch a single file:

```python
import hashlib, json, os, sys

manifest_path, models_dir = sys.argv[1], sys.argv[2]
manifest = json.load(open(manifest_path))
for layer in manifest["layers"]:
    digest, size = layer["digest"], layer["size"]
    path = os.path.join(models_dir, "blobs", digest.replace(":", "-"))
    if not os.path.exists(path):
        print(f"MISSING  {digest} manifest={size}")
        continue
    actual = os.path.getsize(path)
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    ok = actual == size and "sha256:" + h.hexdigest() == digest
    print(f"{'OK' if ok else 'BAD':7} {digest} manifest={size} disk={actual}")
```

A BAD line is decisive: the file on disk is not the file the manifest describes, so the model author and the GGUF format are both irrelevant. `MISSING` is a different problem with a different fix. If the manifest itself is what you doubt, the layer sizes and digests can be read and audited without pulling; the method for that is in the [GGUF artifact forensics walkthrough](/posts/ollama-gguf-artifact-forensics-2026/), which is about reading manifests rather than about whether your copy of a blob is intact.

![The manifest layer declares 45,949,216 bytes for the model blob; the file on disk holds 20,000,000. On the pull path a layer already present is treated as a cache hit, marked skipVerify, and skipped — while the client still prints verifying sha256 digest and success.](/images/ollama-truncated-blob-pull-success-2026.png)

## Why the re-pull reports success

The pull path in `server/images.go` decides per layer whether the blob is already present, records that as a cache hit, and stores the result in a `skipVerify` map ([ollama/ollama v0.20.3 server/images.go](https://github.com/ollama/ollama/blob/v0.20.3/server/images.go#L623-L652)). Immediately after that decision the pull emits its progress status `verifying sha256 digest`, then loops over the layers and `continue`s past every layer marked `skipVerify` (status at L638 and the skip at L640 in the same file). The status is unconditional. The verification is not.

When verification does run, it is strict. `verifyBlob` opens the blob, hashes it, and compares the result to the expected digest, returning `digest mismatch, file must be downloaded again` ([ollama/ollama v0.20.3 server/images.go](https://github.com/ollama/ollama/blob/v0.20.3/server/images.go#L1010-L1028)); on that mismatch the pull loop in the same file removes the offending blob ([ollama/ollama v0.20.3 server/images.go](https://github.com/ollama/ollama/blob/v0.20.3/server/images.go#L623-L652)). So the codebase does have a self-healing path for corrupt blobs. It is simply not reachable for a layer the pull decided was already on disk.

The public documentation does not warn about this. The Pull a Model section lists the terminal sequence as `verifying sha256 digest`, `writing manifest`, `removing any unused layers`, `success`, with no note that any of those steps can be skipped ([ollama/ollama v0.20.3 docs/api.md](https://github.com/ollama/ollama/blob/v0.20.3/docs/api.md#L1605-L1619)). The status text is therefore a claim about intent, not a proof about the bytes. This matters for automation: a CI job that greps the pull output for `success` will pass on a store that cannot load a model.

## What this looked like when measured

One host, Ollama 0.20.3, Linux, 2 vCPU, no GPU, a private `OLLAMA_MODELS` tree populated with the public `all-minilm:latest` manifest and its four blobs copied from the system store, and a second `ollama serve` on a loopback port so nothing touched the shared daemon. The copied model blob was truncated to exactly 20,000,000 bytes with `truncate(1)`. `/api/embed` then returned HTTP 500 with the tensor error quoted at the top of this article. `ollama pull all-minilm:latest` printed the four progress lines, `verifying sha256 digest`, `writing manifest` and `success`, and exited 0. The file was still 20,000,000 bytes afterwards, with sha256 `6ff2b6dcc4e51677ca5ec62805f5a78ef9b986ac61e6d98306acaf2444630ced`. The second `/api/embed` returned the identical 500, byte for byte.

That is the whole false-success loop in one pass: the pull did not download, did not verify, did not repair, and did not fail.

## An interrupted pull does not leave this state

The tempting story — "the transfer was cut off and left a short file" — is the one part of this that the measurement contradicts, and it is worth stating plainly because it changes the diagnosis. Killing a real pull is not the same as truncating a file.

A second probe started from a clean private store and ran `timeout -s KILL 1 ollama pull all-minilm:latest`. After the kill there was no final-named blob at all. There were two files: `sha256-797b70c4edf8…-partial`, 45,949,216 bytes because it is a sparse file truncated to the declared total, and `sha256-797b70c4edf8…-partial-0`, 49 bytes of real content. That layout is what the code does by construction: the download opens `<digest>-partial` and truncates it to the total size before writing chunks ([ollama/ollama v0.20.3 server/download.go](https://github.com/ollama/ollama/blob/v0.20.3/server/download.go#L218-L230)), and only renames it to the final digest name after every part completes ([ollama/ollama v0.20.3 server/download.go](https://github.com/ollama/ollama/blob/v0.20.3/server/download.go#L322-L326)). A later pull globs `<digest>-partial-*` and reuses the parts it finds ([ollama/ollama v0.20.3 server/download.go](https://github.com/ollama/ollama/blob/v0.20.3/server/download.go#L128-L140)).

Re-running pull on that state exited 0 and produced a correct 45,949,216-byte blob with sha256 prefix `797b70c4edf85907`, after which `/api/embed` returned HTTP 200 with a 384-dimension vector. One kill point, one trial, so this is a code-level explanation plus a single confirming observation rather than a claim that every interruption heals everywhere. But it is enough to rule out the common story: the truncated final-named blob is not what a killed pull leaves. Something outside the pull path produced it — a copy that stopped, a restored volume, a `truncate`, a disk-full write from another process, a container layer extracted short. The symptom is real; the usual cause attributed to it is wrong.

## States, what was measured, and what was not

| On-disk state | What the pull does | Load result | Measured in this run |
|---|---|---|---|
| Final-named blob short of its manifest size | cache hit, `skipVerify`, prints `verifying sha256 digest` then `success`, rewrites nothing | HTTP 500, tensor `offset+size` exceeds file size | yes — probe A: truncated to 20,000,000 bytes, pull run once, identical 500 before and after |
| Final-named blob deleted on its own, then pulled | no cache hit, real download of the full 45,949,216-byte layer, digest verified after the download completes (`verifyBlob` hashes the final-named blob and removes it on mismatch) | HTTP 200, 384-dimension vector | yes — probe C: the truncated blob deleted alone, pull re-downloaded it in 4.3 s, other layers byte-identical |
| Authentic interrupted pull (`-partial`, `-partial-0`, no final blob) | resumes from parts, rewrites, verifies | HTTP 200 after the clean re-pull | yes — one kill at 1 s, one trial |
| Final-named blob missing entirely | not exercised here | not exercised here | no |
| Zero-length final-named blob | not exercised here | not exercised here | no |
| Manifest layer size or digest altered locally | not exercised here | not exercised here | no |

The three unexercised rows are the honest edge of this article. A missing blob and a zero-length blob are plausible neighbours of the measured state, and a manifest edited by hand is a real if rarer failure, but this run did not produce them and no error text is quoted for them here. The table is a map of what is known and where the map ends, not a complete fault tree.

## The repair that was tested

Delete the single blob the verifier marked BAD, and pull the tag again. Probe C ran that sequence on the already-truncated store rather than on a clean one: with the model blob at 20,000,000 bytes and `/api/embed` returning the tensor error, that one file was removed — there were no `-partial` siblings to delete — and `ollama pull all-minilm:latest` ran against the private store. The layer had no cache hit, so the pull downloaded the full 45,949,216 bytes, printed `verifying sha256 digest`, `writing manifest` and `success`, and exited 0 after 4.3 seconds. Afterwards the blob was 45,949,216 bytes with sha256 `797b70c4edf85907…`, matching the manifest digest; the other three layer blobs were unchanged in both size and sha256; and `/api/embed` returned HTTP 200 with a 384-dimension vector. That is one file touched, one layer re-downloaded, and no effect on any other blob in the store.

```bash
# 1. prove which file is wrong (verify-blob.py prints BAD for it)
python3 verify-blob.py ~/.ollama/models/manifests/registry.ollama.ai/library/all-minilm/latest \
                        ~/.ollama/models

# 2. remove only that blob, then pull the tag again
rm ~/.ollama/models/blobs/sha256-797b70c4edf85907fe0a49eb85811256f65fa0f7bf52166b147fd16be2be4662
ollama pull all-minilm:latest

# 3. re-verify before the next load attempt
python3 verify-blob.py ~/.ollama/models/manifests/registry.ollama.ai/library/all-minilm/latest \
                        ~/.ollama/models
```

Deleting the whole models directory also works, and it is the wrong default: it turns a one-blob re-download of 45.9 MB into a re-download of every model on the machine, which on a metered link is the difference between seconds and hours. Deleting the store is justified when the verifier marks several layers BAD across several models, when the manifests themselves are suspect, or when the blob directory's ownership and permissions are already wrong — in other words, when the evidence points at the store rather than at one file. With one BAD line, repair one file.

## Preventing the next one

- Verify after anything that moves the models directory: a copy to a new disk, a restore from backup, a container image build, a `docker cp`. The verifier above is cheap; the hash pass on a large model is the only cost.
- Watch free space during a pull on small volumes. The `-partial` file is sparse and sized to the whole blob, so a nearly full disk is not always obvious from a directory listing.
- Treat `success` in pull output as a statement about the pull's own bookkeeping, not about the bytes. If a deploy depends on a model loading, call an endpoint that actually loads it.
- Keep the manifest digest next to the model tag in CI configuration, and check the blob against it before the job starts serving. A tag can move; a digest cannot.

Two boundaries are worth keeping straight. A blob's byte length is a storage fact, not a statement about runtime memory: a 46 MB file does not tell you how much RAM the model needs when it loads. That distinction, and the arithmetic that separates the two, is the subject of the [quant and bits-per-weight audit](/posts/ollama-tag-quant-bits-per-weight-audit-2026/). And the error shapes returned by `/api/embed` and `/api/generate` differ by endpoint and by failure: a truncated blob gives the tensor error above, while a request-level problem gives a different body entirely, which is covered in the [local API integration guide](/posts/ollama-api-local-llm-integration-developer-guide-2026/).

The raw records behind the measured rows — three JSON probe records, one console transcript, and the method notes — are author-side files kept with this job's records and are not published as a downloadable dataset. The verification script above is the part of the method that reproduces the check on your own machine, and it is the only tool you need for the diagnosis.

## What this does not establish

One host, one Ollama version, one small model, one kill offset, and one run of the one-blob repair. The false-success state was created with `truncate(1)`, not by a real copy, restore or disk-full event, so the trigger list is inference from the file layout plus the observed pull behaviour rather than a captured incident. macOS, Windows, Docker volumes and older releases were not tested and may differ in both error text and resume behaviour. No monetary cost was incurred; all probes were local, CPU-only, and used the public registry only for the pull.

If you are sitting in front of a model that will not load after a pull that said `success`, the order that works is: hash the blob against the manifest, believe the mismatch, delete one file, pull once, verify again. The model author is almost certainly not involved.
