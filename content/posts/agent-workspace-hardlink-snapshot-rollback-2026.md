---
title: "Your Snapshot Shared Every Inode: Why a Hardlinked Workspace Rollback Restores the Damage"
date: 2026-12-20T12:28:00+00:00
description: "A ten-arm fixture on ext4: with a snapshot made by a hardlink copy, 120 of 120 files shared one inode with the original, so an in-place truncate write changed the snapshot too and a tree-swap rollback restored 0 of 120 files, while temp-file-plus-rename, GNU sed -i and tar extraction broke the link and restored all 120. In the mixed arm, 60 of 120 came back."
draft: false
tags:
  - hardlink snapshot
  - cp -al
  - rsync link-dest
  - agent workspace rollback
  - inode aliasing
  - snapshot verification
schema: schema-agent-workspace-hardlink-snapshot-rollback-2026
cover:
  image: /images/agent-workspace-hardlink-snapshot-rollback-2026-presentation.png
  alt: "Chart titled 'Rollback restored, of 120 files': ten horizontal bars, one per arm. The truncate-in-place, append, seek-and-write, shutil.copyfile and rsync --link-dest arms are solid red at 0/120 restored. The temp-file-plus-os.replace, GNU sed -i and tar -xpf arms are solid teal at 120/120. The mixed arm is half teal, half amber at 60/120. The cp -a control is solid teal at 120/120. A footnote gives du of 3,977,216 B for linked pairs against 7,909,376 B for independent copies."
  caption: "Files returned to their baseline bytes after a tree-swap rollback, per arm, on the 120-file fixture measured 2026-12-20. Derived from research/evidence/agent-workspace-hardlink-snapshot-rollback-2026/summary.json."
  relative: false
  hidden: false
images:
  - /images/agent-workspace-hardlink-snapshot-rollback-2026-presentation.png
lastmod: 2026-12-20T12:28:00+00:00
---

An agent deletes `src/` in a refactor it was not asked to do, and rewrites eleven files before the harness notices the diff is enormous. The harness does what it was built to do: it rolls the workspace back to the snapshot taken before the run. The directory listing looks right. File count right. Timestamps right. But the eleven files still contain the destructive edit, and two of them are `src/index.ts` and `src/schema.py`, so the next run starts from a tree that is neither the original nor the agent's work — it is a blend of both, with no marker saying which file came from where.

The snapshot contained the damage because the snapshot was never a copy. `cp -al` produced a second *name* for the same *inode*, so when the agent truncated the file in place, it truncated the bytes that both names pointed at. Swapping the trees back swapped two names for two sets of bytes that were already identical.

This article reports a ten-arm matrix on one ext4 host that separates the write paths that destroy a hardlinked snapshot from the ones that quietly save it, and ends with the four checks a harness can run after every rollback to tell "restored" from "restored-looking".

## One inode, two names

