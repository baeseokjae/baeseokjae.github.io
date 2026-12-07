---
title: "Agent Memory After a Disk-Full Write: What Survives and What Vanishes"
date: 2026-12-07T09:05:00+00:00
tags:
  - agent memory disk full
  - partial write agent memory
  - enospc agent memory store
  - jsonl append atomicity
  - atomic file replace fsync
  - json snapshot corruption
  - agent memory persistence failure
  - efbig rlimit fsize
  - silent data loss loader
  - agent memory store durability
description: "A write refused mid-payload leaves three different files: a JSONL store with a valid prefix, a truncated snapshot that loads as empty, or an intact original. Measured on a local fixture, with the writer and loader that make the failure visible."
draft: false
cover:
  image: "/images/agent-memory-disk-full-partial-write-2026.png"
  alt: "Bar chart of surviving facts out of 40 after a write refused at 33 percent of the payload: append-only JSONL keeps 26, an in-place JSON snapshot keeps 0, and temp file plus fsync plus os.replace keeps all 20 existing facts."
  relative: false
schema: "schema-agent-memory-disk-full-partial-write-2026"
---

Most agent memory that lives in a file is one of two shapes. Either a JSONL ledger, where each new fact is appended as a line and flushed, or a single JSON snapshot, where the whole store is re-serialised and written back over itself every turn. Both work perfectly until the volume stops accepting bytes: a small VPS fills its disk, a container hits its quota, a log partition runs out of inodes.

At that point the interesting question is not "did the write fail". It is "what is in the file now, and will the next start notice". The answer differs by shape, and only one of the three outcomes below is a failure anyone sees.

## What the operating system actually promises

