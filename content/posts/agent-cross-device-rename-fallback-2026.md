---
title: "The Rename That Copied: Why Your Agent's Atomic Save Stops Being Atomic Across a Mount (2026)"
date: 2026-12-22T06:26:00+00:00
description: "A 12-cell fixture on one Linux host: staged on a second mount, os.replace, os.rename and pathlib.Path.replace all raised errno 18 and left the target's inode untouched, while shutil.move returned success by copying - rewriting the existing inode in place, so a hardlink sibling saw the new bytes and a sampler caught the target at 8,323,072 of 8,388,608 bytes mid-copy. With the destination a symlink, the rename replaced the link and the copy wrote through it."
draft: false
tags:
  - cross-device link
  - exdev errno 18
  - atomic write
  - tempfile rename
  - shutil.move
  - agent artifact save
  - st_dev mount check
  - symlink write-through
schema: schema-agent-cross-device-rename-fallback-2026
cover:
  image: /images/agent-cross-device-rename-fallback-2026-presentation.svg
  alt: "Chart titled 'The same save, three staging directories, four write APIs'. A twelve-cell grid, rows for staging in the target's own directory, in TMPDIR on the same device, and on /dev/shm on a second device; columns for os.replace, os.rename, shutil.move and Path.replace. The eight same-device cells are teal, labelled 'returned', with the target inode moving from 41801 to 44928 or 44959. On the cross-device row, os.replace, os.rename and Path.replace are red, labelled 'errno 18 EXDEV' with the inode unchanged, and shutil.move is amber, labelled 'returned, copied, inode kept'. Below, a bar filled to 99.22 percent reads '8,323,072 bytes sampled mid-copy: 99.22% of final length, already truncated, tail not yet written', with the note that the same-mount arms never left a target sized between zero and final."
  caption: "Every cell of the 12-cell matrix measured 2026-12-22 on one Linux host, CPython 3.12.13, tmpfs st_dev 32 into ext4 st_dev 2049. Derived from research/evidence/agent-cross-device-rename-fallback-2026/run36b44f4f_result.json; not a vendor result."
  relative: false
  hidden: false
images:
  - /images/agent-cross-device-rename-fallback-2026-presentation.svg
lastmod: 2026-12-22T06:44:00+00:00
---

An agent harness saves an artifact the way every tutorial says to: write the new bytes into a temporary file, then `os.replace` the temporary over the target, because a rename is atomic and any reader sees either the old file or the new one. That sentence is true, and it is missing a precondition that no tutorial prints. The atomicity of `rename(2)` belongs to one mounted filesystem. When the temporary file is created in `TMPDIR` and the target lives in the workspace, and those two paths are on different mounts, the rename cannot happen at all. `os.replace` raises `OSError` with `errno 18`, `EXDEV`, "Invalid cross-device link". The retry raises it too, because nothing the retry changes is the cause.

This article measures that boundary instead of describing it. On one Linux host I ran a 12-cell matrix over three staging locations and four Python write APIs, then escalated the file size where the copy was too fast to observe, then ran the same save against a destination path that was a symlink. The numbers below are from that run, dated, with the host and the flaws named.

