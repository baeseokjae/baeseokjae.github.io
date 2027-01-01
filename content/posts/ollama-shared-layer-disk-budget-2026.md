---
title: "Ollama disk space: what would removing a tag free?"
description: "Compare the blobs an Ollama tag uses with those other tags still need. A four-tag example shows why the smallest model can free the most payload."
date: 2026-12-31T06:24:15+00:00
lastmod: 2026-12-31T06:24:15+00:00
draft: false
tags: ["Ollama", "Local LLMs", "Storage", "Python"]
schema: schema-ollama-shared-layer-disk-budget-2026
cover:
  image: /images/ollama-shared-layer-disk-budget-2026.png
  alt: "Synthetic Ollama example with alias kept: removing base alone leaves zero exclusive bytes, variant alone 700 bytes and control alone 2,523 bytes."
  hidden: false
  hiddenInSingle: false
---

Count only the blobs that **no retained tag needs**. Start with the files your removal candidates reference, then exclude any that another tag will still use. A model’s listed size alone can’t tell you how much disk space you’ll get back.

In a miniature store, `base` points to 4,417 bytes of files. Remove that name but keep its alias and every byte still has a user. The smallest tag, `control`, points to just 2,523 bytes. It’s the only single tag that covers a 1,800-byte shortfall in this example.

## Which tags cover the shortfall?

The four tags below are synthetic. Each row starts with all four present. The byte column counts config and layer files that lose their last reference, excluding the tag’s own manifest file.

| Remove | Keep | Payload (B) | Enough? |
|---|---|---:|---|
| base | alias, variant, control | 0 | No |
| alias | base, variant, control | 0 | No |
| variant | base, alias, control | 700 | No |
| base, alias | variant, control | 300 | No |
| base, variant | alias, control | 700 | No |
| control | base, alias, variant | 2,523 | Yes |
| base, alias, variant | control | 5,117 | Yes |
| base, variant | alias missing from inventory, control present | Unknown | Unknown |

If you still use `control`, the expensive choice is giving up all three other names. They share a 4,096-byte weight file and a 21-byte config. The alias also shares the 300-byte template with `base`. Removing both names leaves just that template unreferenced, because `variant` still uses the weights and config.

Now include `variant` in the same plan. Its 700-byte parameters file goes into the count along with the shared files: 300 + 700 + 4,096 + 21 = 5,117 bytes. Adding the three individual estimates would have given you only 700.

## How to count your own tags

In [Ollama v0.20.3](https://api.github.com/repos/ollama/ollama/commits/v0.20.3), the [model list](https://github.com/ollama/ollama/blob/8c8f8f3450d39735355fc6cd7f2e436c8aa42ab1/server/routes.go#L1394-L1427) reports [the sum of config and layer sizes](https://github.com/ollama/ollama/blob/8c8f8f3450d39735355fc6cd7f2e436c8aa42ab1/manifest/manifest.go#L16-L33) for each manifest. A manifest is a file that says which blobs a tag uses. [Copying a model to another name](https://github.com/ollama/ollama/blob/8c8f8f3450d39735355fc6cd7f2e436c8aa42ab1/server/images.go#L397-L434) copies that file, so both names can point to the very same blobs.

Start with a stable, read-only snapshot of the [server’s model directory](https://github.com/ollama/ollama/blob/8c8f8f3450d39735355fc6cd7f2e436c8aa42ab1/envconfig/config.go#L111-L124). Use its `OLLAMA_MODELS` setting or, by default, `.ollama/models` under the serving account’s home. Your shell may belong to a different user.

1. List every [tag path](https://github.com/ollama/ollama/blob/8c8f8f3450d39735355fc6cd7f2e436c8aa42ab1/types/model/name.go#L287-L302) under `manifests/<host>/<namespace>/<model>/<tag>`, including other namespaces. Check against an independent record of the tags you expect in this store. Mark each one keep or remove.
2. For `config` and each entry in `layers`, record the [digest and declared size](https://github.com/ollama/ollama/blob/8c8f8f3450d39735355fc6cd7f2e436c8aa42ab1/manifest/layer.go#L11-L69). Make one row per distinct digest. Beside it, write every tag that refers to it. Match `sha256:<hex>` to [the local file](https://github.com/ollama/ollama/blob/8c8f8f3450d39735355fc6cd7f2e436c8aa42ab1/manifest/paths.go#L17-L60) at `blobs/sha256-<hex>` and check its length against the declared size.
3. Cross out any row with a keeper. Sum the file lengths once per remaining digest referenced by a removal candidate. Compare that sum with your shortfall in bytes.

**Stop at unknown** if you can’t establish completeness, a manifest won’t parse, a blob is missing, sizes disagree or the inventory changes. A [manifest scan](https://github.com/ollama/ollama/blob/8c8f8f3450d39735355fc6cd7f2e436c8aa42ab1/manifest/manifest.go#L175-L226) can’t tell you that an expected file has vanished. In the last table row, overlooking `alias` would turn a 700-byte plan into an apparent 5,117-byte win.

## What the file counts prove

The [Python fixture](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ollama-shared-layer-disk-budget-2026/measure.py) builds tiny files in temporary directories. Save it as `measure.py` and run `python3 measure.py` with a writable private `TMPDIR`. The estimator only reads the fixture. It doesn’t scan your installation, download weights, run inference or remove real models.

With separate copies for each tag, the files totaled 16,174 bytes. Storing one file per digest took 7,640 bytes. For each removal plan the script built a fresh directory from an explicit list of surviving files, then compared its total length with the starting directory’s. [All nine complete cases](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ollama-shared-layer-disk-budget-2026/measurement.json) matched the predictions. Both missing-file checks returned unknown. The `base` row alone illustrates why the totals exclude manifests: the tag file accounted for 557 bytes even though the blob total didn’t change.

In the pinned version, the [delete handler](https://github.com/ollama/ollama/blob/8c8f8f3450d39735355fc6cd7f2e436c8aa42ab1/server/routes.go#L1084-L1103) removes the manifest before [checking which blobs other manifests still use](https://github.com/ollama/ollama/blob/8c8f8f3450d39735355fc6cd7f2e436c8aa42ab1/manifest/manifest.go#L61-L110). The table models the final set of names, not a live deletion test. Don’t unlink blobs by hand or count unrelated files from [separate cleanup work](https://github.com/ollama/ollama/blob/8c8f8f3450d39735355fc6cd7f2e436c8aa42ab1/server/images.go#L467-L502).

Logical file lengths aren’t free filesystem blocks. Snapshots or open files can keep space occupied. Check available space on the volume that holds the models before starting the next pull, and allow room for temporary files.

If you are freeing space to try a different checkpoint, use the [Qwen3 lineup guide to choose a replacement variant](/posts/qwen-3-full-lineup-guide-2026/). Then budget the replacement separately: extra space required for a pull is not the same calculation as exclusive payload from the tags you might remove.
