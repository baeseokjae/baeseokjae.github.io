# Method: same-second edit versus timestamp-keyed builds

Reproduction recipe for `research/agent-same-second-edit-stale-artifact-2026.json`.
Everything here ran on 2026-12-23T00:21:01Z..00:22:19Z in the assigned `$TMPDIR`
(`/tmp/rockb-ab626b31-unus3i31`), standard library only, no network, no model.

## Files

- `probe.py` - the exact script that produced every cell (rerun it with `python3 probe.py`).
- `probe-results.json` - raw record: environment block plus matrices A (15 cells), B (10), C (18), D (3).
- `probe.out` - console summary of the same run.
- `python_validate_source.txt` - `_validate_timestamp_pyc` and `_validate_hash_pyc` as shipped in
  `/usr/lib/python3.12/importlib/_bootstrap_external.py` on the run host, plus the `PYTHONSAFEPATH` note.
- `measured_at.txt` - server UTC clock reading at the end of the run.

## Environment (recorded once, in `probe-results.json.env`)

CPython 3.12.3 (main, Dec 15 2026) [GCC 13.3.0], GNU Make 4.3, git 2.43.0, rsync 3.2.8,
Linux 7.0.0-1020-oracle aarch64, `$TMPDIR` mount reported as ext2/ext3 with nanosecond mtimes,
`PYTHONDONTWRITEBYTECODE` and `PYTHONPYCACHEPREFIX` unset in the probe children.
Total synthetic data 2.6 MiB (budget: 64 MiB). No hard links, no `cp -al`, no link-dest, no clones;
the working tree was never touched.

## Matrices

- **A - timestamp bytecode.** One 10-byte module (`VALUE = 1` -> `VALUE = 2`). Arms: A1 same-second
  same-size edit (writes synchronised to a fresh second boundary, `int(mtime)` equality asserted in
  every cell); A2 same-size edit after a 1.10 s gap; A3 same-second edit that adds a byte; A4 PEP 552
  `CHECKED_HASH` pyc built with `py_compile.compile(..., invalidation_mode=...)`; A5 the same edit under
  `PYTHONPYCACHEPREFIX`. Each cell records source sha256/size/mtime_s/mtime_ns, pyc sha256 before and
  after, the parsed pyc header (magic, flags, then either mtime_u32+size_u32 or hash8), child stdout and
  exit status. 3 repeats per arm.
- **B - make.** Two-rule Makefile (`out.txt: src.txt` -> `cp`). Arms: build then two edits inside one
  second; `make -B`; equal mtime forced with `touch -r out.txt src.txt` after a content change; `cp -p`
  of an older-dated file over the source. 3 repeats (1 for `-B`).
- **C - preserve-mode restores.** `cp -p`, `rsync -a`, `tar -xp`, `unzip` of a 2020-dated different
  file over a make input and over a bytecode input; then a forced arm (C5) that reinstates the exact
  mtime stamped in the pyc header with different bytes (two variants written in one second). 2 repeats.
- **D - git contrast.** `git init`, commit `VALUE = 1`, same-second same-size edit to `VALUE = 2`,
  then `git status --porcelain`, `git diff --stat`, `git diff -U0`, `git ls-files --debug`. 3 repeats.

## Pitfalls found while building this probe (keep them out of future fixtures)

1. The run host exports `PYTHONSAFEPATH=1`. With it inherited, `python -c "import m"` does not see the
   working directory, every child fails with `ModuleNotFoundError`, no `.pyc` is written, and matrix A
   would have recorded empty cells that look like "nothing happened". Pop `PYTHONSAFEPATH`,
   `PYTHONDONTWRITEBYTECODE` and `PYTHONPYCACHEPREFIX` from the child environment and assert that the
   expected artifact exists before recording a cell.
2. `python -m py_compile --invalidation-mode checked-hash` is rejected on this interpreter
   ("unrecognized arguments"). Use the API, as A4 does.
3. Only `unzip` is installed, not `zip`; the archive arm builds a STORED zip with `zipfile.ZipInfo`
   and an explicit 2020 `date_time`, which is stated in the cell rather than presented as a natural
   restore.
4. `importlib._bootstrap_external` is frozen, so `inspect.getsource` raises `OSError`; read the
   stdlib source file instead.
5. GNU make 4.3 compares nanosecond mtimes: the same-second edit rebuilt on every repeat here.
   Do not reuse the selection's expectation for matrix B without re-measuring on the target filesystem.
