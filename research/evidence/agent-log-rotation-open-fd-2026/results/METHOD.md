# Method — agent-log-rotation-open-fd-2026

Original first-party fixture, run 2026-12-15T10:04:15Z..10:05:10Z (54.92 s wall clock) on
aarch64, kernel 7.0.0-1020-oracle, Python 3.12.3 (CPython), no network. The filesystem type
of the run directory was not captured in the run metadata (`meta.fs` is null in
`rotation-results.json`); the working directory was the run's own scratch directory under
`/tmp` on that host. Sparse-file support is evidenced by the recorded `st_blocks` of the
non-append arm (40 blocks allocated in all ten trials for path files of 33,836-33,859 bytes,
against 72 blocks for the 33,836-33,855-byte control files), not by a filesystem name.

## What it measures

A long-lived writer emits numbered JSONL lines to `agent.log` roughly every 2 ms. After line
200 the harness performs one rotation; the writer keeps its handle; the harness stops after
line 400 and reconstructs which sequence numbers survive in which file (`.log` vs `.log.1`).

Modes, 10 trials each, 60 trials total:

| mode | writer | rotation |
|------|--------|----------|
| R  | `os.write` on `O_WRONLY\|O_CREAT\|O_APPEND` | rename to `.1`, then create an empty file at the path (logrotate `create` semantics) |
| F  | `logging.FileHandler` (mode `a`) | same as R |
| W  | `logging.handlers.WatchedFileHandler` (mode `a`) | same as R |
| C  | `os.write` on `O_APPEND` | `shutil.copyfile` to `.1`, 20 ms sleep, `os.truncate(path, 0)` (logrotate `copytruncate` semantics) |
| CA | `os.write` on a descriptor opened **without** `O_APPEND` (fd keeps an offset) | same as C |
| N  | `os.write` on `O_APPEND` | none (control) |

Per trial the fixture records: lines readable at the path, lines in the rotated file,
post-rotation lines in each, missing and duplicated sequence numbers, bytes and inode of both
files, `st_blocks`, NUL byte count at the path, the writer fd's device/inode/size at rotation
and at the end, whether the fd inode survived the rename, lines written inside the
copy→truncate gap, and measured writer throughput.

## Reproduce

```
TMPDIR=/tmp/<scratch> python3 rotation_fixture.py "$TMPDIR"
# writes $TMPDIR/rotation-results.json and $TMPDIR/rotation-trials.csv
```

The script is deterministic in structure (fixed line counts and gap), not in wall-clock
timing: the exact number of lines inside the 20 ms gap varies (9–10 observed).

## What this fixture is NOT

- It does **not** invoke `logrotate(8)`. The `create` and `copytruncate` file operations are
  reproduced directly with `os.rename`/`touch` and `copyfile`/`truncate`. logrotate's state
  file, `postrotate` scripts, `delaycompress`, and `compress` are out of scope.
- Compression was not exercised, so the "logrotate compresses the rotated file while the
  writer keeps appending to it" case is documented as a consequence of the mechanism, not
  measured here.
- One host, one filesystem, one writer thread per trial. No NFS, no container overlay, no
  multi-process writers, no fsync policy variation.
- The fd-inode comparison uses `os.fstat` on the writer's own descriptor, so it proves where
  the bytes went, not what a monitoring agent would see without that descriptor.

## Files

- `scripts/rotation_fixture.py` — the fixture (stdlib only)
- `results/rotation-results.json` — meta, all 60 per-trial rows, per-mode summary
- `results/rotation-trials.csv` — the 60 rows in flat form
- `results/verification.json` — per-failure-condition pass counts derived from the rows
