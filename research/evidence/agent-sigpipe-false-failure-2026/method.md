# Method: agent-sigpipe-false-failure-2026

Everything ran inside the run's $TMPDIR (/tmp/rockb-eee8b26f-ts4klf4b). No network, no model call,
no root. The working tree was never copied or hard-linked; only the evidence directory in the
assigned tree was written.

## Fixture
- `gen_fixture.py`: 48 text files of 512 KiB each (25,167,504 bytes total) under `$TMPDIR/grep_tree`,
  every line containing the token ROCKBTOKEN, so `grep -r ROCKBTOKEN` has more output than the
  pipe buffer and is still writing when the consumer exits.
  Deviation: the plan named a 200 MB tree; 24 MiB was used to stay inside the 64 MiB fixture cap
  in `research_limits`. The arm still produces 141, so the arm's purpose (producer still alive at
  consumer exit) holds at this size.
- `py_producer.py`: deterministic producer, prints N lines, last line `SENTINEL-END`.
  Optional side effects: append one line to a side file every K lines, and/or make a real
  `git commit` in a throwaway repository every M lines (stand-in for "the step already committed").

## Cell harness
One generated bash script per cell (`runs3.py`), no `eval`, so `${PIPESTATUS[@]}` survives:

    #!/bin/bash
    if [ "$1" = 1 ]; then set -o pipefail; fi
    exec 3>&1
    exec > OUT 2> ERR
    PRODUCER | CONSUMER
    printf 'rc=%s st=%s\n' "$?" "${PIPESTATUS[*]}" >&3

`exec > OUT 2> ERR` redirects the whole pipeline, so the producer's stderr (the Python traceback)
is captured too. An earlier version attached the redirects to the consumer only and silently
dropped producer stderr; those runs were discarded, and every number in this directory comes from
the corrected harness (`cells.json`, `repeats.json`, `tee_arm.json`, `retry_arm.json`, all written
2026-12-22 between 12:19Z and 12:21Z).

Producers: `seq 1 2000000`, `yes rockb-payload-line`, `python3 py_producer.py 2000000`,
`grep -r ROCKBTOKEN $TMPDIR/grep_tree`, and the side-effect producer.
Consumers: `head -n 1`, `head -n 40`, `grep -q -m1 <first-line token of that producer>`, `wc -l`.
`yes | wc -l` was excluded because the producer is unbounded and the consumer never returns.
Recorded per cell: reported pipeline status, full PIPESTATUS array (per-element wait statuses),
consumer output bytes/lines, whether the captured output ends on a line boundary, whether it
contains the producer's sentinel, stderr bytes, and whether stderr contains a traceback /
BrokenPipeError.

## Repeats
`repeats.json`: 3 runs each of the 8 interpreter cells (python and sidecar producers x head -n 1 /
head -n 40 x pipefail off/on), because the interpreter's exit code is not stable across runs.

## tee arm
`p | tee step.log | head -n 1` with the log inside $TMPDIR: does the captured artifact end mid-line,
and what does the pipeline report? Whole-pipeline stderr redirect; PIPESTATUS kept 3-wide.

## Retry arm
`retry_arm.json`: naive policy "retry while rc != 0, up to 3 attempts" over
`producer | head -n 40`. Two producer shapes: a bash loop that appends to a side file every 500
lines, and the Python producer that appends a side line AND makes a git commit every 500 lines in
a throwaway `git init` repository. Counters are read after each attempt (`wc -l` of the side file,
`git rev-list --count HEAD` minus the initial commit).

## Reproduce
The per-cell harness scripts (`gen_fixture.py`, `runs3.py`) were not retained: they were written in
this run's $TMPDIR and never copied into the tree, so the full matrix cannot be re-run from what is
published here. `repro_core.sh` is the only runnable artifact in this directory; it reproduces the
two headline numbers of the first table and the Python traceback, and nothing else. The record of the
matrix is the four JSON files (`cells.json`, `repeats.json`, `tee_arm.json`, `retry_arm.json`), each of
which stores the exact producer and consumer command string, the pipefail setting, the reported
status, the full PIPESTATUS array and the per-run observations for its cell.
