---
title: "Hangs Before the First Log Line: What fork() Does to a Lock Your Agent's Child Inherits (2026)"
date: 2026-12-23T16:30:00+00:00
lastmod: 2026-12-25T00:29:00+00:00
description: "A 55-cell fixture on one Linux host: a child forked while another thread held a plain threading.Lock never acquired it (5 of 5, killed at a 6 s cap), children started by spawn or forkserver built their own lock and acquired it in 0.11-0.23 s, sqlite3 and imports were unaffected, and CPython's logging lock - the expected culprit - re-initialises itself in the child instead."
draft: false
tags:
  - fork after multithreading
  - inherited lock
  - threading.Lock inheritance
  - multiprocessing start method
  - agent worker hang
  - os.register_at_fork
  - faulthandler
  - agent harness reliability
schema: schema-agent-fork-inherited-lock-hang-2026
cover:
  image: /images/agent-fork-inherited-lock-hang-2026-presentation.png
  alt: "Horizontal bar chart titled 'fork() hands the child a lock it can never release'. Nine fixture arms on a logarithmic time axis from 0.01 s to a 6 s cap, with each bar ending at that arm's slowest outcome over five repetitions. The fork-with-lock-held blocking arm is the only red bar, reaching 6.01-6.02 s where the child was killed with no exit code; the other eight bars end between 0.010 s and 0.228 s and are labelled with their exit codes, 0 or 3. A footnote records that the logging arm is omitted because it is invalid for the lock claim."
  caption: "Wall time to outcome per arm on a log axis starting at 0.008 s, each bar ending at the slowest of five repetitions. The red bar is the arm whose child never returned and was killed at the fixture's 6 s deadline. Derived from results/summary.json in this article's evidence directory."
  relative: false
  hidden: false
images:
  - /images/agent-fork-inherited-lock-hang-2026-presentation.png
---

A supervisor forks a worker per task, the worker comes back with no output, and the task is marked failed with a message that says the model produced nothing. The child is not idle because it is thinking. In the measured case below it is blocked on a lock it inherited in a locked state, at a line it never reached, and it will stay there until something kills it.

The direct answer: `fork()` copies the parent's memory, including the state of every lock, but only the thread that called `fork()` survives into the child. A lock that another thread was holding at that instant is copied *locked* and has no owner left to release it. The child's first call into anything guarded by that lock blocks forever, and blocking is silent by design: no exception, no exit code, no log line. What makes this diagnosis hard is that the obvious suspect is innocent. CPython's logging module re-initialises its locks in the child through `os.register_at_fork`, so a logging call after a fork does get through — in the probe reported below, both children that logged and then tried the inherited lock wrote their log line before they hung — and the lock that hangs your child is a `threading.Lock` your own code created, such as a pool guard, an exporter lock, a cache mutex or a `Condition` behind a queue, not the logging module's.

