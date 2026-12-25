---
title: "Edited Twice in the Same Second: When Your Agent's Second Change Never Reaches the Build (2026)"
date: 2026-12-23T00:36:00+00:00
description: "A stdlib-only probe on one Linux host with CPython 3.12.3: a second edit that kept the byte length and landed in the same second left the .pyc byte-identical and the interpreter printing the pre-edit value, 3 of 3 repeats. GNU make 4.3 rebuilt both same-second edits because it compares nanoseconds; its exposure is equal or older mtimes, where eight preserve-mode restores left the target stale and 'up to date'. git reported the same edit that the bytecode cache ignores."
draft: false
tags:
  - python bytecode cache
  - mtime
  - make
  - pyc
  - cache invalidation
  - build artifacts
schema: schema-agent-same-second-edit-stale-artifact-2026
cover:
  image: /images/agent-same-second-edit-stale-artifact-2026-presentation.png
  alt: "Two-panel diagram titled 'Edited twice in the same second'. The left panel, CPython 3.12.3 timestamp .pyc, shows a 10-byte module edited from VALUE = 1 to VALUE = 2 in the same second, a header still carrying mtime 1797985318 and size 10, an unchanged pyc sha256, and a next import that prints 1, marked 3 of 3 repeats. The right panel, GNU make 4.3, shows a green row where two edits in one second rebuilt on nanosecond mtimes 3/3, and a red row where a preserve-mode restore of an older mtime printed 'make: out.txt is up to date.' with the target holding 'one' while the source read 'zero', marked 8 of 8 restores. A footer shows git on the same edit reporting M m.py and a one-line diff."
  caption: "Cover drawn from the recorded cells in research/evidence/agent-same-second-edit-stale-artifact-2026/probe-results.json, one Linux host, CPython 3.12.3, GNU make 4.3, git 2.43.0."
  relative: false
  hidden: false
images:
  - /images/agent-same-second-edit-stale-artifact-2026-presentation.png
lastmod: 2026-12-23T01:10:00+00:00
---

An agent patches a file, re-reads its own output, decides the wording is wrong, and writes again. Both writes land inside one wall-clock second, and the second write keeps the byte length: `VALUE = 1` becomes `VALUE = 2`. Every check the agent can run agrees with the agent. The sha256 changed from `e13df8c4…` to `3da6c4b3…`, the diff shows one line, and the file reads back as edited. Then the next command imports the module and prints `1`.

That is the recorded arm, three times out of three, on CPython 3.12.3 with its default timestamp bytecode cache. The bytecode file was byte-identical before and after the second write in all three repeats — 164 bytes, sha256 `0a35e004…` in the first repeat and a different value in the other two, because each fresh compile stamped its own second — and every header kept the source mtime it had been built with (`1797985318` in the first repeat, `1797985319` in the other two) and the same source size, `10`, across an edit that had changed the bytes.

The direct answer: a build or a cache answers one of two questions about an input, and neither is "are these the bytes I compiled". CPython's timestamp `.pyc` asks whether `(mtime truncated to whole seconds, size)` still equals what it stamped. `make` asks whether the prerequisite's mtime is strictly newer than the target's. Where the key is a pair, an in-place rewrite that preserves size inside one second is invisible; where the decision is an ordering, a restore that installs older content with an older timestamp is invisible. Both failures are silent, and both leave the agent's own content check green.

## The question each consumer asks

| Consumer | What it stores | How it compares | What it misses |
|---|---|---|---|
| CPython timestamp `.pyc` (default) | source mtime as a 32-bit whole-second value, source size as 32 bits | equality | a same-second edit that keeps the size |
| CPython hash `.pyc` (PEP 552, opt-in) | 8 bytes of the source hash | equality | nothing by timestamp; needs a non-default compile mode |
| GNU make 4.3 (measured here) | nothing; it stats both files each run | strict ordering: prerequisite newer than target | an input whose mtime is equal to or older than the target |
| git index | mtime seconds, mtime nanoseconds, size, inode, then the blob hash | stat as a fast path, content hash when the stat data differs | nothing in this probe; it reported the edit |

