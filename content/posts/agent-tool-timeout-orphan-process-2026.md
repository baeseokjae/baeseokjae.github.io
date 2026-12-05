---
title: "Your Tool Timeout Killed the Shell, Not the Job"
date: 2026-12-04T08:05:00+00:00
description: "A 25-trial Linux fixture: subprocess.run and Node execSync wrappers killed the process they started — a launcher or a shell — but left the tool's own server child holding the port, the retry failed with EADDRINUSE, and a process-group wrapper returned zero survivors."
draft: false
tags:
  - agent tool timeout
  - orphaned processes
  - process group kill
  - subprocess timeout
  - agent harness reliability
  - agent infrastructure debugging
schema: schema-agent-tool-timeout-orphan-process-2026
cover:
  image: /images/agent-tool-timeout-orphan-process-2026-presentation.png
  alt: "Bar chart titled 'What a 1.2 s tool timeout actually killed'. Five wrapper shapes, five trials each: subprocess.run([launcher]) left a live descendant holding the port in 5 of 5 trials, subprocess.run(shell=True) in 5 of 5 and node execSync in 5 of 5, while GNU timeout and a start_new_session plus killpg wrapper left 0 of 5. A footnote records the retry on the same port failing with rc=98 EADDRINUSE while the orphan wrote heartbeat lines 20 to 27."
  caption: "25 trials on one Linux host. Bars are the number of trials, out of five, in which a descendant of the tool command was still alive and still accepting on the declared port 0.8 s after the wrapper returned. Derived from matrix.csv in the evidence directory."
  relative: false
  hidden: false
images:
  - /images/agent-tool-timeout-orphan-process-2026-presentation.png
lastmod: 2026-12-04T08:05:00+00:00
---

An agent harness runs a tool command — a test suite, a dev server, a migration — inside `subprocess.run(..., timeout=1.2)` or Node's `execSync(cmd, {timeout: 1200})`. The deadline fires, the wrapper kills the process it started, and the tool result comes back as a timeout. The agent marks the step failed, releases its lock, and retries. On the retry the port is still bound, the lock file is still held, or the migration writes a second time, and the trace shows a timeout followed by an unrelated error.

The log proves the deadline fired. It does not prove the work stopped. That gap — between "the command I started exited" and "the process tree is gone" — is what this article measures. A fixture with a launcher and a listening child ran under five wrapper shapes a real harness emits, five trials each, 25 trials in total on one Linux host. Three shapes left a live descendant holding the port in every trial. Two left none. The difference is not the timeout value; it is whether the signal is delivered to a process or to a process group.

## What the timeout contract actually promises

