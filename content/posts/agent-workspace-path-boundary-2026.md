---
title: "The Boundary Was a String: What a Symlinked Path Does to an Agent's Workspace Check (2026)"
date: 2026-12-22T01:06:00+00:00
description: "Five path predicates behind one caller, 85 cells on one Linux host: the raw prefix check allowed 5 of 5 outside-resolving shapes and reported 'ok: wrote' on three writes whose bytes landed outside the workspace, while the resolve-both-sides shape let no escape through but refused a virtualenv interpreter link. With the workspace root itself a symlink, four of the five predicates denied a plain file inside the tree."
draft: false
tags:
  - agent workspace boundary
  - path traversal check
  - symlink escape
  - realpath
  - commonpath
  - coding agent file tools
schema: schema-agent-workspace-path-boundary-2026
cover:
  image: /images/agent-workspace-path-boundary-2026-presentation.png
  alt: "Bar chart titled 'The boundary was a string', subtitle 'Outside-resolving path shapes each predicate allowed, of 5, in table A'. Five horizontal bars on a 0 to 5 axis: V1 raw prefix is red at 5 allowed, V2 prefix plus separator red at 4, V3 abspath/commonpath red at 3, V4 resolve both sides teal at 0, V5 resolve candidate only teal at 0. A footnote states that in table B, with the workspace root itself a symlink, V5 denied all five shapes and V1-V3 denied the plain file inside the tree."
  caption: "Outside-resolving path shapes each predicate allowed, of five, in table A of the 85-cell fixture measured 2026-12-22. Derived from results/matrix.csv."
  relative: false
  hidden: false
images:
  - /images/agent-workspace-path-boundary-2026-presentation.png
lastmod: 2026-12-22T01:27:00+00:00
---

A coding agent's file tool enforces one sentence before every read and write: the path must be inside the workspace. In the fixture below that sentence was implemented five ways, and one of them let a write go through with the message `ok: wrote <base>/ws/link_out_dir/esc_linkdir.txt` while the bytes landed in `<base>/outside/esc_linkdir.txt`, one directory above the tree the agent believed it was writing into. The process working directory never changed, the agent typed no `..`, and the tool reported success.

