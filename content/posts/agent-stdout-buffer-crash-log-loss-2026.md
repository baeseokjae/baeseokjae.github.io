---
title: "The Tail You Never Get: Buffered Stdout and the Empty Log of a Killed Agent (2026)"
date: 2026-12-18T12:50:00+00:00
lastmod: 2026-12-18T12:54:30+00:00
tags:
  - python stdout buffering
  - agent log lost on crash
  - sigkill no output
  - python unbuffered output
  - line buffering python
  - logging streamhandler flush
  - child process pipe capture
  - empty log after oom kill
  - agent stage diagnostics
  - flush per record
description: "A 300-line stage SIGKILLed at tick 40 delivered 0 of 40 progress lines to the harness, and at tick 250 exactly 8,199 bytes: 204 complete lines plus part of the next. 60 deterministic runs across -u, PYTHONUNBUFFERED, reconfigure, logging handlers, file redirect, SIGTERM and pipe size."
cover:
  image: "/images/agent-stdout-buffer-crash-log-loss-2026.png"
  alt: "Two rows of horizontal bars on a dark background comparing bytes a harness recovered after killing one 300-line stage: default print to a pipe recovered 0 bytes at line 40 against 1,600 bytes for python -u, and 8,199 bytes at line 250 (204 complete lines plus 39 bytes of line 205) against 10,000 bytes for python -u."
  relative: false
draft: false
schema: "schema-agent-stdout-buffer-crash-log-loss-2026"
---

A stage fails. The harness looks at the log it captured for that stage and finds nothing: zero bytes on stdout, zero on stderr. The obvious reading is that the stage never really started — the import failed, the container had not warmed up, the step was skipped. So the operator retries it, and the retry produces the same empty log. Two attempts later the incident has become "flaky step with no output" and the actual question — which file, which tool call, which allocation was in flight when the process died — is gone.

The empty log is usually not evidence about the crash. It is evidence about the writer. On CPython, `sys.stdout` attached to a pipe is block-buffered, and the buffer lives in the process's own memory. A `SIGKILL` cannot run a flush, and by the time the supervisor kills the child, the last several kilobytes of progress may never have left the process at all.

This page measures that loss on one fixture, in sixty deterministic runs, and reports exactly what each flush configuration recovered and what it did not. It is a mechanism measurement on one interpreter and one kernel, not a survey of how often this happens in production.

## The fixture: one script, one kill point, one variable

The child is a 66-line script. It emits `PROGRESS NNNN stage=parse item=alphaNNN` — 40 bytes with the newline — for 300 iterations, sleeps 3 ms between lines, then writes a `PROGRESS 9999` terminator. After every emitted line it writes one byte to a dedicated control pipe with `os.write`, a raw syscall that no Python buffer can hold back.

The parent spawns the child with stdout on a pipe and drains that pipe continuously in a thread. It watches the control pipe, not the measured stream, and sends the signal when it has read N ticks — so the kill point is "after the child has produced N lines", regardless of how the arm under test buffers. That detail matters: killing on stdout progress would have made the measurement circular, because the block-buffered arm shows no stdout progress to kill on.

Two kill indices are used: 40, before one buffer's worth of output exists, and 250, after it does. Every cell was run three times. All three runs of every cell are identical in bytes and lines, which is what makes the matrix readable as a table rather than a range.

The host was Linux 7.0.0-1020-oracle on aarch64 with CPython 3.12.3, page size 4,096, `io.DEFAULT_BUFFER_SIZE` 8,192 and the default pipe capacity 65,536 bytes. `PYTHONHASHSEED=0` for every run. No model, no network, no third-party package.

## What sixty runs recovered

"Recovered" means bytes the parent actually read from whichever stream that arm logs to: the stdout pipe for the print arms, stderr for the `StreamHandler` arm, the log file for the `FileHandler` arm. The exit status is the child's.

