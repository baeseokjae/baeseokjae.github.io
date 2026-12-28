# Method — buffered stdout and the log of a killed stage (2026-12-18)

Fixture and harness are in this directory (`child.py`, `run_matrix.py`) and were run
from the run's own `$TMPDIR`. Standard library only; no model, no network, CPU only;
total scratch well under 1 MB, of which the evidence bundle is ~120 KB.

## Question measured

When a child process writes progress lines to stdout and the harness kills it mid-run,
how many of those lines does the harness actually recover, and does the answer change
with the flush configuration of the writer?

## Fixture

`child.py` emits `PROGRESS NNNN stage=parse item=alphaNNN` lines, one per loop
iteration, `TOTAL` lines plus a final `PROGRESS 9999` terminator. Variants:

- `print` to stdout (default `sys.stdout`)
- `print` after `sys.stdout.reconfigure(line_buffering=True)`
- `logging.StreamHandler(sys.stderr)`, default formatter
- `logging.FileHandler(path, mode="w")`

After each emitted line the child writes one byte to a dedicated control pipe
(`os.write`, a raw syscall, not buffered by the Python layer). The parent uses that
control pipe — never the measured stdout stream — to count progress, so the kill
point does not depend on the arm under test. This deviates from the original plan's
"kill at a fixed progress index read from the pipe": with a block-buffered writer the
stdout pipe carries nothing at the kill point, so killing on stdout progress would
have made the measurement circular.

## Kill point

The parent issues the signal when it has read N ticks from the control pipe, i.e.
after the child has produced N lines. Two indices are used: 40 (early, buffer not
yet full) and 250 (past one 8 KiB buffer of output). N is fixed; wall clock is not
used to decide the kill. `SLEEP=0.003` between lines only bounds how quickly the
parent can react; it is not part of the mechanism under test, and the clean-exit
control (below) shows timing is not what produces the difference.

## Arms

Each cell was run 3 times with the same index, same seed (`PYTHONHASHSEED=0`), same
interpreter. Cells:

A default print → pipe, SIGKILL at 40 and at 250
B `python -u`, SIGKILL at 40 and 250
C `PYTHONUNBUFFERED=1`, SIGKILL at 40
D `sys.stdout.reconfigure(line_buffering=True)`, SIGKILL at 40
E `logging.StreamHandler(stderr)`, SIGKILL at 40 and 250
F `logging.FileHandler(file)`, SIGKILL at 40 and 250
G default print, stdout redirected to a regular file, SIGKILL at 40
H1 SIGTERM, default disposition, at 40
H2 SIGTERM with a handler that flushes stdout/stderr/handlers then `os._exit(143)`, at 40
I arm A with the stdout pipe resized to 8 KiB and to 64 KiB via `fcntl(F_SETPIPE_SZ)`
  (constant 1031), at 40 and 250, read end draining continuously
J clean exit (no signal), arms A, B, F

## What each run records

bytes recovered, newline count, complete `PROGRESS` lines recovered, first and last
progress index recovered, exit code / terminating signal, monotonic time of the kill,
and whether the child had already finished. Raw records: `matrix.json` (all 60 runs)
and `raw_runs.jsonl` (one JSON object per run, in execution order).

## Deliberate limits

- One writer, one reader, one pipe, no other traffic; the reader drains continuously
  and never stops reading.
- Text mode lines of ~40 bytes; the recovery bound is expressed as bytes against the
  interpreter's 8192-byte buffer, not as a number of lines a reader can reuse for a
  different line length.
- Linux/aarch64, CPython 3.12.3 from the run's virtualenv; `-u`, `PYTHONUNBUFFERED`
  and `reconfigure` semantics are documented for CPython but other runtimes differ.
- The pipe-capacity arm measured no effect while the reader keeps draining, so the
  article drops that section rather than asserting a pipe-size story it did not
  observe. Pipe capacity still matters when a reader stops draining (a full pipe),
  which is a different failure and is not measured here.
- No real workload, no real agent, no timing benchmark: this is a mechanism
  measurement, not a performance result.

## Reproduce

    cd <this directory>
    python3 run_matrix.py --reps 3 --total 300 --out out/matrix.json --logdir logs

Requires a POSIX host with `fcntl.F_SETPIPE_SZ` and `os.pipe`; the pipe-resize cells
will fail on platforms without it (the rest of the matrix is independent).