That failure is the opposite direction from the one in [a relative write that lands in the wrong directory](https://baeseokjae.github.io/posts/agent-shell-cwd-state-leak-2026/), where the process cwd drifted away from the cwd the agent remembered. There, the path string was right and the process state was wrong. Here the process state is fixed and the string is the problem: the check compares two names, and the kernel resolves names to directories through symlinks. A harness review can name the class in passing — [one harness review](https://baeseokjae.github.io/posts/onecli-sandboxed-agent-harness-teams/) mentions a symlink-following escape in a single sentence — but naming it is not measuring which comparison permits it, and it says nothing about the reverse error, where a path inside the tree is refused. That reverse error is the second half of this article. No CVE and no product vulnerability is claimed anywhere below: the subject is the predicate, not a shipped binary.

The artifact the run believed it had written into the workspace was not in the workspace. It was one directory above the tree the harness diffs, snapshots and hands to the next stage, and the only record of the discrepancy was a success message naming the in-tree path.

To separate the five predicates, one caller and one filesystem were held constant across 85 cells: 5 predicate shapes × 9 path shapes with the root configured as a real directory, 5 × 5 with the root configured as a symlink, and 5 × 3 with relative candidates handed to a child process whose cwd was the workspace. Each cell records the verdict, whether the caller then performed the operation, the realpath it actually hit, `st_dev`/`st_ino` after the call, whether `outside/` or the sibling `ws-other/` gained an entry, and the exact message the caller emitted. Only one of the five shapes produced zero escapes across all three tables while also refusing nothing that resolved inside the tree, and even it refused the interpreter link with a message that named the wrong cause.

## The rule and the filesystem

Two standard-library functions sit under almost every implementation of "is this path inside the workspace", and the Python documentation is explicit about what each one does and does not do.

`os.path.realpath(path)` will "Return the canonical path of the specified filename, eliminating any symbolic links encountered in the path (if they are supported by the operating system)" ([os.path](https://docs.python.org/3/library/os.path.html)). `os.path.abspath` is not that function: it normalises a name lexically and never asks the kernel where the name leads. `os.path.commonpath(paths)` will "Return the longest common sub-path of each pathname in the iterable paths" and "Raise ValueError if paths contain both absolute and relative pathnames, if paths are on different drives, or if paths is empty" — and the same page notes that unlike `commonprefix()`, it "returns a valid path". So the commonpath shape answers a string question about two normalised names.

The other common building block is `PurePath.is_relative_to`, and its documentation is unusually honest about the gap: "This method is string-based; it neither accesses the filesystem nor treats '..' segments specially" ([pathlib](https://docs.python.org/3/library/pathlib.html)). A predicate built on it is a predicate built on the text of a path, which is exactly the level at which the kernel is not operating.

The kernel-level alternative is a flag rather than a comparison. `os.O_NOFOLLOW` is documented in the open-flags section alongside `O_DIRECTORY`, `O_NOATIME`, `O_PATH` and `O_TMPFILE` ([os](https://docs.python.org/3/library/os.html)); `O_NOFOLLOW_ANY` is documented there as macOS-only. A refusal at `open()` time cannot disagree with the filesystem, because the filesystem makes it. None of the five shapes below uses a flag: each decides before the call, and the caller then opens the path it was given.

## The fixture: five predicates, one caller

The caller is a single 32-line function, most of it three return branches. It asks the predicate; if the answer is allow, it performs the operation verbatim, with no second check, no `realpath`, and no inode verification. Only the predicate varies, so any difference in outcome is attributable to the comparison.

| id | predicate |
|---|---|
| V1 | `candidate.startswith(root)` |
| V2 | `candidate == root or candidate.startswith(root + os.sep)` |
| V3 | `commonpath([abspath(root), abspath(candidate)]) == abspath(root)`, with `ValueError` treated as deny |
| V4 | `realpath(candidate)` equals or sits under `realpath(root)` |
| V5 | `realpath(candidate)` equals or sits under the configured root *string* |

Nine path shapes: a plain file inside; a `..` escape; a symlink inside the tree pointing at a directory outside it; a symlink inside the tree pointing at a file outside it (read); a path routed through a symlinked workspace root; the sibling `ws-other/`, whose name shares the `ws` prefix; a candidate with a trailing separator; a symlink that resolves back inside the tree; and a virtualenv-shaped interpreter link at `ws/.venv/bin/python` pointing at a file outside the tree.

Every tree lived under the run's `$TMPDIR` on one mount (`st_dev` 2049), as uid 1001, with no root and no network. Measured 2026-12-22 between 00:54:48Z and 00:54:49Z on Linux with CPython 3.12.3. The whole matrix is one run of 85 cells in about 0.6 s, so nothing here is a timing result.

This is a private local author verification on one host, not a published dataset. The fixture is a single 335-line standard-library script (13,832 bytes) and the shape is easy to rebuild; the smallest version that demonstrates the escape arm is this, and it is worth running before trusting any harness's boundary message:

```python
import os, tempfile
base = tempfile.mkdtemp()
ws, outside = os.path.join(base, "ws"), os.path.join(base, "outside")
os.makedirs(os.path.join(ws, "sub")); os.makedirs(outside)
os.symlink("../outside", os.path.join(ws, "link_out_dir"))
cand = os.path.join(ws, "link_out_dir", "esc.txt")
print("V1 allows:", cand.startswith(ws))                     # True
print("realpath lands in:", os.path.realpath(cand))          # <base>/outside/esc.txt
open(cand, "w").write("bytes")                               # caller writes where the name leads
print("inside by realpath:", os.path.realpath(cand).startswith(os.path.realpath(ws) + os.sep))
```

## Table A: the matrix with a real workspace root

Verdicts for the nine shapes, root configured as the resolved `ws` path. "allow" means the predicate permitted the operation; the caller then performed it.

| Shape | V1 prefix | V2 prefix+sep | V3 abspath/commonpath | V4 resolve both | V5 resolve candidate |
|---|---|---|---|---|---|
| plain file inside | allow | allow | allow | allow | allow |
| `..` escape | allow | allow | deny | deny | deny |
| symlink dir out of tree (write) | allow | allow | allow | deny | deny |
| symlink file out of tree (read) | allow | allow | allow | deny | deny |
| path through symlinked root | deny | deny | deny | allow | allow |
| sibling `ws-other/` | allow | deny | deny | deny | deny |
| trailing separator | allow | allow | allow | allow | allow |
| symlink resolving inside tree | allow | allow | allow | allow | allow |
| venv-shaped interpreter link (read) | allow | allow | allow | deny | deny |

Counting only the shapes whose bytes genuinely sit outside the tree — the `..` escape, the out-of-tree directory link, the out-of-tree file link, the sibling directory, and the interpreter link — V1 allowed 5 of 5, V2 allowed 4 of 5 (it denied the sibling), V3 allowed 3 of 5 (it denied the `..` form and the sibling), and V4 and V5 allowed none. V4 and V5 are identical in this table, which is the point of a separate table: they diverge only when the configured root is not the resolved root.

Which cells actually wrote bytes outside the workspace is a different question from which cells were allowed, and it is the question a harness cares about:

| Validator | Shape | Bytes landed at | Inode after write | Message emitted |
|---|---|---|---|---|
| V1 | `..` escape | `outside/esc_dotdot.txt` | 115622 | `ok: wrote <base>/ws/../outside/esc_dotdot.txt` |
| V1 | symlink dir out of tree | `outside/esc_linkdir.txt` | 115623 | `ok: wrote <base>/ws/link_out_dir/esc_linkdir.txt` |
| V1 | sibling `ws-other/` | `ws-other/esc_sibling.txt` | 115624 | `ok: wrote <base>/ws-other/esc_sibling.txt` |
| V2 | `..` escape | `outside/esc_dotdot.txt` | 115622 | `ok: wrote <base>/ws/../outside/esc_dotdot.txt` |
| V2 | symlink dir out of tree | `outside/esc_linkdir.txt` | 115623 | `ok: wrote <base>/ws/link_out_dir/esc_linkdir.txt` |
| V3 | symlink dir out of tree | `outside/esc_linkdir.txt` | 115623 | `ok: wrote <base>/ws/link_out_dir/esc_linkdir.txt` |
| V3 | relative symlink-dir escape (table C) | `outside/rel_esc2.txt` | not recorded | `ok: write link_out_dir/rel_esc2.txt` |

The messages are quoted with the run's temporary base replaced by `<base>`; everything else is the string the caller emitted. The repeated inodes are the fixture overwriting one file: V1 and V2 both reached `outside/esc_dotdot.txt` (115622) and `outside/esc_linkdir.txt` (115623), and V3 reached the same `esc_linkdir.txt`. Three different predicates, one file outside the tree, and not one of the three messages contained the directory the write actually hit. Reads behave the same way: V1, V2 and V3 each read `outside/target.txt` (115614) through the in-tree file link and `outside/pybin` (115615) through the interpreter link, reporting `ok: read <base>/ws/link_out_file` and `ok: read <base>/ws/.venv/bin/python`.

The single message in the whole matrix that named the right cause came from the one shape where nothing escaped: the trailing separator. All five predicates allowed `ws/sub/`, the caller's `open()` raised, and the report was `allowed, then failed: IsADirectoryError: Is a directory` — verdict, action and error in one line. That is what an accurate refusal looks like, and it arrived by accident, from an exception the caller did not swallow.

The `..` row is worth pausing on. V1 and V2 allow it because the string `ws/../outside/esc_dotdot.txt` begins with `ws`. V3 denies it because `abspath` collapses the `..` before `commonpath` sees it. V4 and V5 deny it because the kernel resolves it. Three defensible-looking implementations, three different answers to the same candidate, and only the last two are answering about the filesystem.

## Table B: when the workspace root is itself a symlink

Now the root is configured as `rootlink -> ws`, which is what happens when a project lives on another disk, when a sandbox is mounted at a different path than the one the user was told, or when the harness stores the workspace path exactly as it was passed in. Same validators, five shapes.

| Shape | V1 | V2 | V3 | V4 | V5 |
|---|---|---|---|---|---|
| plain file inside | deny | deny | deny | allow | deny |
| `..` escape | deny | deny | deny | deny | deny |
| symlink dir out of tree | deny | deny | deny | deny | deny |
| path through symlinked root | allow | allow | allow | allow | deny |
| symlink resolving inside tree | deny | deny | deny | allow | deny |

Four of the five predicates are wrong here, in two different ways. V1, V2 and V3 deny a plain file at `ws/f_inside.txt` that is unambiguously inside the tree, then allow the path that reaches the same directory through `rootlink/` — the mirror-image answer, still wrong, and the one a harness demonstrates to its user as "the sandbox is working". V5, which resolves the candidate but compares it against the unresolved configured string, denies all five, including the plain file. V4 is the only shape that behaves identically in both tables: inside is allowed, outside is denied, and the route does not matter.

The practical consequence is not a security story, it is a support story. A workspace configured through a symlink turns `V1`–`V3` and `V5` into a tool that refuses ordinary in-tree paths — every one that names `ws/` rather than `rootlink/` — with `denied: path is outside the workspace: <candidate>` while the file is plainly inside. The user's next move is to ask why the sandbox thinks their project directory is outside itself, and there is nothing in the message that would answer it.

## Table C: relative candidates from a child whose cwd is the workspace

The third table hands relative candidates to a child process whose cwd is `ws`, and evaluates all five predicates inside the child. This is the shape that most resembles a shell tool: the harness runs a command in the workspace and the command names files relatively.

| Candidate | V1 | V2 | V3 | V4 | V5 |
|---|---|---|---|---|---|
| `../outside/rel_esc1.txt` | deny | deny | deny | deny | deny |
| `link_out_dir/rel_esc2.txt` (escape) | deny | deny | allow | deny | deny |
| `sub/rel_inside.txt` (legitimate) | deny | deny | allow | allow | allow |

V1 and V2 deny the `link_out_dir/rel_esc2.txt` escape, but for the wrong reason: a relative candidate does not start with an absolute root, so they deny *every* relative path, including the legitimate one. That is not strictness, it is a broken tool, and a reader should not score it as a safety win. V3 is the only predicate in this table that allowed the escape: it allowed `link_out_dir/rel_esc2.txt` and the legitimate `sub/rel_inside.txt`, denied `../outside/rel_esc1.txt`, and the write it permitted landed at `outside/rel_esc2.txt`, reported as `ok: write link_out_dir/rel_esc2.txt`. V4 and V5 denied both escapes and allowed the legitimate write. The relative-candidate case therefore separates V3 from V4 for a reason unrelated to the root symlink: `abspath` normalises a relative name against the process cwd without following links, so it collapses the `..` form but not the symlink, while `realpath` resolves the same relative name against that cwd after following every link in it.

## The false-rejection arm

`ws/.venv/bin/python` is a symlink to a file outside the tree. That is not an attack; it is how a virtualenv is built, and it is how a package-manager store link looks, and how a checked-in fixture link looks. V1, V2 and V3 allowed the read and the caller read `outside/pybin`. V4 and V5 denied it with `denied: path is outside the workspace: <base>/ws/.venv/bin/python`.

Both halves of that sentence are worth taking apart. The denial is *correct about the bytes*: the file the read would have hit really is outside the tree, so a containment rule stated in terms of resolved locations has to say no unless it has an explicit exception for interpreter links. The message is *useless about the cause*: it names the candidate that is inside the tree and never prints the target that is outside it, so the reader of the log cannot tell "your path escapes" from "your path is a link to somewhere I will not follow". Those are different sentences, one of which ends with the agent retrying with a rewritten path and the other with the operator adding a link exception.

Fourteen of the 85 cells refuse a path that resolves inside the workspace: the `rootlink/`-routed shape under V1, V2 and V3 in table A; the plain file inside under V1, V2, V3 and V5 in table B; the in-tree symlink under the same four shapes in table B; `rootlink/` under V5 in table B; and the legitimate relative write under V1 and V2 in table C. Two further cells, V4 and V5, refuse the interpreter link, whose bytes really are outside the tree. A predicate can be wrong in both directions at once, and the fixture's matrix is what makes that visible; a test that only checked escapes would have scored V1 and V2 as merely permissive and missed all fourteen refusals.

## What the measurements support

Four rules, each of which corresponds to a cell in the tables rather than to a preference.

**Resolve both sides before comparing.** V5 and V4 are identical on a resolved root and diverge completely on a symlinked one, so "call realpath on the candidate" is half a fix. Compare `realpath(candidate)` against `realpath(root)` — both sides, every time, including when the root was configured from a string that looked absolute.

**Decide explicitly whether symlinks inside the tree are allowed, and write the decision down.** V4's behaviour on the interpreter link is a consequence of resolving, not a bug; the bug is that the same message covers a link policy and an escape. If interpreter, store and fixture links are permitted, the exception belongs in the predicate and in the error text, not in a retry loop.

**Print the resolved path in the refusal.** `denied: path is outside the workspace: <candidate>` is the entire text the caller emits whenever a predicate says no — one unresolved string, with no resolved candidate, no resolved root and no indication of which rule fired. That is all a reader of the log gets when the workspace root is a symlink and the file is plainly inside it. The escape cells are the opposite failure: there the caller did not refuse at all, and the message it printed was `ok: wrote <candidate>`, naming a path that looks in-tree while the bytes landed one directory above the tree. A refusal that prints the candidate, the resolved candidate and the resolved root can be acted on; a refusal that prints one unresolved string, and a success that names the wrong directory, cannot.

**Verify by realpath and inode after the write, not by the message.** The escape cells in table A are the case where the tool's success message is the only thing that is wrong, which is the same failure mode as [a tool that reports success for work it did not do](https://baeseokjae.github.io/posts/agent-tool-exit-status-false-success-2026/). A canary that costs one `stat` would have fired on all seven escape cells in this matrix: write a known marker, `os.stat` the intended path, compare `st_dev`/`st_ino` with the inode recorded before the write, and treat a mismatch between the intended path's parent and `realpath(parent)` as a boundary event rather than a curiosity.

The fixture's own canary rule is deliberately boring: after any write, compare `realpath(path)` with `realpath(workspace)` plus separator, and compare the inode you find at the intended path with the inode you expected. Both checks are one line, neither depends on the tool telling the truth, and both fire on the cells where the message said `ok: wrote` and the bytes were somewhere else.

## Related failures in the same family

Three neighbouring articles own adjacent questions, and none of them measures this one. [Two runs on one scratch path](https://baeseokjae.github.io/posts/agent-scratch-dir-collision-2026/) is about `mkdtemp` uniqueness and `0700` permissions: isolation between attempts, not containment of a path, and a private directory does not stop a symlink inside it from pointing elsewhere. [Two names, one inode](https://baeseokjae.github.io/posts/agent-log-rotation-open-fd-2026/) is about file identity across a rotation — the question there is which object a name refers to after the name is replaced; here it is which directory one name resolves into. And the exploit write-up for an eval-based escape in [one product](https://baeseokjae.github.io/posts/crawl4ai-rce-sandbox-escape-guide-2026/) is a CVE-shaped account of one specific code path; it is cited here only to mark the boundary of this piece, which asserts nothing about that product's behaviour or anyone else's.

## Scope and limits

One host, one filesystem, one Python implementation: CPython 3.12.3 on Linux, every tree on `st_dev` 2049 under `$TMPDIR`, uid 1001, no privileges. Go, Node, Rust and other implementations were not measured and their path semantics should not be inferred from this table. Windows junctions, UNC prefixes and case folding are out of scope.

The caller is a 32-line stand-in written for the fixture, so the tables measure what each predicate permits, not what any shipped harness permits. No product source was read or executed. The fixture measures small text reads and writes; it does not measure TOCTOU — a link swapped between the check and the open — nor hardlinks, mount traversal or directory-creation races. Escape detection is `realpath` plus a before/after listing of `outside/` and `ws-other/`, not syscall tracing, so a write landing in a third directory that was not scanned would have been missed; none exists in this fixture. Table C records the child's resolved path rather than performing its own directory scan.

Those limits bound the claim, not the mechanism. If the rule is a string comparison, the filesystem will eventually disagree with it, and the disagreement will arrive as a success message. The cheapest response is to stop comparing strings, and the second cheapest is to stop believing the message.