| Arm | Kill at | Bytes recovered | Complete lines | Last progress index | Exit |
| --- | --- | --- | --- | --- | --- |
| A. `print` → pipe (default) | 40 | 0 | 0 | — | -9 |
| A. `print` → pipe (default) | 250 | 8,199 | 204 | 205 (truncated) | -9 |
| B. `python -u` | 40 | 1,600 | 40 | 40 | -9 |
| B. `python -u` | 250 | 10,000 | 250 | 250 | -9 |
| C. `PYTHONUNBUFFERED=1` | 40 | 1,600 | 40 | 40 | -9 |
| D. `sys.stdout.reconfigure(line_buffering=True)` | 40 | 1,600 | 40 | 40 | -9 |
| E. `logging.StreamHandler(sys.stderr)` | 40 | 1,600 | 40 | 40 | -9 |
| E. `logging.StreamHandler(sys.stderr)` | 250 | 10,000 | 250 | 250 | -9 |
| F. `logging.FileHandler(path)` | 40 | 1,600 | 40 | 40 | -9 |
| F. `logging.FileHandler(path)` | 250 | 10,000 | 250 | 250 | -9 |
| G. `print` → regular file (shell redirect) | 40 | 0 | 0 | — | -9 |
| H1. `SIGTERM`, no handler | 40 | 0 | 0 | — | -15 |
| H2. `SIGTERM`, handler flushes then exits | 40 | 1,600 | 40 | 40 | 143 |
| I. arm A, pipe resized to 8 KiB | 40 / 250 | 0 / 8,199 | 0 / 204 | — / 205 | -9 |
| I. arm A, pipe resized to 64 KiB | 40 / 250 | 0 / 8,199 | 0 / 204 | — / 205 | -9 |
| J. clean exit, arms A, B, F (control) | none | 12,041 | 301 | 9999 | 0 |

The default arm at kill 40 recovered nothing at all, in all three runs, exit status -9. Forty lines had been emitted by the child — the control pipe proves it, because the kill was triggered by the fortieth tick — and the harness received zero of them. The stage was not silent; it was buffered.

At kill 250 the default arm recovered 8,199 bytes: 204 complete lines and the first 39 bytes of line 205, which is why the newline count is 204 while a prefix match finds 205 `PROGRESS` records. The tail the reader gets is not a clean set of lines; it is one 8,192-byte buffer plus part of the next line, released when the buffer filled, and it can end mid-line. Everything written after that release — at least the 45 lines after 205, up to the recorded kill index of 250 — died in the buffer, and the terminator was never emitted at all, because the kill landed at line 250 of 300.

The clean-exit control (J) is what rules out the fixture itself: with no signal, arms A, B and F all delivered 301 records and 12,041 bytes, exit 0, three runs each. The capture path does not drop bytes, the reader does not miss them, and 8,199 is not a reader artifact.

## Why the buffer, and why the signal cannot save it