This is not the hardlinked-snapshot post. In [why a hardlinked rollback restores the damage](https://baeseokjae.github.io/posts/agent-workspace-hardlink-snapshot-rollback-2026/) the hardlink is the subject and the danger; here it appears once, as an instrument, because a sibling hardlink created before the save is the cheapest way to prove whether the save replaced the directory entry or wrote into the existing inode. Nor is it the watcher-side post: there an atomic save replaces the inode and the watch goes quiet, while the case measured here is the one where the inode does **not** change, so a watcher sees a truncate-and-rewrite rather than a rename and never fires at all. And it does not re-teach temp-file-plus-rename; it measures what that recipe does when the mount precondition fails.

## The fixture, the host, and the two devices

Everything is standard library, non-root, no network, no model call. Each cell builds a fresh directory, writes 1,048,576 bytes of old content to `artifact.bin`, creates a hardlink sibling `sibling.txt` to it with `os.link`, stages the new bytes in a chosen directory, starts one sampler thread that polls the target's `st_size`, `st_ino` and SHA-256 with no sleep, calls the write API, then stops the sampler and reads the target, the sibling and the inode numbers.

The host matters more than the code. Linux 7.0.0-1020-oracle aarch64, CPython 3.12.13, glibc 2.39. Three devices were visible: `TMPDIR` and the repository tree at `st_dev` 2049 (the ext4 root filesystem), `/dev/shm` at `st_dev` 32 (tmpfs, 5.9 GB free), and `/run` at `st_dev` 29. A genuine second writable mount existed, so the cross-mount arms are real and were not faked with a same-mount substitute.

Run window 2026-12-22T06:15:01Z to 06:16:23Z, split between the main matrix and a destination-absent follow-up.

## Twelve cells, four APIs, three staging locations

The variable is where the temporary file lives. `own` means the target's own directory, so the rename never crosses anything. `tmpdir` means `TMPDIR`, which on this host is the same device as the tree despite being a different path. `second` means `/dev/shm`, a different device.

| Staging | API | Result | target `st_dev` | `st_ino` before → after | target content | hardlink sibling | largest partial state seen |
|---|---|---|---|---|---|---|---|
| own | `os.replace` | returned | 2049 | 41801 → 44928 | new | old | 0 B |
| own | `os.rename` | returned | 2049 | 41801 → 44928 | new | old | 0 B |
| own | `shutil.move` | returned | 2049 | 41801 → 44928 | new | old | 0 B |
| own | `pathlib.Path.replace` | returned | 2049 | 41801 → 44928 | new | old | 0 B |
| tmpdir | `os.replace` | returned | 2049 | 41801 → 44959 | new | old | 0 B |
| tmpdir | `os.rename` | returned | 2049 | 41801 → 44959 | new | old | 0 B |
| tmpdir | `shutil.move` | returned | 2049 | 41801 → 44959 | new | old | 0 B |
| tmpdir | `pathlib.Path.replace` | returned | 2049 | 41801 → 44959 | new | old | 0 B |
| second | `os.replace` | `OSError` errno 18 | 2049 | 41801 → 41801 | old | old | 0 B |
| second | `os.rename` | `OSError` errno 18 | 2049 | 41801 → 41801 | old | old | 0 B |
| second | `shutil.move` | returned | 2049 | 41801 → 41801 | new | new | 0 B |
| second | `pathlib.Path.replace` | `OSError` errno 18 | 2049 | 41801 → 41801 | old | old | 0 B |

Three things in that table are worth more than the rest. The three rename APIs did not degrade; they failed outright, and the target kept both its inode and its old bytes, so the caller's file was never touched. `shutil.move` did not fail at all on the same pair. And the inode column separates success from failure more reliably than the return value does: every successful rename moved the target name to a new inode, and the one successful cross-mount call did not.

## The loud arm: errno 18, three times, with nothing to change

The error is legible, which is why this half of the problem gets fixed. `rename(2)` documents the condition directly: "EXDEV oldpath and newpath are not on the same mounted filesystem. (Linux permits a filesystem to be mounted at multiple points, but rename() does not work across different mount points, even if the same filesystem is mounted on both.)" ([rename(2) manual](https://man7.org/linux/man-pages/man2/rename.2.html)). POSIX says the same in its own words: the links "are on different file systems and the implementation does not support links between file systems" ([POSIX rename](https://pubs.opengroup.org/onlinepubs/9699919799/functions/rename.html)).

Three consecutive cross-mount `os.replace` attempts, each with a freshly written temporary file named `new-0.tmp`, `new-1.tmp`, `new-2.tmp`, produced `errno 18` with the identical message all three times. A retry loop that rebuilds the temp file, re-flushes, or waits cannot clear this, because the only thing that would clear it is moving one of the two paths to the other device.

| Attempt | Result | `errno` |
|---|---|---|
| 1 | `OSError`, temp file `new-0.tmp` | 18 `EXDEV` |
| 2 | `OSError`, temp file `new-1.tmp` | 18 `EXDEV` |
| 3 | `OSError`, temp file `new-2.tmp` | 18 `EXDEV` |

The target was not touched by any attempt: a failed rename leaves both names in place, which the matrix cell on the same staging pair recorded directly — the target still held inode 41801 and its old bytes, and the source temporary file still existed. What the three attempts add is that the failure is not a transient one.

What a harness would have to read to tell "this mount cannot rename" from "this disk is broken": `errno == 18`, plus the `st_dev` of the two directories. Not the message string, which is locale- and platform-dependent, and not the exception class, which is `OSError` for a full disk too. With those two facts the harness can write a truthful tool result: the save did not happen, the target is unchanged, and the reason is the layout, not the artifact.

The Python documentation states both halves of this and never joins them. `os.rename` promises that "if successful, the renaming will be an atomic operation (this is a POSIX requirement)" and, in the same entry, concedes that the operation "may fail if src and dst are on different filesystems", adding "Use shutil.move() to support moves to a different filesystem" ([os — Miscellaneous operating system interfaces](https://docs.python.org/3/library/os.html)). `os.replace`, the call most harnesses actually use, carries the same two sentences: the identical atomicity promise and the same may-fail clause. What it does not carry is the `shutil.move` recommendation, and neither entry says the two sentences bear on each other — the promise is conditional on the rename succeeding, and the failure clause names the condition under which it will not. A reader who skims for the guarantee finds an unconditional one, and the remedy the documentation does name for the cross-filesystem case is the call that copies.

## The silent arm: the fallback rewrote the file it was supposed to replace

`shutil.move` is what people write after the first error, on the theory that a move across filesystems is still a move. The documentation says otherwise in a subordinate clause: "If `dst` already exists but is not a directory, it may be overwritten depending on `os.rename()` semantics. … In case `os.rename()` fails due to `OSError` …, this method falls back to using `copy_function`, in which case `src` is copied to the destination using `copy_function` and then removed" ([shutil — High-level file operations](https://docs.python.org/3/library/shutil.html)). The example reason given for the fallback is a permissions problem — a writable destination file inside an unwritable parent directory — not a mount boundary, which is exactly the case where the fallback is guaranteed to run.

On the cross-mount pair `shutil.move` returned the destination path and raised nothing. The target held the new bytes and the source temp file was gone. The measured surprise is in the inode column: `st_ino` was 41801 before the call and 41801 after it. The fallback did not replace the target with the temporary file. It opened the existing target for writing and truncated it, because `shutil.copyfile` documents that "if `dst` already exists, it will be replaced" ([shutil](https://docs.python.org/3/library/shutil.html)) — replaced in content, not by a rename.

That flips the usual warning. The story most people tell is that a copy creates a new inode, so an open file descriptor or an old hardlink keeps the previous content while the path shows the new file, and you get a split brain. Measured here, the sibling hardlink created before the save held the **new** bytes after the save, because there was only ever one inode. The dangerous property is not divergence between two names. It is that the old bytes are destroyed in place while the path keeps pointing at the same object, so nothing — not a descriptor, not a link, not a snapshot taken by inode — can still reach the previous version.

At 1 MiB the copy finished between samples: 87 distinct sizes is what an 8 MiB copy produced, and at 1 MiB the largest intermediate size recorded was 0 bytes in every cell, including the copy cells. Escalating to 8,388,608 bytes made the window observable on the same pair.

| Arm at 8,388,608 B | Staging device | `st_ino` | Hardlink sibling | Sampler samples | Largest intermediate size |
|---|---|---|---|---|---|
| `shutil.move`, same mount | 2049 | 41801 → 44959 | old | 1 | 0 B |
| `shutil.move`, cross mount | 32 → 2049 | 41801 → 41801 | new | 2341 | 8,323,072 B (99.22% of final) |

So a concurrent reader polling the path during a cross-mount fallback can observe a target that exists at 99.22% of its final length, is short by exactly 65,536 bytes, and has already lost its previous contents. That is not a file that is partly old and partly new; truncation happens first, so the old version is gone before the first new byte lands. The reader gets a plausible-looking, nearly complete file that is missing its tail. At 64 KiB with the destination absent, the same fallback created the file with `st_nlink` 1 and correct bytes, and no partial state was sampled — the hazard needs an existing target, which is the ordinary artifact-save case.

## The symlink arm: a rename replaces the link, a copy follows it

Give the save a destination path that is a symlink to a file in a sibling directory, and the two successes stop agreeing about what "the target" means.

Same-mount `os.replace` left the destination path as a regular file, not a symlink, with the new bytes; the outside file still held the old bytes. Cross-mount `shutil.move` left the destination path still a symlink, and the outside file received the new bytes. `lstat` on the destination tells the two apart after the fact, and nothing in the return value does.

The rename therefore treated the link as the thing being replaced, which is what a caller who names a path usually means. The copy treated the link as a directory entry to be followed and wrote into a file the caller never named. In this fixture the "outside" directory was a sibling inside the same scratch tree, not a path outside the workspace in the mount sense, so the correct general statement is narrower than the folklore: a cross-mount fallback writes through a destination symlink into wherever it points, which may be outside the directory the harness configured, and the harness has no way to tell from the API result.

## The startup check is one comparison

Every outcome in the 12-cell table is predicted by one fact available before any file is written: whether the two directories are on the same device.

```python
import os

def rename_is_possible(target_dir, temp_dir):
    """True only if a rename between these directories can succeed."""
    return os.stat(target_dir).st_dev == os.stat(temp_dir).st_dev
```

On this host the check returned `True` for the target directory against `TMPDIR` (2049 against 2049) and for the tree against `TMPDIR`, and `False` for the target directory against `/dev/shm` (2049 against 32) and against `/run` (2049 against 29). It matched all 12 cells and all eight follow-up cells.

It is necessary but not sufficient. Equal `st_dev` does not rule out a read-only mount, an immutable directory, a full filesystem, or an inode-exhausted one. It answers exactly one question — can this rename cross this boundary — and that is the question the recipe silently assumes.

## The contract

Four rules, each tied to a measurement above rather than to taste.

1. **Stage into the target's own directory.** Not `TMPDIR`, not a tmpfs scratch dir, not `/dev/shm`. The temporary file next to the target makes the rename same-device by construction and removes the fallback from the code path entirely. This is the only change that makes the "atomic save" sentence true without a caveat.
2. **If you must move across a mount, call it a copy.** `shutil.move` returned success while doing something materially weaker than a rename. A tool result that says "moved atomically" is false there, and a harness that reports it has told the operator something the filesystem did not do.
3. **Verify after the save, not from the return.** Compare `st_dev` and `st_ino` of the target before and after, and hash the bytes. A rename changes the inode; the fallback copy did not. One stat pair separates them, and the same rule is why [a tool's success message is not evidence the work happened](https://baeseokjae.github.io/posts/agent-tool-exit-status-false-success-2026/).
4. **Do not write through a destination symlink unless the caller asked.** `os.lstat` the destination before saving, and refuse, or unlink the link and create the file, if the caller named a path and what is there is an indirection.

Where the scratch file is allowed to live is a related but separate question, covered next to [per-attempt directory uniqueness and 0700 permissions](https://baeseokjae.github.io/posts/agent-scratch-dir-collision-2026/): that post is about two attempts landing on one path, this one is about one attempt landing on two devices. The difference between writing into an inode and replacing it is also the subject of [what a log rotation does to a live writer](https://baeseokjae.github.io/posts/agent-log-rotation-open-fd-2026/), where the name moves and the descriptor stays; here the name stays and the bytes are rewritten underneath it. And if you want the version of the partial-write problem that does raise an error, [a write that hits ENOSPC](https://baeseokjae.github.io/posts/agent-memory-disk-full-partial-write-2026/) is the loud one — the write fails, the caller finds out, and the recovery code runs. The failure measured in this article returns success.

One more neighbour is worth naming because it is the same save seen from the other side: [the bytes being rewritten on save](https://baeseokjae.github.io/posts/agent-write-newline-normalization-2026/) decides what the diff looks like, while the mount decides whether the save is a rename at all. Neither question can be answered by reading the other post.

## What this host cannot tell you

One host, one kernel, one cross-mount pair: tmpfs at `st_dev` 32 into ext4 at `st_dev` 2049. NFS, overlayfs, FUSE, and a bind-mounted workspace volume were not measured, and the container shape that motivates the post is the one I could not run here; the mechanism is the POSIX call, and the numbers are this pair's. Three file sizes were used — 1,048,576 bytes for the matrix, 8,388,608 for the escalation, 65,536 for the destination-absent follow-up — so the size at which a partial state becomes observable is a statement about one sampler on one host, not a threshold. Absence of an observed partial state at 1 MiB is not proof that the window is empty. The open-descriptor case was not measured at all; that a descriptor opened before the fallback sees the truncate-and-rewrite follows from the unchanged inode, not from an observation. No container runtime, harness, or named product's behaviour is claimed. And the run overran its own byte budget — 69,730,304 bytes written across both scripts against a 64 MiB cap, a 2,621,440-byte overrun from running the 8 MiB escalation per staging arm and then the follow-up — which I record because it is the kind of thing a method note should not quietly round away.

The fixture, its raw JSON records and the method note sit in the repository under `research/evidence/agent-cross-device-rename-fallback-2026/` as a private author record; they are not offered as a reader download, and nothing in this article depends on your having them. The two tables and the four-line check are what you reproduce against your own save path, on your own pair of devices, where the answer may differ in the details and not in the mechanism.