`write(2)` does not promise to write everything it was given. The Linux manual page states that a successful call may transfer fewer bytes than requested, and names disk exhaustion as one reason: "because there was insufficient space on the disk device to write all of the requested bytes" ([man7.org write(2)](https://man7.org/linux/man-pages/man2/write.2.html)). The error for a genuinely full device is explicit — "ENOSPC: The device containing the file referred to by fd has no room for the data" — but the partial transfer is the part that matters most in practice, because the leading bytes are already on disk when the call fails.

Buffered Python I/O makes this less visible, not more. The bytes you handed to `f.write()` sit in a Python buffer; the error surfaces at `flush()`, `close()`, or an implicit flush when the buffer fills. That is one reason a partial store can appear with no exception at the call site: the data never reached the kernel until something later flushed it.

`fsync(2)` can also fail on its own. Its manual page lists "ENOSPC: Disk space was exhausted while synchronizing" and EIO for a write-back error, and since Linux 4.13 write-back errors are reported to all file descriptors that might have written the data ([man7.org fsync(2)](https://man7.org/linux/man-pages/man2/fsync.2.html)). So a write that returned success, followed by an fsync that fails, is a store in an unknown state — and code that ignores the fsync return value never learns about it.

The one operation that is atomic is the rename. "If newpath already exists, it will be atomically replaced, so that there is no point at which another process attempting to access newpath will find it missing" ([man7.org rename(2)](https://man7.org/linux/man-pages/man2/rename.2.html)). Python's `os.replace` documents the same guarantee — "the renaming will be an atomic operation (this is a POSIX requirement)" — and notes that it fails across filesystems ([Python os documentation](https://docs.python.org/3/library/os.html)). Atomicity of the name swap is not durability of the contents; it only means a reader sees the old file or the new one, never half of each.

![What survives a failed write at a 33% byte budget: append-only JSONL keeps 26 of 40 facts, an in-place snapshot keeps none, and temp file plus fsync plus os.replace keeps all 20 existing facts.](/images/agent-memory-disk-full-partial-write-2026.png)

## The fixture behind the numbers below

The grid reported here is a local fixture: three store shapes, a 20-fact baseline store, a write turn that has to persist 20 more facts, and a byte budget that stops the write partway. Every cell in the grid used one injector: an in-process writer that accepts the payload prefix up to the budget and then raises `OSError(ENOSPC)` (errno 28). The second injector — a forked child with `RLIMIT_FSIZE` set, so `write(2)` itself fails with EFBIG (errno 27) — was used only for four one-shot pre-checks, run once each: an in-place snapshot rewrite at a 400-byte cap, a temp-file replace at 400 bytes, and a fresh JSONL store at 200 and 600 bytes. The limit caps a file at a maximum size; "attempts to extend a file beyond this limit result in delivery of a SIGXFSZ signal… the relevant system call (e.g., write(2), truncate(2)) fails with the error EFBIG" ([man7.org setrlimit(2)](https://man7.org/linux/man-pages/man2/setrlimit.2.html)).

Every cell ran five times for each of five budgets (0, 33, 50, 90 and 100 percent of the payload), and every trial inside a cell produced identical results, so the counts below are exact rather than ranges. All 80 failing grid trials raised errno 28; errno 27 appears only in the four pre-check configurations above. The host was Linux 6.17 on aarch64, ext4 on the root device, Python 3.12.3, scratch directory only. The whole grid takes about a fifth of a second; nothing here is a benchmark of a real agent, a real disk, or a real quota.

## What each shape leaves behind

| Store shape | After a write refused at 33% | Strict load | Load wrapped in try/except | Facts present (of 40) |
|---|---|---|---|---|
| Append-only JSONL | 2,305 bytes; last line cut mid-object | raises `JSONDecodeError` | loads, no error flag | 26 (all 20 old, 6 new) |
| JSON snapshot, rewritten in place | 1,149 bytes, truncated | raises `JSONDecodeError` | loads and returns nothing | 0 |
| Temp file + fsync + `os.replace` | original store unchanged at 1,742 bytes | loads | loads | 20 (old only) |
| Temp file + fsync + `os.replace`, temp deleted on failure | original store unchanged | loads | loads | 20 (old only), no leftover file |

The append-only row is the one that costs the most in production, because it is the row nobody gets an alert for. At 50 and 90 percent of the payload the byte budget happened to land exactly on a line boundary, so the store after the failure was valid JSONL and every loader read it without complaint: 30 of 40 facts at 50 percent, 38 of 40 at 90 percent. The 10 or 2 missing facts left no gap marker, no error entry and no invalid line — the ledger is simply shorter than it should be. At 33 percent the cut landed inside a line, which splits the outcome in two: a strict loader raises on the torn line, while a common tolerant loader (`for line in file: try: json.loads(line) except: continue`) skips it and returns 26 facts with no indication that anything was dropped.

The snapshot row loses everything, including facts that were already on disk. Opening the store for writing truncates it before a single byte of the new payload lands; when the budget runs out mid-object, the file on disk is a fragment. `json.load` raises `JSONDecodeError` — "when the data being deserialized is not a valid JSON document" ([Python json documentation](https://docs.python.org/3/library/json.html)) — so a strict loader turns this into a visible crash, which is the good case. The common wrapper, `except json.JSONDecodeError: return []`, turns it into the bad case: the store loads empty, the agent starts the session convinced it has never met the user, and no exception reaches the supervisor. All 40 facts are gone in that cell, not 20.

The atomic row is the only one where the pre-existing state survives. The payload goes to `store.json.tmp` in the same directory, so a failed write leaves the live file at its previous content; the rename never happens; the loader reads 20 facts and a valid store. Without explicit cleanup, the failure also leaves a `store.json.tmp` behind holding the 1,149 bytes that fitted in the budget, which is why the fourth row exists — the difference between the two atomic rows is a single `os.unlink` in the exception path, and nothing else changes.

## Why the run can still exit 0

In every failing cell above, the write call itself raised `OSError` with errno 28. The loss was not invisible at the point of failure; it was invisible at the point of recovery. Two code paths decide whether a human ever hears about it. The first is the tool wrapper that called the memory writer: `try: memory.save(facts) except OSError: log.warning(...)` returns normally, the turn completes, and the process exits 0. The second is the loader on the next start, and it is the more dangerous one, because by then the write error is long gone from the logs and the store looks healthy.

That asymmetry is what makes a truncated store a silent amnesia rather than an incident: the error is available once, at write time, and the store's own contents never carry a record that a write was cut short. If the wrapper swallows the error and the loader returns an empty list, the agent's only symptom is that it has forgotten things — which reads as a model or prompt problem, not a storage one.

## The write discipline that converts this into a visible failure

The writer below is the fourth row of the table. It writes to a temp file in the same directory (a different filesystem would make the rename fail), flushes the Python buffer before `fsync`, replaces the destination atomically, deletes the temp file when the write or the sync fails, and re-raises the original error with its errno intact.

```python
import json, os

def save_store(path, facts):
    """Durable replace: temp file in the same directory, fsync, atomic rename."""
    tmp = path + ".tmp"
    payload = json.dumps({"facts": facts}, separators=(",", ":")).encode()
    try:
        with open(tmp, "wb") as fh:
            fh.write(payload)
            fh.flush()             # push Python's buffer to the OS
            os.fsync(fh.fileno())  # push the OS's cache to the device
        os.replace(tmp, path)      # atomic name swap; the old file is never truncated
    except OSError:
        try:
            os.unlink(tmp)         # do not leave a partial temp file behind
        except OSError:
            pass
        raise                      # errno reaches the caller; nothing is swallowed
```

Two details in that function do the real work. `os.replace` is the step that makes the live store never exist in a half-written state; `raise` is the step that stops the failure from being downgraded to a log line. A version that catches the error and returns `False` is not more robust: the live store stays intact, but the failed save becomes a return value the caller can ignore — the silent-loss pattern the append-only row shows at 50 and 90 percent, not the empty store of the second row.

The loader has to match. It refuses to start on a store it cannot parse, instead of substituting an empty one:

```python
import json, sys

def load_store(path):
    """Refuse to run on an unparseable store. An empty memory is not a recovery."""
    try:
        with open(path, "rb") as fh:
            return json.load(fh)["facts"]
    except FileNotFoundError:
        return []                   # a genuinely new store is the only empty case
    except (json.JSONDecodeError, KeyError, TypeError) as exc:
        raise SystemExit("memory store %s is unreadable (%s); refusing to start"
                         % (path, exc)) from exc
```

The `FileNotFoundError` branch is deliberate: a first run has no store, and that is not an error. Every other parse failure stops the process, which is the behaviour that makes the failure visible instead of expensive. A test that fails when the store is silently empty is three lines — write a known non-empty store, truncate it to half its bytes, assert that `load_store` raises rather than returning `[]` — and it is the check that would have caught the second row of the table before it reached production.

## What this does not prove

No real ENOSPC was produced. The byte budget emulates a device that stops accepting bytes; a real full filesystem, a project quota, or a container overlay limit can surface differently, including as EIO at fsync or as a killed process. Only the host's ext4 filesystem was exercised; NFS, overlayfs, tmpfs and cloud block devices were not, and their error reporting differs — the fsync manual page says so explicitly. Nothing here supports a claim about which databases are atomic. One documented counter-example is worth knowing: SQLite's rollback journal is designed so that "transactions appear to be atomic even if the transaction is interrupted by an operating system crash or power failure" ([SQLite atomic commit](https://www.sqlite.org/atomiccommit.html)), which is the different design decision — the storage engine owns the durability question, so the application never rewrites a file it cannot verify.

The transferable result is narrower and portable: an append-only store loses the tail and keeps loading, an in-place snapshot loses everything and only fails loudly if the loader is strict, and a temp-file replace keeps the previous state. The first two are silent by construction, not by accident, and the fix for both is the same one line — refuse to load what you cannot parse.

## A short checklist for a file-backed memory store

- Replace the whole file only through a temp file in the same directory, `flush`, `fsync`, `os.replace`; delete the temp on failure.
- Let the write error propagate with its errno; a tool wrapper that returns success after a failed memory write hides the only signal you will get.
- Make the loader raise on unparseable content, and keep the single empty-store case for a missing file.
- Add a test that truncates the store and asserts the loader refuses; this is the check that distinguishes amnesia from a healthy start.
- If the store is append-only, keep a per-record integrity check (a sequence number or a checksum per line) so a valid prefix can be told apart from a complete ledger.
- If you delegate durability to a database, say so in the runbook; the failure modes above stop applying, and different ones start.

Related measurements on this site: [agent memory write-path reliability](https://baeseokjae.github.io/posts/agent-memory-write-path-reliability-2026/) for the semantic protocol that assumes writes succeed, [agent memory restore drills](https://baeseokjae.github.io/posts/agent-memory-restore-drill-2026/) for recovery from an export rather than from a truncated file, and [durable execution for AI agents](https://baeseokjae.github.io/posts/durable-execution-ai-agents-guide-2026/) for the checkpointing view above the file layer.
