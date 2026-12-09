---
title: "Too Many Open Files: The Descriptor Leak That Ends a Long Agent Session"
date: 2026-12-07T12:00:00+00:00
description: "A forked-child probe on one Linux host: a retained three-PIPE Popen leaks 3 descriptors per call, the 19th call fails with Errno 24 at limit 64 and the 83rd at 256, gc.collect() changes nothing while the registry holds the handle, and a close/join helper plus a 50-call baseline test bounds it."
draft: false
tags:
  - agent tool file descriptors
  - EMFILE errno 24
  - subprocess pipe leak
  - agent harness reliability
  - ulimit nofile
  - agent infrastructure debugging
schema: schema-agent-tool-file-descriptor-exhaustion-2026
cover:
  image: /images/agent-tool-file-descriptor-exhaustion-2026-presentation.png
  alt: "Chart titled 'Too Many Open Files: The Descriptor Leak That Ends a Long Agent Session'. Open descriptors rise by three per retained three-PIPE Popen, from a base of four, crossing the limit-64 line at the 19th call (58 descriptors, Errno 24) and the limit-256 line at the 83rd call (250 descriptors); the limit-1024 line is reached only by extrapolation past 200 observed calls, where 604 descriptors were open. A side panel shows the other three spawn shapes staying at four descriptors over 60 calls."
  caption: "Open descriptors by retained-handle count for one tool-wrapper shape, from 18 forked-child cells, 3 trials each. The dotted segment is a linear extrapolation past the 200 calls measured at limit 1024. Derived from local/probe.json in the evidence directory."
  relative: false
  hidden: false
images:
  - /images/agent-tool-file-descriptor-exhaustion-2026-presentation.png
lastmod: 2026-12-07T12:00:00+00:00
---

An agent session that makes 40 to 100 tool calls rarely dies at the first one. It dies after the process has quietly accumulated a few dozen open handles, and the call that finally raises is usually not the call that leaked. A log write fails, an `open()` fails, or the next `subprocess.Popen` fails with `OSError: [Errno 24] Too many open files`. The tool wrapper catches that as a generic tool error, the model retries, and the retry asks the kernel for more descriptors at exactly the moment there are none to give.

This article measures the cheapest way to produce that state: a harness that starts a child process with all three standard streams on pipes, keeps the handle in a registry, and never reads or closes it. One such handle costs three descriptors per call, and that rate decides when a session ends. In a forked child with the descriptor limit lowered to 64, the 19th such call raised Errno 24 with 58 descriptors open. At 256, the 83rd call raised it at 250. At 1024, 200 calls reached 604 descriptors without failing. Garbage collection, the reflex fix, changed nothing while the registry still held the handles.

## What Errno 24 is actually telling you

