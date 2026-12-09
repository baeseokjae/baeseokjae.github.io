# Evidence: agent-tool-file-descriptor-exhaustion-2026

First-party files for the article *Too Many Open Files: The Descriptor Leak That Ends
a Long Agent Session*. Everything here was produced on one Linux aarch64 host with
CPython 3.12; no network call, no vendor system and no agent harness is involved.

## Files

| File | What it is |
|---|---|
| `local/probe_fd.py` | The probe. Four spawn shapes x limits 64/256/1024, 3 trials per cell, each cell run in a forked child with `RLIMIT_NOFILE` lowered there. Takes one argument: the output path. |
| `local/probe.json` | The 18 cells: base descriptor count, count with the registry, count after `gc.collect()`, count after dropping the registry, first failure call and errno, whether a single `open()` still worked afterwards. |
| `local/probe-repro.json` | A second run of the same probe in another CPython build (3.12.13). |
| `local/repro-check.json` | Field-by-field comparison of the two runs; `identical_cells: true`. |
| `close_tool_process.py` | `close_tool_process()` and `BoundedRegistry`: close stdin/stdout/stderr, reap with a timeout, cap retained handles. |
| `test_fd_baseline.py` | 50-call regression test. Asserts the descriptor count returns to the process baseline, includes a retained-PIPE control that must leak 3 per call, and shows that `gc.collect()` does not help while the handles are referenced. |
| `test_result.json` | The test's record for the run cited in the article. |
| `method.md` | Research-stage method notes and the r1 correction of the remote-source timestamps. Kept as the research record, not re-edited. |

## How the numbers are produced

`len(os.listdir('/proc/self/fd'))` is read before and after every call, so each row is
an observed count, not a model. Limits are set inside a forked child
(`resource.setrlimit(RLIMIT_NOFILE, (limit, limit))`), so no container or host limit is
exhausted. Children are `/usr/bin/true`. The three-trial spread was zero in every cell.

## Reproduce

```
python3 local/probe_fd.py "$TMPDIR/probe.json"     # 18 cells, about 3 s
python3 test_fd_baseline.py --calls 50 --out "$TMPDIR/test_result.json"
```

## Boundaries

One host, one Python build per run, synthetic children, 3 trials per cell, 60 to 200
calls per trial. The limit-1024 cell did not reach failure, so its crossing point in the
article is a linear extrapolation. The retry-amplification loop and the log-file-per-call
leak are discussed as reasoning, not measured here. macOS and Windows were not tested.
