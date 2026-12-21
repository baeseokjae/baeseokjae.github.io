---
title: 'The One-Line Edit That Rewrote 300 Lines: Newline Translation in an Agent''s File Writes'
date: 2026-12-20 00:00:00+00:00
description: "An agent changes one line and the review says 300 insertions and 300 deletions. On a 300-line CRLF fixture, six write paths ran against the same commit: the default CPython text-mode read/write left 0 of 300 CRLF intact and shrank the file by exactly 298 bytes, while binary replace, temp-file-plus-rename, GNU sed -i and a newline='' read/write preserved every terminator. Five repair layers plus a no-layer control, including core.autocrlf and .gitattributes, changed neither the write-time diff nor the stored blob; two of them only re-expanded CRLF on the next checkout."
draft: false
schema: schema-agent-write-newline-normalization-2026
tags:
  - agent rewrote whole file
  - crlf lf diff
  - python newline translation
  - git diff ignore-cr-at-eol
  - core.autocrlf
  - gitattributes text=auto
  - patch does not apply line endings
  - coding agent file write
  - git ls-files eol
  - one line change 300 insertions
cover:
  image: /images/agent-write-newline-normalization-2026-presentation.svg
  alt: 'Two write paths over one 300-line CRLF file. Top panel: a text-mode read and write ends at 8,402 bytes with 0 of 300 CRLF kept and a 300-insertion, 300-deletion diff. Bottom panel: reading and writing bytes ends at 8,702 bytes with all 300 CRLF kept and a one-insertion, one-deletion diff. Footer: git diff --ignore-cr-at-eol reports one insertion and one deletion for both.'
  caption: 'Measured fixture, 2026-12-20: git 2.43.0, CPython 3.12.3, one Linux host. Diagram of the two arms in Table 1, not a vendor result.'
  relative: false
  hidden: false
images:
- /images/agent-write-newline-normalization-2026-presentation.svg
lastmod: '2026-12-20T07:16:00+00:00'
---

An agent is asked to change one line in one file. It opens the file, replaces the line, writes the file back, and reports success. The pull request that follows says `300 insertions(+), 300 deletions(-)` for a file that has 300 lines in it, and the patch git produces for it is 46 times the size of the 385-byte patch that carries a one-line change. Nothing raised, nothing logged, and once the commit lands, `git status` is clean.

The edit is usually blamed first, then the model, then the harness. In the fixture below the cause is the write primitive: CPython's text mode translates line termini on the way in and on the way out. This article measures six write paths against the same commit, then measures five repair layers and a no-layer control that people apply to stop it, and shows which of them fixes anything.

Every number here comes from one fixture repository built and re-run on a single host on 2026-12-20, with git 2.43.0, CPython 3.12.3 and GNU sed 4.9. The raw records and the scripts that produced them are linked at the end; the scripts are the reproduction path.

## What the primitive does

