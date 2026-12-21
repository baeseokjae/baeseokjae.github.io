# Method - agent-write-newline-normalization-2026

Reproducible record for every number used in the brief. Raw run outputs are the
`experiment*.json` files in this directory; the scripts that produced them are
`run_experiment*.py`. The first runs happened on 2026-12-20 at 06:13Z-06:15Z and
the two corrected runs at 06:54Z, all inside the task's assigned TMPDIR.

Two records are kept deliberately superseded, names included, because each one
documents a measurement error that the article describes:

- `run_experiment1_superseded_text_capture.py` /
  `experiment1_write_arms_superseded_text_capture.json` - the first write-arm
  pass. Its `patch_applies` column is inverted (true for the destructive arm,
  false for the five preserving arms) because the patch was captured with
  `subprocess.run(..., text=True)`. Superseded by the bytes-safe runner; every
  other field in that record is identical to the corrected one.
- `run_experiment2.py` / `experiment2_repair_firstpass_superseded.json` - the
  first repair pass, whose commit-after-restore ordering made its later columns
  meaningless. Only its checkout-restore column is used in the article.

## Environment (stated on every table in the article)

- Ubuntu 24.04.5 LTS, Linux x86_64
- git 2.43.0
- CPython 3.12.3
- GNU sed 4.9

## Fixture

One repository. One file, `src/records.txt`. 300 lines, each line unique and
countable, generated from a fixed pattern:

    {line_no:04d}|{tag}|record-value-{line_no * 7 % 9973:04d}

Dominant terminator CRLF. Committed in a fresh `git init` repository with local
`user.email` / `user.name`, one commit, no other files. Baseline: 8,700 bytes,
300 CRLF, 0 bare LF.

Every arm starts from an independent copy of that commit (`shutil.copytree`,
never a hard link, never a local `git clone`) and is then reset with
`git checkout -f -- .`.

## Arms (experiment1_write_arms.json)

Each rewrites line 200 (`0200|edit|record-value-EDITED`, two bytes longer than
the original line) through a different primitive:

1. `text_rw_default` - `open(p, 'r')` / `open(p, 'w')`, newline unset
2. `binary_replace` - read bytes, replace the line's bytes, write bytes
3. `tempfile_os_replace` - same, written to a temp path then `os.replace`
4. `gnu_sed_i` - `sed -i 's/<old>/<new>/'`
5. `text_append` - text-mode append of one new line
6. `newline_empty_rw` - `open(..., newline='')` read and write

Recorded per arm: byte length, CRLF count, LF count, bare-LF-terminated lines,
CR-not-followed-by-LF, `git diff --numstat`, `git diff --stat`, both again under
`--ignore-cr-at-eol`, `git ls-files --eol`, the size of the pre-edit patch and
whether it still applies (`patch_applies`, `patch_apply_rc`,
`patch_apply_stderr`). The patch is a 385-byte one-line diff at line 150 of the
original CRLF file, generated with `git diff` captured as bytes and tested with
`git apply --check`.

The three repo-level arms in the same record add `status_after_write`,
`status_after_commit`, `after_commit_diff`, `commit_diff_numstat` and
`commit_diff_ignore_cr_numstat`; the commit diff is measured as
`git diff --numstat HEAD^ HEAD` and `git diff --ignore-cr-at-eol --numstat
HEAD^ HEAD`.

A second fixture with LF dominant (8,400 bytes, 300 LF) runs the same primitive
plus a write path forced to CRLF with `newline='\r\n'`, with a 377-byte LF patch
generated the same way.

## Repair matrix (experiment3_repair_matrix.json)

Clean ordering, one arm per layer:

1. build the CRLF fixture and commit it (blob holds CRLF)
2. apply the layer: `core.autocrlf=true`, `core.autocrlf=input`,
   `.gitattributes` with `*.txt text=auto`, `*.txt text eol=crlf`, or `*.txt -text`
3. record `ls_files_eol_before`, then apply the destructive text-mode write and
   record bytes and diff
4. `git add -A`, record the staged numstat, commit, read the stored blob with
   `git cat-file -p HEAD:src/records.txt`
5. delete the worktree file, `git checkout -f HEAD -- src/records.txt`, and
   measure what a fresh working copy would receive

Step 5 is a simulation, not a literal `git clone`: the task's workspace rules
forbid local clones and hard links. It is equivalent for index/blob/filter
semantics, but there is no transport and no second repository.

## Patch matrix (experiment4_patch_matrix.json)

Two patches, both unified diffs generated with `git diff`:

- a one-line change at line 150 generated on the clean CRLF tree (385 bytes)
- the same one-line change generated after the tree was rewritten to LF
  (17,847 bytes, because every line differs)

Each is tested with `git apply --check` and `patch -p1 --dry-run --force`
against both a clean CRLF tree and a rewritten LF worktree.

## Assertion check (experiment5_assertion.json)

`run_experiment5.py` rebuilds the CRLF fixture and applies the reader-facing
check to three byte states: a bytes-preserving one-line replacement, the
text-mode read/write, and a synthetic file with half its terminators flipped
(300 CRLF -> 150 CRLF plus 150 bare LF). It records the verdict of
`after["crlf"] == before["crlf"]` and of the weaker
`(before["crlf"] > 0) == (after["crlf"] > 0)` for each state.

## Harness pitfall found in this run

`subprocess.run(..., text=True)` decodes `git diff` output with universal
newlines, which strips the CR bytes out of the patch. A patch captured that way
applies cleanly to a rewritten file and produces a false negative. It inverted
the per-arm column in the first write-arm pass. Both that pass and the patch
matrix were re-run reading bytes (`capture_output=True`, no text mode). Any
future measurement of patch applicability must do the same.

## Known limits

- One host. The Windows direction is the same primitive with
  `newline='\r\n'`, not an execution on Windows.
- One file shape: 300 lines, ASCII, CRLF dominant, no merge, no mixed file
  except the append arm.
- `git add --renormalize`, `core.eol`, `core.safecrlf` enforcement, three-way
  apply and `patch -l` were not measured.
- 2 of 7 arms are destructive. The article claims the default path rewrites the
  file in both directions; it does not claim a majority of write paths do.