Python's `subprocess.run` documents that on timeout "the child process will be killed and waited for" — `subprocess.rst` in CPython 3.12 (https://raw.githubusercontent.com/python/cpython/3.12/Doc/library/subprocess.rst), also published at https://docs.python.org/3/library/subprocess.html. The scope is the direct child. The same page gives the other contract for a `Popen` you own: "The child process is not killed if the timeout expires, so in order to cleanup properly a well-behaved application should kill the child process and finish communication." Node's `child_process` documentation has the same shape: with `timeout` set, the parent "will send the signal identified by the `killSignal` property (the default is `'SIGTERM'`)" to the child process (https://raw.githubusercontent.com/nodejs/node/v24.12.0/doc/api/child_process.md, published at https://nodejs.org/api/child_process.html). None of these documents promises anything about grandchildren.

GNU `timeout` is the exception, and its manual explains why. By default it puts the managed command in a separate background program group, so the signal reaches the group. With `--foreground` it does not create that group, and "any children of command will not be timed out" (https://raw.githubusercontent.com/coreutils/coreutils/v9.4/doc/coreutils.texi, published at https://www.gnu.org/software/coreutils/manual/html_node/timeout-invocation.html). That sentence is the whole problem in one line: group creation is what buys descendant coverage, and a wrapper that signals one PID has not created anything.

So the question for a harness is not "did I set a timeout". It is "is the process I timed out the one that holds the resource".

## Fixture: a launcher that outlives its own timeout

`spawn_tree.py` stands in for a tool command with a tree. The launcher process spawns a `server` child with `subprocess.Popen` — so the server is the launcher's own child — which binds 127.0.0.1 on a freshly allocated port, listens, and appends a heartbeat line every 100 ms; the launcher then waits on the child. That last detail is the point: the child is still the launcher's child, yet killing the launcher's PID does not stop it. The signal reaches only the launcher; the kernel does not forward it to children, and the child keeps its own listening socket. Ports, PIDs and heartbeat files were recorded per trial.

`run_matrix.py` ran the same fixture under five shapes an agent harness actually emits, five trials each, one fresh port per trial:

- `python_list` — `subprocess.run([launcher], timeout=1.2)`
- `python_shell` — `subprocess.run(command_string, shell=True, timeout=1.2)`
- `node_execsync` — Node `child_process.execSync(cmd, {timeout: 1200})`
- `gnu_timeout` — `timeout 1.2s <launcher>`
- `killpg` — `Popen(..., start_new_session=True)`, then SIGTERM to the group, a 0.3 s bounded wait, SIGKILL to the group

After each wrapper returned, the matrix sampled at +0.8 s: `kill(pid, 0)` plus the `/proc/<pid>/stat` state, so a zombie counts as not alive; `connect_ex` against the declared port; and the heartbeat line count at +0.8 s versus +1.3 s, so a socket that lingered without writing would not count as a working process.

| Wrapper shape | Trials | Launcher alive at +0.8 s | Descendant alive | Port accepting | Heartbeat advancing |
| --- | --- | --- | --- | --- | --- |
| `python_list` | 5 | 0 | 5 | 5 | 5 |
| `python_shell` | 5 | 5 | 5 | 5 | 5 |
| `node_execsync` | 5 | 5 | 5 | 5 | 5 |
| `gnu_timeout` | 5 | 0 | 0 | 0 | 0 |
| `killpg` | 5 | 0 | 0 | 0 | 0 |

The split was identical in every trial, not an occasional race. In `python_list` the wrapper killed the launcher and the descendant survived. In `python_shell` and `node_execsync` the wrapper killed the intermediate shell and both the Python launcher and the server child survived, which is why the launcher column reads 5: the process the harness actually started was still running too. The heartbeat kept advancing across the 0.5 s window, 20 lines to 25, so the survivor was not a closed socket waiting to be reaped.

`gnu_timeout` is the negative control that makes the rest meaningful. Same fixture, same 1.2 s deadline, same host: zero survivors in 5 of 5 trials, port closed, heartbeat stopped. If coreutils `timeout` had orphaned here, the fixture or the measurement would be wrong. It did not, which localises the defect to the wrappers that signal a PID instead of a group.

## The retry that inherits the orphan

After a `python_list` timeout left its descendant listening, the same command was launched again on the same port. The retry failed to bind: `OSError: [Errno 98] Address already in use`, return code 98, and it never served. During that failed retry the orphan wrote seven more heartbeat lines, 20 to 27. The first attempt had not stopped; the second could not start; the harness saw two failures and neither of them named the cause.

This probe is one trial on one host, and the collision depends on the retry choosing the same port. A tool that binds a fresh ephemeral port per attempt, or sets `SO_REUSEPORT`, would not reproduce `EADDRINUSE`. A migration, a lock file, or a queue consumer would collide on a different resource with the same logic. What generalises is the ordering, not the error code.

## A wrapper that makes "timed out" mean stopped

`run_tool_with_tree_cleanup.py` closes the gap by never letting the two verdicts diverge. It starts the tool as its own session leader, so the tool is the leader of a process group that includes everything it forks, and `os.killpg` — which sends the signal "to the process group pgid" (https://raw.githubusercontent.com/python/cpython/3.12/Doc/library/os.rst) — then reaches the tree rather than one PID:

```python
proc = subprocess.Popen(argv, start_new_session=True)
try:
    return {"returncode": proc.wait(timeout=timeout), "timed_out": False, "survivors": []}
except subprocess.TimeoutExpired:
    pass
pgid = proc.pid                      # start_new_session makes it the group leader
for sig, budget in ((signal.SIGTERM, grace), (signal.SIGKILL, 1.0)):
    try:
        os.killpg(pgid, sig)         # the group, not one PID
    except ProcessLookupError:
        break
    ...                              # bounded wait, then escalates
survivors = [pid for pid in _group_members(pgid) if _alive(pid)]
return {"returncode": proc.returncode, "timed_out": True, "survivors": survivors}
```

The returned dict carries `survivors`, so a caller cannot read `timed_out: true` without also seeing whether anything outlived the kill. `_group_members` scans `/proc/*/stat` for the group id and `_alive` treats zombies as dead, so a reaped-but-unwaited child does not look like a leak. The caller's obligation is to check that list and the declared port before it retries.

The control run (`test_wrapper.py`, same fixture) returned `{"returncode": -15, "timed_out": true, "survivors": []}`, with the port refusing connections afterwards and the heartbeat frozen at 13 lines. That is one control run, not a production harness test: it shows the wrapper's accounting is consistent on this fixture, not that it is fast or complete under a large tree.

The caveat matters for real tools. A descendant that calls `setsid()` or double-forks leaves the process group, and `killpg` will not reach it. Where a tool may daemonise — package managers, some language servers, anything that "starts a service" — the coverage boundary is a cgroup, a systemd scope, or a child subreaper, not a process group.

## What this measurement does not show

One host: Linux 6.17 on aarch64, Python 3.12.3, Node v24.21.0, GNU coreutils 9.4. The Node documentation was read from the v24.12.0 tag, the same major line as the runtime, not a byte-identical snapshot. The descendant is a synthetic listening server with a heartbeat, not a real test runner or migration; a tool that forks more, or daemonises, has a different tree shape. Five trials per shape show a stable split on this fixture, not a failure rate for any particular harness. Windows and macOS signal semantics — no process groups, `taskkill /T`, Job objects — were not tested and are out of scope. And none of this says a timeout wrapper is the only gap: a killed process whose write already reached the database still needs an idempotency key, which is a different layer.

## A pre-retry check

1. Start tool commands as their own session or process group, and keep the group id. A wrapper that cannot name the group cannot signal it.
2. After a timeout, verify the tree before trusting the result: scan the group for live members, and probe the resource the tool declares (port, lock file, temp dir) rather than the process it launched.
3. Treat "timed out" as "outcome unknown" until both checks pass. The tool result is a report about the launcher, not about the work.
4. If a retry has to run while the old tree might live, give it a different resource and an idempotency key; do not let it inherit the orphan's port. The retry decision itself is covered in [agent-tool-retry-duplicate-side-effects-2026](https://baeseokjae.github.io/posts/agent-tool-retry-duplicate-side-effects-2026/), and the durable-journal ordering that survives a restart is in [agent-crash-restart-step-replay-2026](https://baeseokjae.github.io/posts/agent-crash-restart-step-replay-2026/).
5. Log the survivor list. "Timed out, 0 survivors" and "timed out, 2 survivors, port 54169" are different incidents, and only one of them is safe to retry.

Related measurements on this site: [mcp-stdio-transport-lifecycle-2026](https://baeseokjae.github.io/posts/mcp-stdio-transport-lifecycle-2026/) covers a server that will not exit after stdin closes — the shutdown boundary this piece assumes; [local-agent-turn-time-budget-2026](https://baeseokjae.github.io/posts/local-agent-turn-time-budget-2026/) sets the budget that fires the timeout; [agent-tool-result-truncation-loss-2026](https://baeseokjae.github.io/posts/agent-tool-result-truncation-loss-2026/) is a different silent-loss channel at the same tool boundary.

## Evidence

The fixture, the driver, the 25-row matrix, its JSON record of the retry probe and the cleanup wrapper are published with this article:

- `spawn_tree.py` — https://github.com/baeseokjae/baeseokjae.github.io/blob/main/research/evidence/agent-tool-timeout-orphan-process-2026/spawn_tree.py
- `run_matrix.py` — https://github.com/baeseokjae/baeseokjae.github.io/blob/main/research/evidence/agent-tool-timeout-orphan-process-2026/run_matrix.py
- `matrix.csv` — https://github.com/baeseokjae/baeseokjae.github.io/blob/main/research/evidence/agent-tool-timeout-orphan-process-2026/matrix.csv
- `matrix.json` — https://github.com/baeseokjae/baeseokjae.github.io/blob/main/research/evidence/agent-tool-timeout-orphan-process-2026/matrix.json
- `method.md` — https://github.com/baeseokjae/baeseokjae.github.io/blob/main/research/evidence/agent-tool-timeout-orphan-process-2026/method.md
- `run_tool_with_tree_cleanup.py` — https://github.com/baeseokjae/baeseokjae.github.io/blob/main/research/evidence/agent-tool-timeout-orphan-process-2026/run_tool_with_tree_cleanup.py
- `test_wrapper.py` — https://github.com/baeseokjae/baeseokjae.github.io/blob/main/research/evidence/agent-tool-timeout-orphan-process-2026/test_wrapper.py

The fixture and driver are re-runnable on a CPU-only Linux host with Python 3 and Node installed, with no model and no network; scratch files go in a temporary directory. Measured from the run's own file timestamps, the 25-trial matrix took about 64 s (07:43:23.6 to 07:44:27.7 UTC) and the full set — matrix, retry probe and wrapper control — about 119 s (07:43:26.0 to 07:45:24.7 UTC) on 2026-12-04. The per-trial PID and heartbeat files under `runs/` were a private local author check and are not offered as downloads; `matrix.csv` and `matrix.json` above are the published source for every count in the table.