The behavior is documented, not accidental. The `sys` documentation states it plainly: "When interactive, the stdout stream is line-buffered. Otherwise, it is block-buffered like regular text files. The stderr stream is line-buffered in both cases" ([docs.python.org/3/library/sys.html](https://docs.python.org/3/library/sys.html)). A pipe is not a terminal, so the check for interactivity is false and stdout takes the block-buffered path.

The second half is the kernel. `SIGKILL` "cannot be caught, blocked, or ignored" ([signal(7)](https://man7.org/linux/man-pages/man7/signal.7.html)), so there is no handler to run a flush even if the program installed one. The bytes are in the writer's own heap, and the kernel reclaims them without ever writing them to the descriptor.

Both halves are needed for the loss. An unbuffered writer has nothing to lose; a catchable signal can flush. The default arm has neither.

## The same code base disagrees with itself

Arm E logs through `logging.StreamHandler(sys.stderr)` and arm F through `logging.FileHandler`. Both kept every line at both kill points: 40 of 40, 250 of 250, same `-9` exit status. In CPython 3.12.3 `StreamHandler.emit` ends with `self.flush()`, which is why a per-record logger does not accumulate anything worth losing ([Lib/logging/__init__.py, 3.12 branch](https://github.com/python/cpython/blob/3.12/Lib/logging/__init__.py)); the [logging.handlers](https://docs.python.org/3/library/logging.handlers.html) page documents `emit` and `flush` separately without stating that call.

Put that next to arm G, which prints to stdout redirected into a regular file, and loses everything: 0 bytes in the file after the kill. The target is the same kind of object — a file — and the result is opposite, because `print` to a block-buffered file stream still buffers while a logging handler flushes per record. It is not where the bytes go. It is whether the write path flushes.

That is the inconsistency the reader meets in a real code base. A stage that logs through the logging module keeps its final lines and looks healthy; a stage that prints keeps nothing and looks like it never ran. The two stages are in the same process tree, killed by the same supervisor, and the missing log is being read as a difference in what happened rather than a difference in how it was written.

## Two repairs that look right and are not

Redirecting stdout to a file does not help. Arm G is that repair, and it recovered zero bytes. The file is block-buffered exactly like the pipe; a redirect changes the descriptor, not the buffering discipline. What the operator sees is a log file that exists, is empty, and proves nothing.

`SIGTERM` without a handler does not help either. Arm H1 recovered zero bytes and the child exited with status -15. A default-disposition `SIGTERM` terminates the process without running any cleanup, exactly as `SIGKILL` does; the difference is that `SIGTERM` can be caught, which is what arm H2 does. The signal is only a repair if a handler exists. Arm H2, where a handler flushes stdout, stderr and the logging handlers and then calls `os._exit(143)`, recovered all 40 lines. The exit status changed from -15 to 143 because the process chose its own exit code, which is a useful side effect: a harness can tell "terminated by the supervisor" from "terminated after a clean flush".

## The repair that held, expressed as something a harness can assert

Three configurations moved the recovered tail to the kill point in the runs where they were measured: `python -u` at both kill points, and `PYTHONUNBUFFERED=1` and `sys.stdout.reconfigure(line_buffering=True)` at kill 40. At kill 250 `python -u` delivered 250 of 250 lines and 10,000 bytes — exactly the output the child had produced, nothing missing. `PYTHONUNBUFFERED=1` and `reconfigure` were measured only at kill 40, where each delivered 40 of 40 lines and 1,600 bytes.

They work because each changes the writer, not the reader. `-u` forces the stdout and stderr streams unbuffered ([docs.python.org/3/using/cmdline.html](https://docs.python.org/3/using/cmdline.html)), and `PYTHONUNBUFFERED` does the same through the environment; `reconfigure(line_buffering=True)` changes the stream object in the child. None of them require the harness to know anything about the child, which is why they are the cheapest thing to standardise.

But a repair that only says "run with `-u`" is a convention, not a contract, and conventions decay the moment someone adds a subprocess that re-executes Python without the flag or replaces `sys.stdout` with their own wrapper. The measured result supports a stricter statement:

- Every progress record goes through one flush-per-record path. The measured equivalents are a logging handler that flushes after each record, or an unbuffered or line-buffered stdout. The measurement says these recovered the same tail; it says nothing about a custom `emit` that does not flush, which is untested here.
- The child writes a terminator record when it finishes, and that record carries the count it believes it emitted. In the fixture the terminator is `PROGRESS 9999`; in a real stage it would be `stage=parse done items=300`.
- The harness asserts on what it saw. If the last record it read is not the terminator, the stage is incomplete — with a known last index — rather than empty. If the child exits 0 but the terminator is missing, that is a capture failure, not a successful run.

The third point is the one that changes the operator's next move. Today the empty log says "no output", which reads as "nothing happened". With a terminator assertion the harness can report "recovered through record 204 of at least 250; terminator absent", which points at the buffer, at the kill, and at the last line that existed. The retry is then a decision made with evidence instead of a reflex.

Unbuffered output does not resurrect what was never written. If the process dies between two iterations, the line it had not yet formatted is still lost. What `-u` guarantees is that the line already printed is out of the process before the next iteration starts, which is exactly the property the default arm lacks.

## The pipe-size hypothesis did not survive the measurement

The original plan for this experiment had a section on pipe capacity: shrink the pipe to 8 KiB or raise it to 64 KiB with `fcntl(F_SETPIPE_SZ)` and show that the size of the recovered tail depends on the room in the pipe, since a pipe's capacity bounds how much a writer can hand over before it blocks ([pipe(7)](https://man7.org/linux/man-pages/man7/pipe.7.html)).

That section is not here, because the measurement did not support it. With the reader draining continuously, an 8 KiB pipe and a 64 KiB pipe both produced the default arm's numbers exactly: 0 bytes at kill 40, 8,199 bytes and 204 complete lines at kill 250, in three runs each. Pipe capacity never became the binding constraint, because the reader never let the pipe fill. The constraint in these runs is the writer's own buffer: the tail stopped at 8,199 bytes, one 8,192-byte buffer plus part of the next line.

The negative result narrows the claim rather than weakening it. A pipe that fills because the reader stopped draining is a different failure, and it has the opposite symptom: the writer blocks, the bytes exist, and nothing is lost — that case is measured elsewhere in [the stdio pipe lifecycle](/posts/mcp-stdio-transport-lifecycle-2026/). This page is only about the bytes that were never handed to the pipe at all.

## What this does not measure

Three limits are worth stating before anyone generalises the numbers.

The largest recovered tail here is 8,199 bytes — about one 8,192-byte buffer plus part of the next 40-byte line — on one interpreter. That is a measurement, not a hard ceiling: a different line length moves how many lines fit in a buffer, and a different runtime has a different buffer or none. Node, Go and the JVM were not measured here, and their stdout-to-pipe behavior is not implied by these numbers. Nothing in this page says "you lose the last N lines"; the table says which configurations lost which tail on this build.

The fixture writes steadily, one line every 3 ms. A stage that emits a thousand lines in a burst and then goes quiet has a different exposure — it may fill and release several buffers before the kill, or none — and that write pattern was not varied. The clean-exit control and the identical repeated runs bound the timing effects on this fixture; they do not model a bursty one.

And this is a mechanism measurement with a synthetic child. There is no real agent run, no timing benchmark, and no estimate of how often a production stage is killed before it flushes. What is claimed is narrower and, I think, more useful: on this build, the default print-to-pipe path delivered nothing at an early kill and lost a measurable tail at a late one, while three writer-side configurations lost nothing, and the difference was reproducible to the byte.

## What the empty log is actually telling you

If a stage's captured log is empty and the stage's control path says the work ran, the first hypothesis should be the writer, not the crash. Check what the stage writes with: a logging handler that flushes per record, or `print` to a captured pipe. Check how it was invoked: `-u` and `PYTHONUNBUFFERED` are one word each and remove the entire class of loss for that path. Then make the harness prove what it got, with a terminator record and an assertion on the last index, so a truncated tail reads as truncated instead of absent.

The same blind retry shows up on the exit-status side, where a wrapper reports success for a process that failed — [the status is right and the log is gone](/posts/agent-tool-exit-status-false-success-2026/) is the other half of that story. When the crash is real and the log survived, [step replay after a crash](/posts/agent-crash-restart-step-replay-2026/) is the recovery question. When the harness cuts the evidence rather than the writer losing it, that is [truncated tool results](/posts/agent-tool-result-truncation-loss-2026/). And when the log exists but nothing is in it because the supervisor killed a silent turn, the trigger is the one in [the stall watchdog](/posts/local-agent-stall-watchdog-2026/); once the lines do exist, [where each tool keeps its logs](/posts/coding-agent-debug-logs-guide-2026/) is the map.

## Method and published files

One child script, one parent, sixty runs, three repetitions per cell, kill points at control-pipe ticks 40 and 250. The child, the runner, the full per-run matrix, the raw run records and the method note are published so the table can be re-run rather than believed:

- [child.py](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-stdout-buffer-crash-log-loss-2026/child.py) — the 300-line progress emitter with the control-pipe tick and the four log modes.
- [run_matrix.py](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-stdout-buffer-crash-log-loss-2026/run_matrix.py) — spawn, continuous drain, control-pipe kill, per-run record.
- [matrix.json](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-stdout-buffer-crash-log-loss-2026/matrix.json) — all 60 runs as structured records.
- [raw_runs.jsonl](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-stdout-buffer-crash-log-loss-2026/raw_runs.jsonl) — one JSON object per run, in execution order.
- [summary.json](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-stdout-buffer-crash-log-loss-2026/summary.json) — the per-cell aggregates used in the table above.
- [method.md](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-stdout-buffer-crash-log-loss-2026/method.md) — the fixture, the kill-point change and the deliberate limits.

To reproduce: run `python3 run_matrix.py --reps 3 --total 300 --out out/matrix.json --logdir logs` from that directory on a POSIX host. The pipe-resize cells need `fcntl.F_SETPIPE_SZ`; the rest of the matrix is independent of them.