`cp` with `-l` (`--link`) does not copy file data: "make hard links instead of copies of non-directories" ([GNU coreutils manual, cp invocation](https://www.gnu.org/software/coreutils/manual/html_node/cp-invocation.html)). A hard link is a directory entry pointing at an existing inode. `st_nlink` counts how many such entries exist. Nothing about the file's bytes changes when a second name appears, and nothing about the name changes when the bytes do.

That is the whole mechanism, and it is also why the technique is popular: a 3.9 MB workspace gets a second tree at no measurable disk cost, because the bytes are not duplicated. The same property means the snapshot cannot protect anything that writes through the shared inode.

`rsync --link-dest` builds the identical structure by a different route — "hardlink to files in DIR when unchanged" ([rsync manual](https://download.samba.org/pub/rsync/rsync.1)) — so a rollback scheme is not safe because it avoids `cp -al`. The rsync manual states the consequence in its own words: "If rsync updates a file that has extra hard-link connections to files outside the transfer, that linkage will be broken." It then warns that `--inplace` exists to avoid that breakage — and that using it means "no unintended changes happen due to lingering hard links", which is the same hazard from the other side.

This is not the scratch-directory collision problem, where two runs land on the same path and `mkdtemp` fixes it (that case is covered in [two runs on one scratch path](https://baeseokjae.github.io/posts/agent-scratch-dir-collision-2026/)). Here there is no collision at all: every path is distinct, permissions are correct, and both names work perfectly. They just point at one object.

## The fixture and the matrix

One directory, 120 text files of 32,768 bytes in four subdirectories, 3,932,160 bytes apparent per tree. Each file starts with a literal header `STATE=baseline FILE=NNN` followed by deterministic filler derived from a hash, so any byte-level change is detectable per file and `sed -i 's/baseline/corrupt/'` has a token to replace. The fixture is rebuilt from scratch for every arm, so no arm inherits inodes from the previous one.

Per arm: build the tree, snapshot it, record inode and `st_nlink` per file, apply exactly one write path to the live tree only, re-hash both trees, then roll back the way a harness does — `rename workspace dirty`, `rename snapshot workspace` — and re-hash again.

Measured on 2026-12-20 between 12:15:16Z and 12:15:20Z: ext4 on `/dev/sda1`, kernel 7.0.0-1020-oracle (aarch64), cp (GNU coreutils) 9.4, rsync 3.2.8 protocol 31, sed (GNU sed) 4.9, tar (GNU tar) 1.35, CPython 3.12.3, bash 5.2.21. No reflink, no overlayfs, no NFS involved. Every row below is one fresh 120-file fixture and one snapshot.

| Arm (the only variable) | Snapshot | Snapshot files changed by the edit | `st_nlink` after | Rollback restored | Still aliased with discarded tree | `du` of parent, both trees | `df` freed on deleting one tree |
|---|---|---|---|---|---|---|---|
| truncate in place (`open(path, "w")`) | `cp -al` | 120 / 120 | 2 (120 files) | 0 / 120 | 120 | 3,977,216 B | 20,480 B |
| append (`open(path, "a")`) | `cp -al` | 120 / 120 | 2 (120 files) | 0 / 120 | 120 | 4,468,736 B | 20,480 B |
| seek + write (`open(path, "r+")`) | `cp -al` | 120 / 120 | 2 (120 files) | 0 / 120 | 120 | 3,977,216 B | 20,480 B |
| `shutil.copyfile` (Python 3.12.3) | `cp -al` | 120 / 120 | 2 (120 files) | 0 / 120 | 120 | 3,977,216 B | 20,480 B |
| `rsync --link-dest`, then truncate | `rsync -a --link-dest` | 120 / 120 | 2 (120 files) | 0 / 120 | 120 | 3,977,216 B | 20,480 B |
| temp file + `os.replace` | `cp -al` | 0 / 120 | 1 (120 files) | 120 / 120 | 0 | 7,909,376 B | 380,928 B |
| GNU `sed -i` | `cp -al` | 0 / 120 | 1 (120 files) | 120 / 120 | 0 | 7,909,376 B | 3,952,640 B |
| `tar -xpf` over the existing tree | `cp -al` | 0 / 120 | 1 (120 files) | 120 / 120 | 0 | 15,867,904 B | 3,952,640 B |
| mixed: 60 in place, 60 via rename | `cp -al` | 60 / 120 | 2 (60), 1 (60) | 60 / 120 | 60 | 5,943,296 B | 1,986,560 B |
| control: `cp -a` full copy, truncate | `cp -a` | 0 / 120 | 1 (120 files) | 120 / 120 | 0 | 7,909,376 B | 3,952,640 B |

The accounting columns are one measurement point, not a per-row choice: every `du` and `df` figure in the table was recorded after the edit and after the tree-swap rollback, while both the restored tree and the discarded one were still on disk, and before the discarded tree was deleted. `du` is one invocation over the parent directory holding both trees; GNU `du` counts a multiply-linked file once per invocation, so the hardlinked rows report roughly one tree (3,977,216 B, including directory blocks) and the independent-copy rows report two (7,909,376 B). That is the documented behaviour: "if two or more hard links point to the same file, only one of the hard links is counted" and the argument order decides which ([GNU coreutils manual, du invocation](https://www.gnu.org/software/coreutils/manual/html_node/du-invocation.html)). The freed-bytes column is `df` availability, and it is the weakest number in the table: across the three samples taken inside a single arm the same metric moved by up to 11,911,168 B (the `tar -xpf` arm), and the largest per-arm total change was 8,757,248 B. Every value in that column is smaller than that spread, so read it as corroboration of the `du` accounting rather than as a measurement in its own right; the 380,928 B in the `os.replace` row in particular is not separable from the noise, and should be read as "not measurable here" rather than as a real number. The 20,480 B rows are also a floor of measurement precision — one directory block — but they agree with `du`: after the swap, one tree is all that exists.

## Why the split exists: replacing bytes versus replacing the name

Five of the ten arms destroyed the snapshot's contents outright and four preserved them; the tenth, the mixed arm, did both to half the files. The split does not follow the tool — it follows whether the write path keeps the inode it opened. The five are exactly the arms that write through the shared inode: the four `cp -al` in-place arms, plus `rsync --link-dest` followed by the same truncate, which is why swapping the snapshot command does not fix anything. The four are the arms that replace the name instead (temp file plus `os.replace`, GNU `sed -i`, `tar -xpf`) or never share an inode at all (the `cp -a` control).

`open(path, "w")` truncates the existing inode to length zero and writes into it. So does `"a"`, which seeks to the end and extends. So does `"r+"`. So does `shutil.copyfile`, which opens the destination in `wb` mode and streams into it. In all four cases the snapshot's second name now exposes the new bytes, `st_nlink` stays at 2, and the "backup" advances in lockstep with the damage. The append arm shows the same thing with growth instead of truncation: each file grew from 32,768 to 32,787 B, so one tree's apparent size went from 3,932,160 to 3,934,440 B — a 19-byte append per file, 2,280 B per tree — and both trees grew together, because there was only ever one set of bytes. The rollback then restored the longer file to both names.

The surviving paths do something structurally different: they never write through the shared inode at all.

- `os.replace` renames a fully written temporary file over the target, so the target name moves to a different inode. `st_nlink` on the old inode drops to 1 (it is now named only by the snapshot) and the rollback finds the original bytes untouched. CPython's own wording is narrower than the folklore: "Rename the file or directory src to dst. … If dst exists and is a file, it will be replaced silently if the user has permission." ([os.replace](https://docs.python.org/3/library/os.html)).
- GNU `sed -i`, in the manual's own words, does its edit "by creating a temporary file and sending output to this file rather than to the standard output", then renames it over the original name when the input ends ([GNU sed manual](https://www.gnu.org/software/sed/manual/sed.html)). Measured here: 120 of 120 links broken even though the substitution changed content in all 120 files. A `sed -i` that matches nothing still breaks the link, which is why an "I only rewrote one file" story and a 120-file relink are not contradictory.
- `tar -xpf` of a payload archive over the existing tree removed each file name and created a fresh one on GNU tar 1.35 — 120 links broken, snapshot intact. This is the least portable row in the table: GNU tar's own manual documents an `--overwrite` option for the opposite behaviour, writing "into the file system without regard to the files already on the system" ([GNU tar manual, overwriting old files](https://www.gnu.org/software/tar/manual/html_node/Overwrite-Old-Files.html)), so a different tar build or flag can land on either side of this line. Treat the tar row as version-specific and check your own build.
- The `cp -a` control shows the write path was never the problem: the identical truncation that destroyed five snapshots did nothing to an independent copy, and the rollback restored all 120 files.

The practical consequence is that a harness cannot audit its snapshot policy by reading the tools the agent uses. The same agent, in one run, writes three files with an editor that renames and one file with a library that truncates. The first three are recoverable and the fourth is gone, and nothing in the rollback reports the difference.

## The mixed tree is the dangerous case

Real runs do not pick one arm. The ninth fixture wrote files with even indices in place (`open(path, "w")`) and files with odd indices via temp-plus-rename, which is what a repository looks like when an agent edits some files with a patch tool and rewrites others with a script.

Result: `st_nlink` was 2 for 60 files and 1 for 60. The snapshot held new bytes for 60 files and original bytes for 60. The tree-swap rollback restored 60 of 120 files and returned 60 with the agent's edits intact, and those 60 still shared an inode with the discarded tree — the signature that they were never restored, only renamed.

That is the worst possible output, because it defeats the operator's inspection routine. A rollback that restored nothing is obvious the moment you open a file. A rollback that restored 60 of 120 files looks like a restored tree: the directory exists, the file count matches, `git status` shows the edits you expected to be gone as gone — for the files that did get restored. The 60 damaged files sit inside a tree that has already been accepted as clean, and the next run commits from it.

## The disk that agrees with you

The accounting fails in the same direction as the rollback, which is why the mistake survives review. `du` on each tree, run separately, reports 3,952,640 B twice — 7,905,280 B of "storage". One `du` over the parent reports 3,977,216 B, because a single invocation counts each inode once. Monitoring that sums per-directory metrics from separate invocations will bill you for two trees and store one. Deleting either tree frees one directory block (20,480 B measured here) and nothing else, because every file still has a name in the other tree.

So the operator's evidence — that every snapshot costs almost nothing — is exactly consistent with the failing configuration, and no number of those snapshots is a second copy of anything. Cost models for snapshotting agent sandboxes usually discuss this as a density and billing question, [paying for divergence rather than the whole VM](https://baeseokjae.github.io/posts/snapshots-and-copy-on-write-the-economics-of-agent-sandboxes/); that framing is about how much a snapshot costs, not about whether the bytes it names can still change after the snapshot is taken. This article is the second question.

## The repair

The rule that follows is short: a snapshot must never share an inode with the tree it protects. Anything else is a bookmark, not a backup.

Three ways to get there, in the order most teams should consider them:

1. Snapshot with a copy that does not link. `cp -a` and `rsync -a --copy-dest` are the plain versions; they cost the full tree in bytes and give you a snapshot whose contents cannot move under you. On the fixture that is 3,952,640 B of bytes actually written instead of a second name for the same bytes.
2. If the filesystem supports reflinks (btrfs, XFS with `reflink=1`, and ZFS or APFS in their own forms), copy-on-write gives you both properties: instant, cheap, and private per file. ext4 without reflink does not, and a scheme that depends on reflink silently degrades to a full copy or to a link on hosts that lack it. Verify with `cp --reflink=always`, which fails loudly instead of falling back.
3. If you keep hardlink snapshots for cost reasons, you must prevent the second name from being written through — which means controlling every writer, including the ones inside SDKs you did not write. That is the option that produced the table above.

Whichever you choose, keep the snapshot somewhere the agent cannot reach. A snapshot on the same writable path is a rollback mechanism only for accidents that do not touch the path.

## Four checks after every rollback

The rollback is the operation nobody validates, because it runs when things are already bad. The function below runs four checks after the swap, and they do not all catch the same failure. The file count catches a tree that lost files, and the canary hash catches a rollback that restored nothing at all: with a hardlinked snapshot and an in-place truncate, the canary is the damaged bytes and its digest differs from the baseline. Neither of those catches a mixed one: a half-restored tree keeps its file count, and a canary that happens to be one of the files written through a replaced name still matches the baseline, so both checks report no problems while the rest of the tree holds the agent's edits. The two checks that fire on the mixed case are the shared-inode test and the `st_nlink` test.

```python
import hashlib, os, pathlib

def state(root):
    out = {}
    for p in sorted(pathlib.Path(root).rglob("*")):
        if p.is_file():
            st = p.stat()
            out[str(p.relative_to(root))] = (st.st_ino, st.st_nlink,
                                             hashlib.sha256(p.read_bytes()).hexdigest())
    return out

def verify_rollback(work, dirty, baseline, canary):
    now, dirty_now = state(work), state(dirty)
    problems = []
    if len(now) != len(baseline):
        problems.append(f"file count {len(now)} != baseline {len(baseline)}")
    if now.get(canary, ("", 0, ""))[2] != baseline[canary][2]:
        problems.append(f"canary {canary} does not match baseline bytes")
    shared = [k for k in now if k in dirty_now and now[k][0] == dirty_now[k][0]]
    if shared:
        problems.append(f"{len(shared)} restored files share an inode with the discarded tree")
    stale = [k for k, v in now.items() if v[1] != 1]
    if stale:
        problems.append(f"{len(stale)} files still have st_nlink != 1")
    return problems
```

The first two checks are the obvious ones — count and a canary hash taken before the run — and they are also the weakest: they catch a rollback that restored nothing, and they pass a tree that restored half of it. The third is the one that distinguishes "restored" from "shared and then edited": after a real rollback, the restored tree and the discarded tree must not contain the same inode. The fourth is a direct read of the aliasing condition, and it fires even in the mixed arm where 60 files look fine.

Run the function above against three shapes on this host and it separates them cleanly. On a four-file fixture with a link snapshot and an in-place truncate it returned three problems, and the harness printed exactly those three lines: the canary `f000.txt` did not match baseline bytes, four restored files shared an inode with the discarded tree, and four files still had `st_nlink` of 2. With a link snapshot and temp-plus-rename it returned nothing; with a full copy and an in-place truncate it returned nothing. Note what it did not report: a count of four damaged files. The function only compares bytes for the one canary you name, so the per-file byte comparison that counted four damaged files comes from the surrounding harness in `alias-check.py`, not from the four checks above. That is the behaviour you want from a post-condition: silent when the rollback held, loud on the exact file set that did not.

If your harness cannot tolerate the cost of hashing the whole tree, keep the count check and the canary hash and add one more: hash the tree once at snapshot time, store the digest in the run record, and re-hash after rollback. That is the same assertion with a cheaper failure mode, and it still catches the mixed case, because a mixed tree's digest does not match.

## What this does not cover

One host, one filesystem (ext4 on `/dev/sda1`), 120 files of one size, no concurrent writer during the rollback, and only two snapshot tools (`cp -al` and `rsync --link-dest`) plus `cp -a` as the control. The write arms are library calls — open modes, `shutil.copyfile`, `os.replace`, `sed -i`, `tar -xpf` — not the source of any named editor or agent SDK, so this article tells you which pattern a tool uses only where the pattern itself was measured. `git restore` and `git checkout` were not measured and nothing here should be read as a claim about them. Reflink, overlayfs, NFS and APFS are outside the matrix, and the tar row is version-specific.

The measurement was performed locally on the author's host with the versions named above; the run records are not published as a downloadable set, and the table plus the check above are what you are meant to reproduce against your own snapshot scheme. Results on another filesystem, file size profile or tar build will differ in the details and not in the mechanism.

Three neighbours are worth reading next. If your recovery strategy is replaying steps from a log rather than restoring bytes, the failure mode is different but the question is the same one — [what actually survived the crash](https://baeseokjae.github.io/posts/agent-crash-restart-step-replay-2026/). And if the reason you have a snapshot at all is a writer that filled the disk, note that [the write path that survives this aliasing](https://baeseokjae.github.io/posts/agent-memory-disk-full-partial-write-2026/) is `os.replace` on `ENOSPC` — the same replace that broke the link and saved the snapshot here. The descriptor-domain version of "two names, one object" is [a log rotated out from under a live writer](https://baeseokjae.github.io/posts/agent-log-rotation-open-fd-2026/): there the inode survives and the path moves, here the inode is what gets written through. Both are cases where the name you check and the bytes that change are two different things.
