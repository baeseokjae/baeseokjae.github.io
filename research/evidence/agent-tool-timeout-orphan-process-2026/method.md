# Method: timeout kill-coverage matrix

Run: 2026-12-04, RockB research stage, slug `agent-tool-timeout-orphan-process-2026`.
All measurements below were produced on this host by the scripts in this directory.
Nothing here is model output; the scripts make no network calls and load no model.

## Environment

- Linux 6.17.0-1019-oracle, aarch64, Ubuntu userland
- Python 3.12.3 (`python3 --version`), Node v24.21.0 (`node -v`)
- GNU coreutils 9.4 (`timeout --version`), GNU bash 5.2.21
- CPU only, no network, no GPU

## Fixture

`spawn_tree.py` is a stand-in for a tool command with a process tree. The
launcher process spawns a `server` child that binds 127.0.0.1:<port>, listens,
and appends one heartbeat line every 100 ms; the launcher then waits on the
child, so killing the launcher does not stop the child. The launcher records
`pids.json` (`launcher`, `child`, `port`) so the harness can measure both
processes by PID. The port is freshly allocated per trial.

This shape is deliberate: a real tool call (test worker, dev server, migration)
is usually a launcher plus descendants, and what holds a resource is a
descendant, not the process the harness started.

## Wrapper shapes

`run_matrix.py` runs the same fixture under five shapes an agent harness
actually emits, five trials each (25 trials total, one fresh port per trial):

1. `python_list` - `subprocess.run([launcher], timeout=1.2)`
2. `python_shell` - `subprocess.run(command_string, shell=True, timeout=1.2)`
3. `node_execsync` - Node `child_process.execSync(cmd, {timeout: 1200})`
4. `gnu_timeout` - `timeout 1.2s <launcher>`
5. `killpg` - `Popen(..., start_new_session=True)`, then SIGTERM to the group,
   0.3 s bounded wait, SIGKILL to the group

After each wrapper returns, the matrix samples at +0.8 s:

- `launcher_alive` / `descendant_alive`: `kill(pid, 0)` plus `/proc/<pid>/stat`
  state, so a zombie counts as not alive
- `port_accepting`: `connect_ex("127.0.0.1", port) == 0`
- `heartbeat_advancing`: heartbeat line count at +0.8 s versus +1.3 s (0.5 s delta)

Survivors are killed by PID after each trial (and the run directory is swept
out of `/proc/*/cmdline`) so trials cannot contaminate each other.

## Retry probe

After a fresh `python_list` timeout leaves its descendant listening, the same
command is launched again on the same port. The retry's bind error is recorded,
and the orphan's heartbeat line count is sampled before and 0.6 s after the
retry starts.

## Result (25 trials, 2026-12-04)

| shape | trials | descendant survived | port held | heartbeat advanced |
|---|---|---|---|---|
| python_list | 5 | 5 | 5 | 5 |
| python_shell | 5 | 5 | 5 | 5 |
| node_execsync | 5 | 5 | 5 | 5 |
| gnu_timeout | 5 | 0 | 0 | 0 |
| killpg | 5 | 0 | 0 | 0 |

`launcher_alive` at +0.8 s: false for `python_list` (killed by the wrapper),
true for `python_shell` and `node_execsync` (the wrapper killed the shell, not
the Python launcher).

Retry probe: retry returned `rc=98` with
`OSError: [Errno 98] Address already in use`; the orphan kept writing
(20 -> 27 heartbeat lines across the retry). No retry ever bound the port.

## Control that fails the experiment

`gnu_timeout` is the built-in negative control: coreutils `timeout` runs the
child in its own program group and signals the group, so it leaves zero
survivors. If it ever orphaned in this fixture, the fixture or the measurement
would be wrong. It did not.

## Cleanup wrapper and its control

`run_tool_with_tree_cleanup.py` implements the fix the article describes:
start the tool with `start_new_session=True`, SIGTERM the group, wait a bounded
grace, SIGKILL the group, then report survivors by scanning `/proc` for the
group id. `test_wrapper.py` runs the same fixture under it and asserts the tree
is gone, the port free (connect fails) and the heartbeat stopped.

Observed (`wrapper-test.log`): `{"returncode": -15, "timed_out": true,
"survivors": []}`, `port_accepting_after: false`, heartbeat lines `[13, 13]`,
`PASS`.

## Limits

- One host, one Python/Node pair, one synthetic descendant. A real test runner
  or migration can fork more, or daemonize with `setsid()`; a daemonized child
  leaves the process group and is NOT covered by `killpg` (use a cgroup,
  systemd scope, or subreaper there). The article must say this.
- Ports come from the ephemeral range; the retry probe is one trial, not five.
- Windows and macOS signal behaviour is out of scope and was not tested.
- 5 trials per shape show the split is stable here, not a rate estimate for
  any particular harness.

## Files

- `spawn_tree.py` - fixture launcher + server child
- `run_matrix.py` - 5 shapes x 5 trials + retry probe -> `matrix.csv`, `matrix.json`, `run.log`
- `runs/<shape>/t<n>/` - per-trial `pids.json`, `heartbeat.log`
- `runs/retry_probe/` - orphan run plus `retry/bind-error.txt`
- `run_tool_with_tree_cleanup.py`, `test_wrapper.py`, `wrapper-test.log` - fix + control
- `sources/` - raw primary documents fetched for the brief
- `raw-records-manifest.json` - file, byte count and SHA256 for every artifact here