Two sentences separate this from the nearest published failures on this site. In [agent-log-rotation-open-fd-2026](https://baeseokjae.github.io/posts/agent-log-rotation-open-fd-2026/) and [agent-shell-cwd-state-leak-2026](https://baeseokjae.github.io/posts/agent-shell-cwd-state-leak-2026/) the child inherits a file descriptor or a working directory that is wrong but still usable, and [nightly-agent-scheduler-overlap-2026](https://baeseokjae.github.io/posts/nightly-agent-scheduler-overlap-2026/) compares guards that decide which of two healthy processes runs; here the child is handed a mutex that can never be unlocked, so it stops before its first observable action and every external signal says "no output".

## What fork() copies and what it does not

`fork()` duplicates the calling process. The `os.fork()` page is unusually blunt about what that means once threads exist: "Even in code that appears to work, it has never been safe to mix threading with `os.fork()` on POSIX platforms. The CPython runtime itself has always made API calls that are not safe for use in the child process when threads existed in the parent (such as malloc and free)" ([os.fork](https://docs.python.org/3/library/os.html#os.fork)). Since 3.12 the call also warns at runtime: "If Python is able to detect that your process has multiple threads, os.fork() now raises a DeprecationWarning", and the measurement run recorded that warning in its own output as "This process (pid=...) is multi-threaded, use of fork() may lead to deadlocks in the child."

The `multiprocessing` documentation says the same thing about its `fork` start method and adds the operational consequence that changed in 3.14: "The child process, when it begins, is effectively identical to the parent process. All resources of the parent are inherited by the child process. Note that safely forking a multithreaded process is problematic" and "Changed in version 3.14: This is no longer the default start method on any platform. Code that requires fork must explicitly specify that via `get_context()` or `set_start_method()`" ([contexts and start methods](https://docs.python.org/3/library/multiprocessing.html#contexts-and-start-methods)).

"All resources" is the whole mechanism. A lock is a word in memory that records its owner, plus the behaviour a thread follows when the word says someone else owns it. The fork copies that word in whatever state it held at that instant; if another thread was inside the critical section, the copy says locked. Threads are not copied the same way: only the forking thread continues in the child, so every other thread's stack, and its claim on the lock, are simply not there. The child therefore inherits a lock that is *locked* and a process that contains no thread able to unlock it — a permanent state, not a race with a bad outcome.

The other start methods do not share this. Under `spawn` the parent starts a fresh interpreter: "The child process will only inherit those resources necessary to run the process object's run() method. In particular, unnecessary file descriptors and handles from the parent process will not be inherited" ([contexts and start methods](https://docs.python.org/3/library/multiprocessing.html#contexts-and-start-methods)). Under `forkserver` a server process is started early and later children are forked from that server, not from your threaded parent. Neither copies your live mutexes.

## Reproduce it deterministically

Production hits this when a fork lands inside another thread's critical section. Waiting for that interleaving is not a test; holding the lock across the fork on purpose is. The fixture used here does the same thing in three calls, simplified from `scripts/fork_lock_fixture.py`:

```
LOCK = threading.Lock()          # module global; copied locked into the child
HOLD = threading.Event()

def hold_lock_thread():
    LOCK.acquire()
    HOLD.set()
    RELEASE.wait(30)             # release only after the child is gone
```

The parent starts that thread, waits on `HOLD` so the lock is provably held, then calls `os.fork()`. The child's first action is `LOCK.acquire()` with no timeout. Each arm runs as a separate child process of the runner under a 25 s external cap, and inside that cell the child is reaped with a `waitpid(WNOHANG)` poll against a 6 s deadline, then `SIGKILL`ed. The child also arms `faulthandler.dump_traceback_later(3.0)` so a hang leaves its own stack behind rather than a silent corpse.

That design is the first lesson of the run: a probe that deadlocks the parent process reports nothing and proves nothing. Every cell here is its own process, so a hang is recorded as an outcome with a wall time rather than as a stuck terminal.

Ten arms, five repetitions each, plus a five-cell rerun of one defective arm — 55 cells in total, on Linux 7.0.0-1020-oracle aarch64 with CPython 3.12.3, 2 CPUs, ext4, 2026-12-23 16:25-16:29 UTC:

| Arm | Parent thread state at fork | Start method | Child's first action | Outcome |
|---|---|---|---|---|
| `fork_lock_held_blocking` | helper thread holds the lock | `os.fork()` | `LOCK.acquire()` | 5 of 5 hung; killed at 6.006-6.023 s; no exit code |
| `fork_lock_held_nonblocking` | helper thread holds the lock | `os.fork()` | `LOCK.acquire(False)` | 5 of 5 exited 3 ("not acquired") in 0.025-0.032 s |
| `fork_busy_thread_no_lock` | busy thread, no lock | `os.fork()` | `LOCK.acquire(False)` | 5 of 5 exited 0 in 0.010-0.040 s |
| `fork_no_thread_control` | no threads | `os.fork()` | `LOCK.acquire(False)` | 5 of 5 exited 0 in 0.021-0.024 s |
| `fork_lock_held_sqlite` | helper thread holds the lock | `os.fork()` | `sqlite3` connect, create, insert, commit | 5 of 5 exited 0 in 0.023-0.045 s |
| `fork_lock_held_import` | helper thread holds the lock | `os.fork()` | import `json.decoder`, `urllib.parse`, `sqlite3`, `http.client` | 5 of 5 exited 0 in 0.044-0.066 s |
| `spawn_lock_held_blocking` | helper thread holds the lock | spawn | `LOCK.acquire()` | 5 of 5 exited 0 in 0.114-0.155 s |
| `forkserver_lock_held_blocking` | helper thread holds the lock | forkserver | `LOCK.acquire()` | 5 of 5 exited 0 in 0.123-0.228 s |
| `spawn_no_thread_control` | no threads | spawn | `LOCK.acquire()` | 5 of 5 exited 0 in 0.117-0.178 s |
| `fork_logging_lock_held` | thread inside a slow logging handler | `os.fork()` | `logging.info("child-first-line")` | 10 cells over two passes, all recorded "hung"; invalid for the lock claim, explained below |

Two readouts turn those rows from "a slow machine" into a mechanism.

The non-blocking control is decisive: `LOCK.acquire(False)` returned "not acquired" in 5 of 5 arms in 0.025-0.032 s. The child was running Python, could execute code, and could read the lock word — and the word said held. If the hang were general post-fork slowness, that arm would have been slow too; it was not. The blocking arm waited the full six seconds and was killed.

The second readout is the child's own stack, dumped three seconds after the fork by `faulthandler.dump_traceback_later`. This is a truncated excerpt of the recorded dump, not the whole thing:

```
Timeout (0:00:03)!
Thread 0x0000ea29eda13720 (most recent call first):
  File "<TMPDIR>/cell.py", line 53 in child_acquire_blocking
  File "<TMPDIR>/cell.py", line 100 in run_fork_cell
  File "<TMPDIR>/cell.py", line 187 in arm
  ... 2 frames omitted (main at line 240, then the module body)
```

Line 53 is the `LOCK.acquire()` call; lines 100 and 187 are the calls that lead to it. The record stores each dump's head cut at 400 characters, so the frame list above is the top of a longer stack: the omitted frames are `main` at line 240 and the module body, and the `... 2 frames omitted` line is this article's annotation rather than fixture output. The path says `cell.py` because the recorded run invoked the fixture under that filename; the published `fork_lock_fixture.py` is the same file, which is why the line numbers match it. All five hanging cells stop at that line: one thread, parked inside `acquire`, with no work in progress and nothing queued to report. `faulthandler.dump_traceback_later(timeout, repeat=False, file=...)` is documented to "Dump the tracebacks of all threads, after a timeout of timeout seconds" and to call `_exit()` with status 1 if `exit` is true ([faulthandler](https://docs.python.org/3/library/faulthandler.html#faulthandler.dump_traceback_later)); in the fixture it writes to a file that stays open, which the documentation requires.

## Which locks are actually at risk

The expected culprit did not reproduce. CPython's logging module protects itself, and the way it does so is the pattern worth copying. The `logging` documentation describes the locking first: "It achieves this through using threading locks; there is one lock to serialize access to the module's shared data, and each handler also creates a lock to serialize access to its underlying I/O" ([logging thread safety](https://docs.python.org/3/library/logging.html#thread-safety)). The 3.12 source then shows the defence, under the comment "Prevent a held logging lock from blocking a child from logging." ([logging/__init__.py, CPython 3.12 branch](https://raw.githubusercontent.com/python/cpython/3.12/Lib/logging/__init__.py)):

```
def _after_at_fork_child_reinit_locks():
    for handler in _at_fork_reinit_lock_weakset:
        handler._at_fork_reinit()
    # _acquireLock() was called in the parent before forking.
    # The lock is reinitialized to unlocked state.
    _lock._at_fork_reinit()

os.register_at_fork(before=_acquireLock,
                    after_in_child=_after_at_fork_child_reinit_locks,
                    after_in_parent=_releaseLock)
```

`os.register_at_fork` is the public hook this relies on: "Register callables to be executed when a new child process is forked using os.fork() or similar process cloning APIs ... after_in_child is a function called from the child process" ([os.register_at_fork](https://docs.python.org/3/library/os.html#os.register_at_fork)). The logging module registers three callbacks: take the module lock before forking, release it in the parent, and *re-initialise* it — and every registered handler's lock — in the child.

Measured, that defence holds. A separate two-repetition probe ([probe_logging_vs_own_lock.py](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-fork-inherited-lock-hang-2026/scripts/probe_logging_vs_own_lock.py), rows in [probe.jsonl](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-fork-inherited-lock-hang-2026/results/probe.jsonl), re-run 2026-12-25T00:26Z) forks a child that writes one log line and then, on one of its two sides, acquires the inherited own lock. On the own-lock side both children wrote the log line and then hung: 2 of 2, killed at 6.006 s and 6.007 s, stack in `LOCK.acquire`. On the logging-only side, where the child logs and exits, both trials exited 0 in 0.023 s with the log line present. So the child can log, and cannot acquire your lock. Those are different facts and only one of them is fatal.

The logging arm in the main table is the one that got this wrong, and it is kept in the record rather than edited out. Its parent thread sat inside a handler whose `emit` calls `time.sleep(60)` (line 198 of the fixture), so that handler is also on the path of the child's *own* log call: every one of those children stopped in `emit`, at that same line, never reaching `acquire`. Ten cells, all recorded as hung, all marked invalid for the lock claim, all still in `arms.jsonl`. One detail in that arm is unexplained and stays that way: pass 1 recorded four of its five cells with a child exit code of 0 even though each hung at the deadline, and the published fixture cannot produce that, since the child writes its code only after the logging call returns. Rather than guess at a cause, the arm is discarded as unreliable in both passes. The evidence for "logging does not deadlock" is the source quote above plus the two-repetition probe, not those cells.

So the risk list follows from who re-initialises. At risk: any `threading.Lock`, `RLock` or `Condition` your process created; a connection-pool guard; a metrics or tracing exporter lock; a cache lock; the internal mutex of a queue that lives in the parent. Not at risk: CPython's logging locks, because of the hook above. The fixture tested one plain `threading.Lock` and the logging module's own locks, and nothing else; it did not test a real HTTP client pool, an OpenTelemetry exporter or a database driver, so treat the pool and exporter entries as the same mechanism rather than as measurements of those libraries.

## The four fixes and what each one costs

| Fix | What it changes | Cost |
|---|---|---|
| Use `spawn` or `forkserver` | the child never inherits your held locks | 0.114-0.228 s per child measured, against 0.010-0.066 s for `fork`; arguments and results must be picklable; the child re-imports your modules |
| Fork before starting any thread | no lock exists to inherit held | startup order becomes a hard constraint, and third-party imports start threads for you |
| Rebuild your locks in `after_in_child` | your own objects come back unlocked | you must construct new objects and reopen connections; C-level mutexes in a library you cannot hook stay locked |
| Never hold a lock across a fork | removes the window | needs an audit of every call site that might fork, including libraries that fork for you |

`spawn` is the cheapest correct default and the one the 3.14 change pushes you toward, but it is not free: the measured startup was 0.114-0.228 s against 0.010-0.066 s for the fork arms, so a supervisor that forks a worker per task pays roughly a tenth of a second more each time, and anything passed to the child has to survive pickling. `forkserver` measured in the same band (0.123-0.228 s) and suits repeated short tasks better, because the server is started once.

If you keep `fork`, the `register_at_fork` fix must *rebuild* state, not reset a flag. Replacing a locked `Lock` with a fresh one is fine; reusing a pool whose guard object you merely "reset" is not, because the connection objects themselves were copied mid-conversation with a server. The realistic hook looks like this:

```
def _rebuild_in_child():
    global POOL, CACHE
    POOL = ConnectionPool(size=8)      # new sockets, new guard
    CACHE = {}

os.register_at_fork(after_in_child=_rebuild_in_child)
```

That reaches only objects you own. A lock taken inside a C extension, or inside a client library that does not expose an at-fork hook, is out of reach — which is why switching the start method is the more reliable of the two.

## Telling it apart at 3 a.m.

The distinguishing signal is not "the child is stuck"; it is *where* it is stuck combined with how much it produced.

| What you observe | What it is |
|---|---|
| Child alive, zero output since launch, stack inside `acquire` or a futex wait | inherited lock (this article) |
| Child alive, partial output, then silence | slow child, blocked network I/O, or a stalled model call |
| Child exited with a nonzero code, or an exception in its log | neither; read the error |

The stack is the part that names the lock, and the child can produce it even when it cannot log. `faulthandler.dump_traceback_later(3.0, repeat=False, file=handle)` armed at the top of the child body costs three lines and survives a deadlock, provided the file handle stays open until the dump happens. From outside, three commands narrow it:

```
cat /proc/<pid>/status | grep -E 'State|Threads'
cat /proc/<pid>/wchan
py-spy dump --pid <pid>
```

`State: S` means "Sleeping in an interruptible wait" ([proc_pid_stat](https://man7.org/linux/man-pages/man5/proc_pid_stat.5.html)), and `wchan` is documented there as "the 'channel' in which the process is waiting ... The corresponding symbolic name can be found in /proc/pid/wchan" — that channel name is how the kernel reports what the thread is waiting on, which is the outside view of the same fact the stack shows from inside. Read the state together with the stack, not instead of it: a child that is merely idle is sleeping too, and the fixture in this article never recorded `/proc` state itself, so the state field is a diagnostic step here rather than a measured result. The one cheap fact that survives is the thread count: `fork()` leaves the child with the single calling thread, so `Threads: 1` on a task that claims to be running a thread pool is a strong hint about which copy of the process you are looking at.

## What this measurement does not prove

One host, one kernel, one interpreter build (CPython 3.12.3), five repetitions per cell, and a lock deliberately held across the fork. The five-of-five result is a mechanism result — the state is reachable and deterministic — not a rate. No unassisted arm was run, in which a natural interleaving happens to fork inside someone's critical section, so no probability of hitting this in production may be read off these numbers; the selection for this article carried the same restriction and it is not relaxed here.

The scope correction matters as much as the positive finding. The premise that a child dies on CPython's logging lock is false on this build, and the article says so: logging re-initialises through `os.register_at_fork`, and in the two-repetition probe a child's log line got through in 2 of 2 trials and the logging-only child exited in 0.023 s. The hanging arm is a plain `threading.Lock`, and the 10 logging cells in the record are invalid for the lock claim and are marked as such rather than dropped — including the one pass-1 anomaly the record cannot explain, which is described where that arm is discussed.

The passing arms are narrow. `sqlite3` connect/create/insert and a set of stdlib imports completed in 5 of 5 cells with the same lock held at fork time, which says those calls did not touch that lock — not that every importer or driver is safe. A pool guard taken by a background refill thread is exactly the shape that would hang and was not reproduced with a real client library. 3.13 and 3.14 were not tested; the 3.14 default change removes the default but not the hazard for anyone pinning `fork` through `get_context()`. macOS and non-glibc platforms were not tested, and the `os.fork()` page counts both among the environments already more likely to deadlock. No production harness, traffic, ranking or cost outcome is claimed.

## Files and related reading

The fixture, the runner, the 55-cell record, the two-repetition probe, the summary and the method note are in this article's evidence directory: [fork_lock_fixture.py](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-fork-inherited-lock-hang-2026/scripts/fork_lock_fixture.py), [run_arms.py](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-fork-inherited-lock-hang-2026/scripts/run_arms.py), [probe_logging_vs_own_lock.py](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-fork-inherited-lock-hang-2026/scripts/probe_logging_vs_own_lock.py), [arms.jsonl](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-fork-inherited-lock-hang-2026/results/arms.jsonl), [probe.jsonl](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-fork-inherited-lock-hang-2026/results/probe.jsonl), [summary.json](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-fork-inherited-lock-hang-2026/results/summary.json) and [METHOD.md](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-fork-inherited-lock-hang-2026/results/METHOD.md). The runner takes an output path and the fixture path; every cell is a subprocess, so the suite finishes in about a minute and a half even when every hanging arm burns its cap. The probe takes an output directory and a rows path, forks two children per side under the same external timeout, and writes one row per trial.

Four adjacent failure modes are measured separately on this site. A forked child that keeps a log file descriptor through a rotation is [agent-log-rotation-open-fd-2026](https://baeseokjae.github.io/posts/agent-log-rotation-open-fd-2026/); one that keeps the wrong working directory is [agent-shell-cwd-state-leak-2026](https://baeseokjae.github.io/posts/agent-shell-cwd-state-leak-2026/); one forked under a lowered descriptor limit is [agent-tool-file-descriptor-exhaustion-2026](https://baeseokjae.github.io/posts/agent-tool-file-descriptor-exhaustion-2026/). All three inherit state that is wrong but usable. [agent-tool-timeout-orphan-process-2026](https://baeseokjae.github.io/posts/agent-tool-timeout-orphan-process-2026/) covers what a killed parent leaves running, which is the mirror image of a child that will not stop on its own, and [local-agent-stall-watchdog-2026](https://baeseokjae.github.io/posts/local-agent-stall-watchdog-2026/) detects a stall from outside after the first output gap — this article explains the stall that begins before there is a gap to detect.