The two bytecode rows are one file format with a flag, which is why the failure is a contract of the format rather than an accident of the filesystem. PEP 552 describes it plainly: "If the bit field is 0, the pyc is a traditional timestamp-based pyc. I.e., the third and forth words will be the timestamp and file size respectively, and invalidation will be done by comparing the metadata of the source file with that in the header" ([PEP 552](https://peps.python.org/pep-0552/)).

## Inside the pyc header

The header is 16 bytes on this interpreter. The first four are the magic number, which the probe read as `168627659`; the next four are the flags field, `0` for every timestamp pyc it built. Bytes 8 through 11 are the source mtime truncated to 32 bits and bytes 12 through 15 are the source size; in the first A1 repeat those read `1797985318` and `10`, while the other two repeats stamped `1797985319`. The hash-mode arm wrote flags `3` and put an 8-byte source hash in the same slots instead, `11c7692aebc37b82` before the edit and `aae7b6596cc4e7ce` after.

Two consequences follow from the layout, and both were measured rather than assumed. A whole-second value cannot distinguish two writes inside one second, and a 32-bit size cannot distinguish two writes of equal length — so the miss needs both conditions, and either one escaping is enough to save the build. The Python documentation also names the default: `invalidation_mode` is `CHECKED_HASH` if `SOURCE_DATE_EPOCH` is set, "otherwise the default is `PycInvalidationMode.TIMESTAMP`" ([py_compile](https://docs.python.org/3/library/py_compile.html)). A harness that never sets `SOURCE_DATE_EPOCH` gets the timestamp contract on every run.

## What closes the gap, and what only looks like it

Five arms, three repeats each, one 10-byte module. The edit is the same in the first, second and fourth arms — a new value, same length, same second — so the difference in outcome is the mechanism, not the edit.

| Arm | What changed | Child printed after the edit | `.pyc` afterwards | Repeats |
|---|---|---|---|---|
| A1 | same-second edit, size unchanged | `1` | byte-identical, same header | 3/3 |
| A2 | same edit, 1.10 s gap | `2` | rewritten | 3/3 |
| A3 | same-second edit, size 10 → 11 | `22` | rewritten | 3/3 |
| A4 | `CHECKED_HASH` pyc, built via the API | `2` | rewritten, flags `3` | 3/3 |
| A5 | `PYTHONPYCACHEPREFIX` set | `1`, `1`, `1` | relocated, same verdict | 3/3 |

A3 is the cheapest fix and it is not a fix: adding a byte makes the size field differ, so the cache invalidates by luck. A2 is the same luck on a different axis — a clock tick between the writes. A5 is worth recording because relocating the cache looks like isolating it: the prefixed `.pyc` was found under the prefix on every repeat, and the second and third imports still printed the old value, because the prefix changes where the file lives, not what it is compared against.

A4 is the only arm that closes the gap by design, and it carries a cost worth stating: it is a non-default compile mode, and it cannot be reached from the module CLI. An early attempt at `python -m py_compile --invalidation-mode checked-hash` failed with `unrecognized arguments` on this interpreter, which is consistent with the documentation listing the option on `py_compile.compile()` and `compileall` rather than on the command line. The recorded arm therefore calls `py_compile.compile(..., invalidation_mode=PycInvalidationMode.CHECKED_HASH)` from Python.

## The correction: make is not whole-second here

The planning selection expected the same-second edit to fool `make` as well. On this host it did not, and the article should say so before it says anything else about make. A two-rule Makefile (`out.txt: src.txt`, recipe `cp`) was built, then the source was edited twice inside one second. Both edits rebuilt the target, three times out of three. In all three repeats the second edit shared its second with the first edit's mtime, and in two of the three the first edit shared its second with the target's own mtime — and still rebuilt, because GNU make 4.3 compares nanosecond mtimes. `make -B` rebuilt as well, which is expected and was recorded as the one-repeat control.

So "same second" is not make's unit. Its real exposure is content-blindness plus a strict ordering: an input is rebuilt only when its timestamp is strictly later than the target's, which means any input whose mtime is equal to or older than the target is declared current no matter what it contains.

Two arms isolate that. In the first, the source was edited and then given the target's exact mtime with `touch -r` (a forced command, labelled as such in the record). `make` answered `make: 'out.txt' is up to date.` in all three repeats while the source sha256 (`27dd8ed4…`) differed from the target's (`2c8b08da…`). In the second, an older file was copied over the source with `cp -p`, carrying its own mtime of `1577836800`. `make` again answered "up to date" in all three repeats; the source read `zero` and the target still held `one`.

## Restores: eight stale targets, eight recompiles

The second arm is the shape a rollback takes. `cp -p`, `rsync -a`, `tar -xp` and `unzip` all preserve or restore the archived timestamp, so restoring an older revision puts older content on disk with an older mtime — and any consumer that asks "is the input newer than the output" concludes nothing happened.

| Restore | make verdict | make target | make source | bytecode verdict | child |
|---|---|---|---|---|---|
| `cp -p` | up to date | `one` | `zero` | recompiled | `9` |
| `rsync -a` | up to date | `one` | `zero` | recompiled | `9` |
| `tar -xp` | up to date | `one` | `zero` | recompiled | `9` |
| `unzip` | up to date | `one` | `zero` | recompiled | `9` |

Each row ran twice: eight make cells and eight bytecode cells, and every cell agreed. The restored file's mtime was `1591012800` and the target's was in the `17979853xx` range, so the source was older by about six and a half years in every cell (`1591012800` is 2020-06-01T12:00Z, the targets are 2026-12-23T00:22Z). The zip arm is a construction rather than a natural restore — only `unzip` is installed on the host, not `zip` — so the archive was written with Python's `zipfile` and an explicit 2020 timestamp, and the record labels it that way.

The bytecode column is the interesting one, because it survives this direction. A timestamp `.pyc` tests equality, not order: an mtime that is older than the stamped value is simply not equal, so the cache invalidates and the new value (`9`) ran in all eight cells. Ordering consumers fail on restores; equality consumers fail on same-second rewrites. Neither contract is safe in both directions.

There is one restore that does fool the interpreter, and it is the one that reproduces the exact pair. Writing two different ten-byte variants inside one second and then forcing the source's mtime back to the value stamped in the header left the `.pyc` unchanged and the child printing `1`, twice out of two. That arm needed `touch` to set the timestamp to a specific value, so it is a crafted case rather than something an ordinary `cp -p` produces — but an archive that stores whole-second mtimes and a working tree that was compiled in an earlier run can produce it without anyone choosing to.

## git reports the edit that the cache ignores

The contrast arm runs the same edit — `VALUE = 1` to `VALUE = 2`, same length, same second — inside a fresh repository. `git status --porcelain` printed `M m.py` in all three repeats, and `git diff -U0` printed the real hunk, `-VALUE = 1` over `+VALUE = 2`. `git ls-files --debug` showed why the stat fast path did not save git from itself: the index entry carried mtime `1797985335:134384381`, and the edited file's mtime was `1797985335152877180` — same second, different nanoseconds, so the stat data differed and git hashed the blob instead of trusting it.

That is the documented split. The index format stores "32-bit mtime seconds", "32-bit mtime nanosecond fractions" and "32-bit file size" ([git index format](https://git-scm.com/docs/index-format)), and `git update-index --refresh` is described as re-matching "the stat information of a file with the index" without calculating a new hash ([git-update-index](https://git-scm.com/docs/git-update-index)). Stat data is a fast path over content, not a substitute for it.

One limitation belongs here rather than in a footnote: this probe changed the nanoseconds as well as the bytes, so it does not test what git does when every stat field is identical. It is evidence that git noticed this edit, not evidence that git hashes on every read. The practical point stands either way — a clean or dirty status tells you what git believes about the working tree, and nothing at all about whether a build downstream of it ran. A green diff and a current artifact are different claims.

## A probe for your own toolchain

Three commands answer which contract your stack uses. Run them in a scratch directory, not in a repository you care about.

1. Read the header of the bytecode file. After importing a module once, the interpreter writes `__pycache__/m.cpython-312.pyc`; bytes 0 to 3 are the magic, 4 to 7 the flags, and if the flags field is `0`, bytes 8 to 11 are the source mtime and bytes 12 to 15 the source size, both as unsigned 32-bit little-endian integers. `struct.unpack("<III", data[4:16])` on the first 16 bytes gives you flags, mtime and size in one line. A flags value of `1` or `3` means a hash pyc and the last eight bytes of the header are a source hash.
2. Compare those three numbers against the source's current state: `stat -c '%Y %s' m.py` gives whole-second mtime and size, and `stat -c '%y' m.py` gives nanosecond mtime. If the header's mtime and size match the source while the content hash does not, you have found the contract in the wild.
3. Ask the build what it thinks: `make -q` exits `1` when the target is out of date and `0` when it believes it is current, and `make --debug=b` prints the timestamps it compared (the manual's prerequisite section is the reference for what "newer" means — [make prerequisites](https://www.gnu.org/software/make/manual/html_node/Prerequisite-Types.html)). Touch nothing, restore nothing, and run it once before and once after a same-second rewrite of the input.

The last step is the one people skip. The failure is not visible in the file; it is visible in the comparison, and the comparison only prints in a debug run or in the header bytes.

## Decisions for a harness author

These are decisions, ranked by how much of the failure they remove. Only the first two address the measured arms.

1. Prefer a content key where you own the build. `PYTHONDONTWRITEBYTECODE=1` (or `-B`) stops the harness process writing `.pyc` files — the documented effect is that "Python won't try to write `.pyc` files on the import of source modules" ([command line and environment](https://docs.python.org/3/using/cmdline.html)) — which is what one published fixture on this site did with `-B` after a bytecode file entered its commit tree ([agent-shell-cwd-state-leak-2026](https://baeseokjae.github.io/posts/agent-shell-cwd-state-leak-2026/)). It stops new caches being written; it does not delete one already on disk, and it does not stop a `.pyc` that still validates from being read, so clear `__pycache__` where an old one exists. Where bytecode must be kept, PEP 552's checked hash puts the decision on content; where archives or outputs are produced, a content-addressed name makes the question disappear.
2. Treat every preserve-mode restore as a build boundary. `cp -p`, `rsync -a`, `tar -xp`, `unzip`, an older checkout, a container layer and a snapshot rollback can all install older content with an older mtime; the measured answer is `make -B`, a clean of the derived tree, or a `touch` on the restored input. The related hardlink case is a different failure in the same neighbourhood — there a rollback writes through into the live tree ([agent-workspace-hardlink-snapshot-rollback-2026](https://baeseokjae.github.io/posts/agent-workspace-hardlink-snapshot-rollback-2026/)).
3. Assert on the artifact's content, not its timestamp. The probe records a build that answered "up to date" while the target held different bytes; an assertion that hashes the target after the build catches that, a `find -newer` check does not.
4. Record the header, not just the outcome. If you are debugging a stale import, the four numbers in the header plus `st_mtime_ns` and the size settle in one read whether the cache was wrong or the source was.
5. Do not assume a coarser filesystem behaves like this one. The nanosecond comparison that saved `make` here is a property of the filesystem, not of `make`; on a filesystem that stores whole seconds the same fixture would compare equal.

## What this does not show

One host, one interpreter (CPython 3.12.3, GCC 13.3.0), one filesystem labelled `ext2/ext3` by `stat -f -c %T` with nanosecond timestamps, aarch64, no network, 2.6 MiB of fixtures, 17.6 s of wall time. The bytecode matrices use a single 10-byte module; packages, namespace packages and zipimport were not measured, though the header contract makes them equivalent in principle. The make arms use one two-rule Makefile and `cp` as the recipe. Coarse-granularity filesystems and network mounts were not available, so the whole-second make failure is stated as a hypothesis rather than a measurement, and the zip arm uses a constructed 2020 timestamp. The git arm changed nanoseconds along with content. Search demand for this topic is zero in the property's 2026-11-21..2026-12-18 query snapshot; this is an editorial experiment on a measured mechanism, not a response to readers asking for it. Cost of the run is unknown, not zero.

Timestamps as ties are not unique to builds: the same equality-versus-ordering confusion decides the order of remembered facts in [agent-memory-timestamp-recency-ordering-2026](https://baeseokjae.github.io/posts/agent-memory-timestamp-recency-ordering-2026/), and the other end of the rollback story, capturing the snapshot in the first place, is in [agent-memory-wal-backup-snapshot-2026](https://baeseokjae.github.io/posts/agent-memory-wal-backup-snapshot-2026/). A file descriptor that survives a rotation is the same path-versus-identity theme from the other side ([agent-log-rotation-open-fd-2026](https://baeseokjae.github.io/posts/agent-log-rotation-open-fd-2026/)).

## Files and related reading

Every number above is in this article's evidence directory, which is what the publisher commits with the post: [probe.py](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-same-second-edit-stale-artifact-2026/probe.py) is the exact stdlib-only script (A 15 cells, B 10, C 18, D 3, with the environment block); [probe-results.json](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-same-second-edit-stale-artifact-2026/probe-results.json) is the raw record with sha256, size, `mtime_s`, `mtime_ns` and pyc header fields per cell; [METHOD.md](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-same-second-edit-stale-artifact-2026/METHOD.md) is the reproduction recipe and the four pitfalls found while building it; [probe.out](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-same-second-edit-stale-artifact-2026/probe.out) is the console summary of the same run; [python_validate_source.txt](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-same-second-edit-stale-artifact-2026/python_validate_source.txt) holds the two validator entry points as they exist on the run host, signatures and docstrings only; [measured_at.txt](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-same-second-edit-stale-artifact-2026/measured_at.txt) is the clock reading at the end of the run. Nothing needs network access to rerun any of it, and nothing in it is a third-party download.
