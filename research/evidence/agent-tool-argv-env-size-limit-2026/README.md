# Method: agent-tool-argv-env-size-limit-2026

Fixture: `fixture.py` (parent) + `child.py` (probe). Stdlib only, no network, no model.
Run in the task-scoped scratch directory; published files are the verbatim run artifacts.

Host at measurement time (`environment.json`, captured 2026-12-17T20:04:47Z):

- Linux 7.0.0-1020-oracle, aarch64 (arm64), glibc 2.39, Python 3.12.3 (`/usr/bin/python3`)
- `SC_PAGESIZE` = 4096 -> `MAX_ARG_STRLEN` = 32 * 4096 = 131072 bytes
- soft `RLIMIT_STACK` = 8388608 (8 MiB), hard = unlimited
- `getconf ARG_MAX` = 2097152 (2 MiB)
- `/bin/sh` -> `/usr/bin/dash`

Arms:

| Arm | What it does |
| --- | --- |
| A | one argument, 1 KiB .. 256 KiB in 16 steps; records exec outcome, errno and the byte count the child actually read |
| B | the same payload as a single environment value (`ROCKB_PAYLOAD`) |
| C | many 4096-byte arguments; coarse probe then bisection on the argument count |
| D | four wrapper shapes at 160 KiB: list argv, `shell=True` with the prompt interpolated, prompt on stdin, prompt in a temp file |
| E | a wrapper that truncates the prompt to 4 KiB before exec |

Command used for each run (from the scratch directory):

    python3 fixture.py

Each run writes `results.jsonl`, `run.log` and `environment.json`. Run 1 is published as
`results.jsonl` / `run.log`; run 2 is `results.run2.jsonl` / `run2.log`, kept to show the
boundary values reproduce. `precision.jsonl` is a separate argv-only probe at 130000, 131000, 131040,
131064, 131071 and 131072 bytes to pin the per-string boundary exactly.

`env_precision.py` (run as `python3 env_precision.py`, under one second) pins the
env-side boundary with the same child, because the graded arm B steps 4096 bytes at a
time and never lands on the edge. It writes `env_precision.jsonl`: value sizes
131050..131060 under `ROCKB_PAYLOAD` (13-byte name), 131067..131071 under `X`
(1-byte name), and the argv control at 131070..131072. Each row also records the
`accounting_ceiling` it expects from `131072 - len(NAME) - 2`, so a mismatch between
the prediction and the observed accept/refuse boundary would be visible rather than
silent. `env_precision.log` is the `/usr/bin/time -p` transcript of that run.

`child.py` takes an optional third argument naming the environment variable to read
(default `ROCKB_PAYLOAD`), which is how the same child measures both names; the default
path is what `fixture.py` uses, so runs 1 and 2 are unaffected.

Nothing was inferred: the child reports its own received byte length, so truncation would be
visible as a smaller `child_received_bytes` with `exec: ok`.

## Observed (both runs identical on every boundary)

- 126976-byte string: accepted on argv and envp. 131072-byte string: `OSError` errno 7
  ("Argument list too long") on both. Argument precision probe: 131071 accepted,
  131072 refused.
- Env value, 13-byte name `ROCKB_PAYLOAD`: 131057 bytes accepted (child reported all
  131057), 131058 refused with errno 7. Same value under the 1-byte name `X`: 131069
  accepted, 131070 refused. The boundary is `131072 - len(NAME) - 2`, so the env value
  ceiling is lower than the argv ceiling by the name length plus two bytes.
- Many 4096-byte args: 506 args (2072576 bytes of string data) accepted, 507 refused, with
  `getconf ARG_MAX` = 2097152 in force.
- At 160 KiB: list argv and `shell=True` both raise errno 7 in the parent (naming
  `/usr/bin/python3` and `/bin/sh` respectively); stdin and temp-file arms deliver all
  163840 bytes.
- Self-truncating wrapper: exec succeeds, child receives 4096 of 163840 bytes, 159744 lost,
  exit status 0, empty stderr.

## Scope limits

- One host, one kernel build, one architecture (arm64, 4 KiB pages). The per-string and
  total ceilings are kernel constants and should transfer, but the pointer/alignment overhead
  that puts the practical total below `getconf ARG_MAX` is host-specific.
- No model was invoked; Arm E measures the byte loss and the absent error, not a change in
  model output.
- `shell=True` on this host failed before any shell ran, because Python's own exec of
  `/bin/sh` was refused. Other shells that build their own exec of the payload (for example
  when the prompt is passed to a command that reads it from its own argv) would fail one
  process later.