The `open()` documentation is explicit about both directions. For `newline=None`, "universal newlines mode is enabled. Lines in the input can end in `'\n'`, `'\r'`, or `'\r\n'`, and these are translated into `'\n'` before being returned to the caller." On write, "any `'\n'` characters written are translated to the system default line separator, `os.linesep`" ([docs.python.org/3/library/functions.html](https://docs.python.org/3/library/functions.html#open)).

So a text-mode read/write is not a copy with a substring replaced. It is a decode that folds every CRLF into `\n`, followed by an encode that emits the host's separator. On Linux that separator is `\n`, so a CRLF file loses one byte per line; on Windows it is `\r\n`, so an LF file gains one. The content is identical either way, which is why no validator, schema check or unit test notices.

Git does not compress the result. A terminator is part of the line, so when every terminator changes, every line differs. `git diff --ignore-cr-at-eol` exists precisely because it compares while ignoring those bytes: "Ignore carriage-return at the end of line when doing a comparison" ([git-scm.com/docs/git-diff](https://git-scm.com/docs/git-diff)). Any review surface that compares with CR tolerance therefore shows a clean one-line diff for a whole-file rewrite.

## The fixture

One repository, one file, `src/records.txt`, 300 lines, each line unique and countable, generated from a fixed pattern: a four-digit line number, a tag, and a value derived from the line number. Line 1 is `0001|base|record-value-0007`, line 200 is `0200|base|record-value-1400`. Committed once with CRLF terminators: 8,700 bytes, 300 CRLF, zero bare-LF lines.

Each arm starts from an independent copy of that commit, is reset with `git checkout -f -- .`, and then performs exactly one edit: line 200 becomes `0200|edit|record-value-EDITED`, two bytes longer than the line it replaces. The expected good outcome is therefore 8,702 bytes, 300 CRLF, and a one-line diff. Every arm was measured with the same counting function — byte length, CRLF count, LF count, lines terminated by a bare LF, and any CR that is not followed by LF — plus `git diff --numstat`, `git diff --stat`, both again under `--ignore-cr-at-eol`, and `git ls-files --eol`.

## Table 1: six write paths, one committed file

Baseline before every arm: 8,700 bytes, 300 CRLF, 0 bare-LF lines. Measured 2026-12-20 with git 2.43.0, CPython 3.12.3, GNU sed 4.9 on Ubuntu 24.04.5.

| Write path | Bytes | CRLF | Bare-LF lines | `diff --numstat` | `--ignore-cr-at-eol` | `ls-files --eol` | 385-B pre-edit patch |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `open(p,'r')` then `open(p,'w')`, newline unset | 8,402 | 0 | 300 | 300 300 | 1 1 | `i/crlf w/lf` | does not apply (`rc 1`) |
| read bytes, replace the line's bytes, write bytes | 8,702 | 300 | 0 | 1 1 | 1 1 | `i/crlf w/crlf` | applies (`rc 0`) |
| same bytes, written to a temp path then `os.replace` | 8,702 | 300 | 0 | 1 1 | 1 1 | `i/crlf w/crlf` | applies (`rc 0`) |
| `sed -i 's/<old>/<new>/'` (GNU sed 4.9) | 8,702 | 300 | 0 | 1 1 | 1 1 | `i/crlf w/crlf` | applies (`rc 0`) |
| text-mode append of one line | 8,716 | 300 | 1 | 1 0 | 1 0 | `i/crlf w/mixed` | applies (`rc 0`) |
| `open(..., newline='')` read and write | 8,702 | 300 | 0 | 1 1 | 1 1 | `i/crlf w/crlf` | applies (`rc 0`) |

One row of six rewrote the file. That count matters for how the problem gets described: it is not true that most write paths are destructive, and a post that claimed so would be wrong. The default text-mode read/modify/write is destructive, and it is the shape a coding agent reaches for when it "reads the file, changes a line, saves the file" without a tool that preserves bytes. GNU sed lands on the safe side for a documented reason: `-i` edits in place by "creating a temporary file and sending output to this file rather than to the standard output", then renaming it at the end of the file ([gnu.org/software/sed/manual](https://www.gnu.org/software/sed/manual/sed.html)), and it copies bytes, so there is no decode to translate.

The last column is the pre-edit patch: a 385-byte unified diff for a one-line change at line 150 of the original file, captured with `git diff` as bytes and tested with `git apply --check` after each arm. It applies to every arm that left the termini alone and fails on the one that did not. The same check on the mirrored LF fixture reverses with the direction: there the plain text-mode write is a byte-for-byte no-op apart from the edited line and the patch still applies, while the write forced to CRLF output breaks it.

The append row is the quiet one. It leaves all 300 CRLF intact, adds 16 bytes for a 15-byte line plus its terminator, and produces a completely readable one-line diff — but it terminates the new line with a bare LF, so `git ls-files --eol` switches from `w/crlf` to `w/mixed`. A file with mixed termini is the case git's own documentation warns cannot be recreated by conversion, and it is what an agent adds by appending a line to a CRLF file in text mode.

## The byte identity

The text-mode arm ends 298 bytes shorter: `8700 - 8402 = 298`. That decomposes exactly into `-300 + 2` — one byte removed for each of the 300 CRLF terminators, plus the two bytes the new line content adds. The mirrored arm confirms it: writing with `newline='\r\n'` into the LF-dominant fixture turned 8,400 bytes into 8,702, a delta of `+302 = +300 + 2`.

That identity is the cheapest available signature of terminator translation, and it is also why the change looks like nothing in review. A file that shrinks by one byte per line, with a `--stat` that reads `600 +++---`, is a file whose every terminator flipped. If a diff's deletion count equals the file's line count and the intended change was one line, the write path is the problem, not the edit.

## The patch that stops applying

A patch built against the original file does not survive the rewrite. A 385-byte unified diff for the one-line change applies cleanly (`git apply --check` returns 0, `patch -p1 --dry-run` returns 0) to a clean CRLF tree, and fails on the rewritten worktree: git returns 1 with `error: patch failed: src/records.txt:147` and `error: src/records.txt: patch does not apply`, and GNU patch returns 1 with `Hunk #1 FAILED at 147 (different line endings)`.

The reverse artifact is worse than the failure. A patch generated after the rewrite is 17,847 bytes for a one-line change, because every line is a deletion and an insertion. It does apply to the original CRLF tree — and it fails against the rewritten one. Neither patch can carry a one-line change between the two forms, because there is no shared context to anchor to: at 300 changed lines out of 300, the "one-line patch" is a whole-file replacement wearing a diff header.

This is the consequence the failure condition in the brief asked about, and it is why the item is not a configuration note: the rewrite changes what a reviewer can review, what a patch can carry, and what the blob contains.

## Table 2: what the repair layers actually repair

The layers people reach for are applied before the write, on the already-committed CRLF fixture, and each arm repeats the same destructive text-mode edit and then commits. "Fresh checkout" is the file materialised from the stored blob (`git checkout -f HEAD -- src/records.txt` after deleting the worktree file); the workspace rules for this run forbid local clones, so there is no transport and no second repository.

| Layer | `diff` after write | staged numstat | stored blob | fresh checkout |
| --- | --- | --- | --- | --- |
| none | 300 300 | 300 300 | 8,402 B, 0 CRLF | 8,402 B, 0 CRLF |
| `core.autocrlf=true` | 300 300 | 300 300 | 8,402 B, 0 CRLF | 8,702 B, 300 CRLF |
| `core.autocrlf=input` | 300 300 | 300 300 | 8,402 B, 0 CRLF | 8,402 B, 0 CRLF |
| `*.txt text=auto` | 300 300 | 300 300 | 8,402 B, 0 CRLF | 8,402 B, 0 CRLF |
| `*.txt text eol=crlf` | 300 300 | 300 300 | 8,402 B, 0 CRLF | 8,702 B, 300 CRLF |
| `*.txt -text` | 300 300 | 300 300 | 8,402 B, 0 CRLF | 8,402 B, 0 CRLF |

No layer changes the diff at write time, none changes the staged numstat, and none changes the blob: all six configurations — the control and the five layers — store an 8,402-byte LF file. Two layers change what a checkout produces. With `core.autocrlf=true` or `text eol=crlf`, the next checkout re-expands the LF blob to 8,702 bytes with 300 CRLF terminators, so a developer working in that configuration never sees the rewrite in their working tree; the CRLF-ness of the file has become a property of their checkout, not of the repository. With no layer, `core.autocrlf=input`, `text=auto` or `-text`, the checkout yields the LF file and the rewrite is simply permanent.

The `text=auto` row is the one that surprises people, and the attribute state explains it. Before the edit, `git ls-files --eol` reported `i/crlf w/crlf attr/text=auto` (recorded as `ls_files_eol_before` in that arm) — the file was already in the index with CRLF, so the attribute existed and did nothing to the comparison. After `git add`, the index became `i/lf w/lf attr/text=auto`: normalisation happened at staging, as documented — "line endings are normalized to LF in the index every time the file is checked in" ([git-scm.com/docs/gitattributes](https://git-scm.com/docs/gitattributes)) — but by then 300 lines had already changed. The `eol` attribute behaves the same way: "this setting converts the file's line endings in the working directory to CRLF when the file is checked out", and it "has effect only if `text` or `text=auto` is set" ([git-scm.com/docs/gitattributes#_eol](https://git-scm.com/docs/gitattributes#_eol)).

So the honest split is: nothing repairs the write, two layers conceal its effect from one host, and four leave it visible and permanent. A team that adopts `core.autocrlf=true` after an incident has not fixed the harness; it has made the damage invisible to the developers who run with that setting and unchanged for everyone else, including CI.

## Why the reviewer sees nothing

The masking is in the review command, not in the configuration. Before the commit, `git diff --numstat` on the rewritten worktree reports `300 300` while `git diff --ignore-cr-at-eol --numstat` reports `1 1`; `git status --porcelain` shows the single line `M src/records.txt`, which is all a status check ever shows. After the commit, plain `git diff --numstat` is empty — correctly, since the worktree now matches the index — and the same split moves into the commit: `git diff --numstat HEAD^ HEAD` is `300 300`, `git diff --ignore-cr-at-eol --numstat HEAD^ HEAD` is `1 1`. All three repo-level arms in the record produced exactly that triple.

So a review surface that compares with CR tolerance renders a clean one-line diff while the committed tree holds a whole-file rewrite, and the review is exactly as good as the comparison it runs.

That is the trap: the command a reviewer trusts is the command that agrees with the intent rather than with the bytes. Reading the two side by side is the only way to see the difference — the numbers differ by a factor of 300 on the same fixture, 300 300 against 1 1.

## The Windows direction

The same primitive points the other way on a Windows host: `newline=None` writes `os.linesep`, which is `\r\n`, so an LF file patched through a text-mode read/write gains a byte per line. On this Linux host that path was reproduced by forcing the output separator: the LF-dominant fixture went from 8,400 bytes with 300 LF to 8,702 bytes with 300 CRLF, `git diff --numstat` 300 300, `git ls-files --eol` `i/lf w/crlf`.

The consequence for debugging is the part teams underestimate. The defect is host-dependent and silently so: a Linux developer cannot reproduce the Windows report, a Windows developer cannot reproduce the Linux one, and both describe the same bug in the same code. The mechanism is documented write-side translation rather than an execution on Windows — this run has no Windows host and says so.

## Assertions a reader can run

Three checks catch this class of failure in a harness, and each is cheap.

First, compare termini in bytes, before and after, and require the CRLF count to be unchanged by a content edit. Counting is two lines:

```python
def termini(b: bytes):
    crlf = b.count(b"\r\n")
    return {"bytes": len(b), "crlf": crlf, "bare_lf": b.count(b"\n") - crlf}

before = termini(Path(path).read_bytes())   # record this BEFORE the write
# ... the write under test ...
after = termini(Path(path).read_bytes())
assert after["crlf"] == before["crlf"]      # 8,700 -> 8,402 bytes fails here; 300 -> 150 fails too
```

Equality rather than presence is the point: `(before["crlf"] > 0) == (after["crlf"] > 0)` would pass a file with 150 of its 300 terminators rewritten. The check was run against three byte states, recorded in `experiment5_assertion.json`: the bytes-preserving edit passes, the text-mode rewrite fails, and a synthetic half-rewritten file — 300 CRLF reduced to 150 CRLF and 150 bare LF — fails on equality while passing the presence-only form. An append keeps the CRLF count equal and is caught by `bare_lf` rising from 0 to 1, which is the append row of Table 1.

Second, never accept a whole-file diff as a real change. If `git diff --numstat` deletions equal the file's line count and the task was a one-line edit, fail the step — do not report success.

Third, check the review command and the committed bytes separately. `git diff --numstat`, `git diff --ignore-cr-at-eol --numstat`, `git ls-files --eol` and `git cat-file -p HEAD:<path> | wc -c` answer four different questions: what changed, what changed ignoring termini, what the index thinks of the worktree, and what the blob holds. Run all four before saying a change is one line.

The write itself has a correct primitive. Keeping the bytes and doing the replacement on bytes is the whole fix:

```python
data = open(path, "rb").read()
data = data.replace(old_line, new_line, 1)
open(path, "wb").write(data)
```

`open(..., newline='')` does the same job for text work, because the documentation for that value is "line endings are returned to the caller untranslated" on read and "no translation takes place" on write — the arm measured above at 8,702 bytes with all 300 CRLF intact. What does not work is reaching for a repository setting after the fact, and the fixture's numbers are the reason: the blob was already LF.

## What the layers are still good for

`core.safecrlf` is the one setting that addresses the danger directly rather than the symptom. Its documentation is blunt about the risk — "CRLF conversion bears a slight chance of corrupting data" and "A file that contains a mixture of LF and CRLF before the commit cannot be recreated by Git" — and says that setting the variable to `true` "makes Git check if converting CRLF is reversible when end-of-line conversion is active" ([git-scm.com/docs/git-config#Documentation/git-config.txt-coresafecrlf](https://git-scm.com/docs/git-config#Documentation/git-config.txt-coresafecrlf)). It was not measured in this run, and it would not have stopped the write measured above — it evaluates conversion at add and checkout — but it does turn an irreversible mixed file into a refusal, which is the append arm's failure mode.

If a rewritten file has not been staged, the damage is worktree-only: `git checkout -f -- .` restores the committed bytes, and that column of the first repair pass recorded 8,700 bytes and 300 CRLF after the restore in all five configurations it covered — the `no_config` control plus the four layers `core.autocrlf=true`, `core.autocrlf=input`, `text=auto` and `text eol=crlf`. That pass is kept in the evidence directory under a `superseded` name because its later columns were measured in the wrong order; the restore observation predates the ordering error and is reported here only for that. Once the rewrite is committed, no checkout, `gitattributes` line or `autocrlf` value restores the original 8,700-byte CRLF blob — the repository stores 8,402 bytes of LF, which is the rewrite itself. What `core.autocrlf=true` and `text eol=crlf` do is re-expand that stored LF blob to 8,702 bytes with 300 CRLF on the next checkout: the same termini, two bytes longer for the edited line. That conceals the rewrite in those worktrees while the repository keeps the LF blob, and `git add --renormalize` was not measured at all.

## Method, limits and what was not measured

One host: Ubuntu 24.04.5, git 2.43.0, CPython 3.12.3, GNU sed 4.9, all runs on 2026-12-20 between 06:13Z and 06:57Z inside the task's scratch directory. One fixture shape: 300 lines, ASCII, CRLF-dominant, one repository, no merge, no large file. The Windows direction is the same primitive with a forced output separator, not an execution on Windows. The fresh-checkout column is blob re-materialisation from `HEAD`, not a literal `git clone`, because the run's workspace rules forbid local clones and hard links. `git add --renormalize`, `core.eol`, `core.safecrlf` enforcement, three-way apply and `patch -l` were not measured, and two of the eight measured arm runs being destructive — the text-mode read/write on the CRLF fixture and the forced-CRLF text write on the LF fixture — is why the claim in this article is about the default write path rather than about most write paths.

One harness finding is worth carrying forward, because it invalidates a whole class of measurement: capturing `git diff` output with `subprocess.run(..., text=True)` decodes the patch with universal newlines, strips the CR bytes out of its context lines, and makes a patch that should fail apply cleanly. The first write-arm pass hit it — it reported `patch_applies: true` for the destructive arm — and that pass is kept verbatim as `run_experiment1_superseded_text_capture.py` and `experiment1_write_arms_superseded_text_capture.json`. Both the patch matrix and the per-arm column in Table 1 were re-run reading bytes, and the mirrored LF fixture shows the same inversion with the direction. If a harness reports `patch_applies: true` on a rewrite, check how the patch was captured before believing it.

The neighbouring failure is worth separating. An agent that meets bytes which do not decode at all gets an exception and a traceback — that is a different article, on [invalid UTF-8 in tool output](/posts/agent-tool-output-invalid-utf8-2026/). Text normalised inside a memory store never touches a file and produces no diff, which is a third case, on [entity splits after Unicode normalisation](/posts/agent-memory-unicode-normalization-entity-split-2026/). What an agent's git configuration leaks into history is the fourth, on [git history leaks](/posts/zcode-glm-coding-agent-git-history-leak-2026/), and the argument for gating commits at all is the fifth, in [commit gate discipline](/posts/procoder-commit-gate-discipline/). In all four the symptom names a different component; here it names the write.

## Evidence files

Fixture builder, arm runner and both repair matrices, as run on 2026-12-20. All files are first-party, contain no credentials and no host paths, and are published so the numbers can be re-derived rather than trusted.

- [METHOD.md](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-write-newline-normalization-2026/METHOD.md) — fixture pattern, arm list, layering order
- [run_experiment1.py](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-write-newline-normalization-2026/run_experiment1.py) — builds both fixtures, runs the six write arms
- [experiment1_write_arms.json](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-write-newline-normalization-2026/experiment1_write_arms.json) — Table 1, per arm, raw
- [run_experiment3.py](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-write-newline-normalization-2026/run_experiment3.py) — the six-layer repair matrix
- [experiment3_repair_matrix.json](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-write-newline-normalization-2026/experiment3_repair_matrix.json) — Table 2, per layer, raw
- [run_experiment4.py](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-write-newline-normalization-2026/run_experiment4.py) — bytes-safe patch applicability
- [experiment4_patch_matrix.json](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-write-newline-normalization-2026/experiment4_patch_matrix.json) — both patches, both trees
- [run_experiment2.py](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-write-newline-normalization-2026/run_experiment2.py) — first repair pass, kept for the restore column
- [experiment2_repair_firstpass_superseded.json](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-write-newline-normalization-2026/experiment2_repair_firstpass_superseded.json) — its raw record, superseded after the ordering error
- [run_experiment1_superseded_text_capture.py](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-write-newline-normalization-2026/run_experiment1_superseded_text_capture.py) — the first write-arm runner, with the text-mode patch capture intact
- [experiment1_write_arms_superseded_text_capture.json](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-write-newline-normalization-2026/experiment1_write_arms_superseded_text_capture.json) — its raw record, the one with the inverted `patch_applies`
- [run_experiment5.py](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-write-newline-normalization-2026/run_experiment5.py) — the reader assertion run against three byte states
- [experiment5_assertion.json](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-write-newline-normalization-2026/experiment5_assertion.json) — equality versus presence-only results

Re-running the scripts requires `git`, CPython 3.12 and GNU sed, plus `TMPDIR` set to a scratch directory; nothing else is fetched.