`EMFILE` is a descriptor-allocation failure, not an out-of-memory or out-of-disk failure. The Linux `errno(3)` page defines it as "Too many open files" and attributes it to a limit: "Commonly caused by exceeding the RLIMIT_NOFILE resource limit described in getrlimit(2). Can also be caused by exceeding the limit specified in /proc/sys/fs/nr_open" ([errno(3)](https://man7.org/linux/man-pages/man3/errno.3.html)). The `open(2)` page states the same condition from the caller's side: "EMFILE The per-process limit on the number of open file descriptors has been reached (see the description of RLIMIT_NOFILE in getrlimit(2))" ([open(2)](https://man7.org/linux/man-pages/man2/open.2.html)).

The limit itself is described in CPython's `resource` module as "The maximum number of open file descriptors for the current process" ([resource](https://docs.python.org/3/library/resource.html)). Two properties of that limit explain why the error surfaces far from its cause. It is counted per process, so a process holds one budget for stdin, stdout, stderr, log files, sockets, database handles and every pipe a child process ever left behind. And it is inherited, so the number that applies to a harness is whatever its shell, container runtime, supervisor or service unit passed down, not a property of Python.

## Where three descriptors per call come from

`subprocess.PIPE` is the documented way to ask for a pipe: "Special value that can be used as the stdin, stdout or stderr argument to Popen and indicates that a pipe to the standard stream should be opened. Most useful with Popen.communicate()" ([subprocess](https://docs.python.org/3/library/subprocess.html)). Passing it for all three streams creates three pipes, and CPython keeps the parent's end of each one as an open file object inside the `Popen` instance: `self.stdin = io.open(p2cwrite, 'wb', bufsize)`, `self.stdout = io.open(c2pread, 'rb', bufsize)` and `self.stderr = io.open(errread, 'rb', bufsize)` in `Popen.__init__` ([cpython 3.11 subprocess.py](https://raw.githubusercontent.com/python/cpython/3.11/Lib/subprocess.py)).

Those three file objects own three descriptors in the parent. They are released when the objects are closed, or when the `Popen` becomes unreachable and its finalisers run. A harness that appends every finished handle to a list for status reporting keeps that reachability alive, so the pipes outlive the child by the whole session. The same page documents the intended exit: "Popen objects are supported as context managers via the with statement: on exit, standard file descriptors are closed, and the process is waited for" ([subprocess](https://docs.python.org/3/library/subprocess.html)).

## Measured: three descriptors per retained handle

Four spawn shapes ran 60 calls each at a limit of 64, in a forked child, with the descriptor count read from `/proc/self/fd` before and after every call. Children were `/usr/bin/true`, so no application code is involved, and nothing was read from the pipes.

| Spawn shape | descriptors before | end state | delta per call |
|---|---|---|---|
| `subprocess.run(capture_output=True)` per call | 4 | 4 after 60 calls | 0 |
| `Popen` with three PIPEs, retained, never read or closed | 4 | 58 at call 19, Errno 24 | +3 |
| `Popen` with three DEVNULL streams, retained, never waited | 4 | 4 after 60 calls | 0 |
| `Popen` with the three pipes closed, then `wait()`, per call | 4 | 4 after 60 calls | 0 |

Only one shape grows, and it grows linearly at three descriptors per call: a fixed base of four plus three per retained handle. The other three shapes reach the same end state because something eventually closes the pipes — `communicate()` in the first, no pipes at all in the second, an explicit `close()` in the fourth. Three trials per cell agreed exactly, and a reproduction in a second CPython build (3.12.13) produced identical per-cell values.

## When the failure arrives

| `RLIMIT_NOFILE` | retained handles | open descriptors | first failure |
|---|---|---|---|
| 64 | 18 | 58 | 19th call, `Errno 24` |
| 256 | 82 | 250 | 83rd call, `Errno 24` |
| 1024 | 200 | 604 | none in 200 calls; about 340 by extrapolation |

The arithmetic is the whole model: at three descriptors per call from a base of four, a limit of `L` is reached near `(L - 4) / 3` calls. The 1024 row is an extrapolation from 200 observed calls, not an observed failure, and the article says so wherever that number appears.

What failed first is worth stating precisely, because it shapes the diagnosis. At the moment of the first failure the child held 58 of 64 descriptors, and a single `os.open('/dev/null')` issued immediately afterwards succeeded. The process was not out of descriptors in the abstract; it was out of the several slots that one spawn needs at once, before the child's copies are closed and the parent settles at three per handle. The peak number of slots a single spawn asks for was not instrumented, so treat that mechanism as the likely reading of a measured shape rather than a counted fact. The practical consequence is measured: the failing operation is the next spawn, so the trace points at a tool call that is merely the first one to need more than one slot, not at the handle that leaked.

## gc.collect() does not reclaim a referenced handle

Calling `gc.collect()` while the registry still held the handles left the count untouched: 58 stayed 58, 250 stayed 250 and 604 stayed 604. Clearing the registry and collecting again dropped the counts to 8, 8 and 7. The pipe ends are released when the `Popen` objects become unreachable, which is exactly what a registry prevents; the residual 7 to 8 descriptors after the drop are not explained by the probe and are reported as observed, not interpreted.

That result is the reason a memory-leak instinct misleads here. The objects are small and the collector has nothing to do with the sockets and pipes still open: refcount reachability, not cyclic garbage, holds them.

## Why a 40 to 100 call session can hit this

Three descriptors per call crosses a limit of 1024 at roughly call 340 by extrapolation, which is longer than most sessions run. The inherited soft and hard limits on the measurement host are both 524288, so on that host a session would need on the order of 174,000 retained handles to exhaust the budget — the host's own default is not the realistic trigger, and no survey of platform defaults was performed here.

The realistic triggers are the other two terms in the equation. A lower configured limit moves the crossing point down in direct proportion: containers, CI runners, service units and shells that hand out smaller values produce exactly the 64 and 256 rows above. And a larger per-call leak moves it down faster: a log file opened per call without a context manager costs one more descriptor per call, so a harness doing both leaks at four per call instead of three and reaches a limit of 1024 at about 255 calls instead of 340. The log-file variant is reasoning from the measured per-descriptor cost, not a measured result of this probe.

## Diagnose it before you patch it

The count is cheap to read on Linux and it names the leak directly:

```
ls /proc/$PID/fd | wc -l                    # descriptors this process holds now
ls -l /proc/$PID/fd | sed 's/.*-> //' | sort | uniq -c | sort -rn | head
grep -i 'open files' /proc/$PID/limits      # the soft and hard limit that apply
ulimit -n                                   # soft limit of the current shell
```

Entries that resolve to `pipe:[...]` are the ones a subprocess registry holds; entries pointing at a log path are the per-call log handle. Sample the count twice, before and after one tool call, and the delta is the leak rate for that shape. A count that rises by three when a tool finishes and never comes back down is this article's failure mode; a count that rises and falls is a wrapper that closes its handles.

## The fix is close, reaped and bounded

The smallest correct change is the documented one: use `Popen` as a context manager so the three standard descriptors are closed and the child is waited for on exit. When the wrapper must keep the handle — to report an exit status later — close the streams explicitly and reap the child. The helper below does that in one call, and its registry refuses to grow without bound:

```
from close_tool_process import BoundedRegistry, close_tool_process

registry = BoundedRegistry(limit=8)   # finished handles; eviction closes them

def run_tool(cmd, timeout=30):
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True)
    try:
        out, err = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        return close_tool_process(proc, kill=True, timeout=2)
    registry.add(proc)                # closes and reaps whoever it evicts
    return out, err
```

`close_tool_process(proc)` terminates or kills the child, closes `stdin`, `stdout` and `stderr`, waits with a timeout and returns the handle, so a caller can still read `returncode` afterwards. The registry caps retained handles at eight, which caps the descriptor cost of finished calls at about 24 instead of letting it grow by three per call. Two smaller changes remove leaks before they start: send streams to `subprocess.DEVNULL` when the output is not used, and open per-call log files with `with` so the handle closes even when the call raises.

## A test that fails when the leak comes back

A wrapper change is easy to regress, so the check belongs in the test suite. The 50-call test in the evidence directory asserts that the count returns to the process baseline after the wrapper's own calls, and measures the leaking control rather than trusting a comment:

| Case, 50 calls | open descriptors after | verdict |
|---|---|---|
| `with Popen(...)` and `communicate()` | 4 | at baseline |
| `close_tool_process()` on each handle, objects kept | 4 | at baseline |
| `BoundedRegistry(limit=4)` at its peak | 16 | bounded at 4 handles x 3 |
| retained-PIPE control, never closed | 64 (3.0 per call) | leak reproduced |
| same control after `gc.collect()` | 64 | collector does not help |
| same control after `close()` and dropping the list | 4 | released |

The test passes on the current helper and would fail if a future edit stopped closing a stream, because the first assertion compares against the baseline rather than a hard-coded number.

## Checklist

1. Use `with Popen(...)` as the default; only keep a handle when a later step needs `returncode`.
2. If you keep the handle, close `stdin`, `stdout` and `stderr` as soon as the output is read, then `wait()`.
3. Bound any registry of finished handles, and close on eviction.
4. Send unused streams to `subprocess.DEVNULL` instead of `PIPE`.
5. Open per-call log files and sockets with `with`, never as bare module-level objects created inside the loop.
6. Assert the descriptor count returns to baseline in a test, and alert when a session's count grows monotonically.
7. When `Errno 24` appears, read `/proc/<pid>/fd` before retrying; the retry spends the last free slots.

## What this does not show

One Linux host, one CPython build per run, synthetic `/usr/bin/true` children, three trials per cell, 60 to 200 calls per trial, and no agent harness or long-running daemon. Limits were lowered with `RLIMIT_NOFILE` inside a forked child rather than by exhausting a real container, so the failures here are induced, not observed in production. The three-descriptor cost applies to a `Popen` holding three pipes over a fixed base of four; a harness that also retains sockets, duplicated handles or log files leaks more per call and was not measured. The 1024 row never reached failure, so its crossing point is a linear extrapolation. Retry amplification is reasoned from the mechanism: the probe called `Popen` again after the first failure, but no tool wrapper was exercised end to end. macOS and Windows descriptor semantics differ and were not tested. No traffic, ranking or cost outcome is claimed.

## Files and related reading

The probe, the 18-cell record, the helper and the test are in this article's evidence directory: [probe_fd.py](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-tool-file-descriptor-exhaustion-2026/local/probe_fd.py), [probe.json](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-tool-file-descriptor-exhaustion-2026/local/probe.json), [close_tool_process.py](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-tool-file-descriptor-exhaustion-2026/close_tool_process.py), [test_fd_baseline.py](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-tool-file-descriptor-exhaustion-2026/test_fd_baseline.py) and [README.md](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-tool-file-descriptor-exhaustion-2026/README.md).

Three adjacent failure modes are measured separately on this site. A child that survives a tool timeout is [agent-tool-timeout-orphan-process-2026](https://baeseokjae.github.io/posts/agent-tool-timeout-orphan-process-2026/), which covers the kill-and-join half of `close_tool_process`. Output that is read but capped is [agent-tool-result-truncation-loss-2026](https://baeseokjae.github.io/posts/agent-tool-result-truncation-loss-2026/); a descriptor leak differs in that the output is never read at all. A run that is idle rather than exhausted looks identical from the outside, and [local-agent-stall-watchdog-2026](https://baeseokjae.github.io/posts/local-agent-stall-watchdog-2026/) separates the two.
