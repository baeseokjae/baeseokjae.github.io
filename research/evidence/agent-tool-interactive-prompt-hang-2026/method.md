# Method — interactive prompt hang matrix

Slug: `agent-tool-interactive-prompt-hang-2026`
Run: 2026-12-19, Paperclip job `05115cef-f240-430b-a6f4-3ff1121b0cbd`, research stage r0.

## Environment (recorded, not assumed)

- Host: `Linux a1-instance 7.0.0-1020-oracle #24~24.04.1-Ubuntu SMP PREEMPT Wed Dec  2 18:47:33 UTC 2026 aarch64`
- Python: 3.12.13 (`/home/ubuntu/blog-automation/.venv/bin/python`); system python3 3.12.3
- Driver's own stdin: `/dev/null` (`readlink -f /proc/self/fd/0` → `/dev/null`; `tty` → `not a tty`)
- `/dev/tty`: `crw-rw-rw- 1 root root 5, 0` — present on the filesystem even though the driver has no controlling terminal
- No network, no credentials, no model, no GPU. All files in the assigned `$TMPDIR`. Total evidence dir: 96 KiB (limit 64 MiB).

## Fixture

`child.py` — three input-consuming modes:

| mode | command | what it does |
| --- | --- | --- |
| `stdin` | `python child.py stdin` | one `sys.stdin.readline()`, prints `STDIN_EOF_BYTES=<n>` |
| `bashread` | `/bin/bash -c 'read -r line; echo "READ_OK:$line"'` | bash builtin `read` on fd 0 |
| `devtty` | `python child.py devtty` | `os.open("/dev/tty", O_RDWR)`, write `Password: `, one `read` |

`driver.py` — five stdin shapes, the ones harnesses actually emit:

| shape | fd 0 | controlling terminal | real analogue |
| --- | --- | --- | --- |
| S1 `inherited` | driver's own stdin (`/dev/null` here) | no | `Popen(cmd)` with no stdin argument, parent started from cron/systemd/no-tty CI |
| S2 `held_pipe` | read end of a pipe the driver keeps open and never writes | no | a supervisor that creates a pipe for the child and writes only on demand |
| S3 `devnull` | `/dev/null` | no | `stdin=subprocess.DEVNULL`, the common non-interactive default |
| S4 `tty_devnull` | `/dev/null` | **yes** (`setsid()` + `TIOCSCTTY` on a pty slave) | a pty-based runner (`script(1)`, container `-t`, tmux, `pexpect`) that still redirects fd 0 |
| S5 `tty_terminal` | pty slave | **yes** | the same pty runner with fd 0 left on the terminal |

Budget 2.0 s per trial, 5 trials per cell, 15 cells, 75 trials. Per trial the driver records elapsed seconds, exit code or `still_running_at_budget`, stdout and stderr byte counts, whether its own timeout fired, the child's `/proc/<pid>/state` and `/proc/<pid>/wchan` sampled while it is still alive, and the bytes captured from the pty master (saved per trial as `pty_<cell>_<trial>.bin`).

Supplementary shape S6 (`supplement_pipe_stdin.py`): `subprocess.run(cmd, stdin=subprocess.PIPE)`, 3 trials per mode — tests whether the stdlib's own PIPE is a hang shape.

## Result summary (75 + 9 trials, all completed)

| shape | stdin | bashread | devtty |
| --- | --- | --- | --- |
| S1 inherited | success, 18 B out | success, 9 B out | rc 6, `errno=6 ENXIO` |
| S2 held_pipe | **blocked 2.004 s**, 0 B / 0 B, `S anon_pipe_read` | **blocked 2.005 s**, same | rc 6, `ENXIO` |
| S3 devnull | success, 18 B out | success, 9 B out | rc 6, `ENXIO` |
| S4 tty_devnull | success, 18 B out | success, 9 B out | **blocked 2.008 s**, pty captured `"Password: "` |
| S5 tty_terminal | **blocked 2.012 s** | **blocked 2.011 s** | **blocked 2.005 s**, pty captured `"Password: "` |
| S6 run(stdin=PIPE) | success (EOF) | success (EOF) | rc 6, `ENXIO` |

Totals: 30 blocked, 30 rc 0, 15 rc 6. Blocked elapsed 2.002–2.016 s (the budget); completed arms 0.004–0.120 s. wchan while blocked: `anon_pipe_read` (S2) and `wait_woken` (S4/S5, pty).

The "success" arms are the empty-success cell: rc 0, no diagnostic, and 9–18 bytes of output that only the fixture's own instrumentation produced. A real command in that shape returns rc 0 and nothing else.

## Deviations from the plan

- Plan said `subprocess.run` closes a PIPE it was given; measured as S6 instead of asserted (9 trials).
- The plan's expected "shape 5 behaves like shape 2 but with a prompt" held for `devtty` and `bashread` but the prompt only appears on the pty for `devtty`; `stdin`/`bashread` blocked with zero bytes anywhere — that is a *worse* outcome than the plan expected and is recorded as such.
- One host, one kernel, one stdlib. The `/dev/tty` arms exercise the controlling terminal, not any particular credential helper.

## Reproduce

```
cd <evidence dir>
python driver.py            # writes matrix.csv, probe.json, pty_*.bin into ./evidence
python supplement_pipe_stdin.py   # writes evidence/pipe_stdin_supplement.json
```

Both scripts are stdlib-only and take about 62 s and 0.2 s respectively.
