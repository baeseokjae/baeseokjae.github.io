# Method: fork-inherited lock hang (measured 2026-12-23, 16:25-16:29 UTC; probe re-run 2026-12-25, 00:26 UTC)

Host: Linux 7.0.0-1020-oracle aarch64, CPython 3.12.3 (/usr/bin/python3), 2 CPUs, ext4, TZ UTC.
Scripts: scripts/fork_lock_fixture.py (7.4 kB) + scripts/run_arms.py (1.5 kB) +
scripts/probe_logging_vs_own_lock.py (6.6 kB), stdlib only, no synthetic data files; every cell
runs in its own process inside the assigned TMPDIR.

Design. One parent process holds a module-global `threading.Lock` from a helper thread
(behind an Event, so the lock is provably held before the fork), then calls os.fork().
The child immediately tries to acquire that same lock with no timeout, so an inherited
locked mutex means it can never be released: the only thread that could release it does
not exist in the child. Each cell is launched by run_arms.py as a subprocess with a 25 s
external cap, and inside the cell the child is reaped with waitpid(WNOHANG) polling
against a 6 s deadline, then SIGKILLed. A deadlock therefore becomes an outcome record,
not a stuck runner. The child also arms faulthandler.dump_traceback_later(3 s) so a hang
leaves its own stack behind (this is what proves the child waits in lock.acquire rather
than anywhere else).

Arms (5 repetitions each, 50 cells): fork + lock held by another thread, blocking acquire;
same with non-blocking acquire (exit 3 = not acquired); fork + busy thread holding no lock;
fork with no threads (control); fork + lock held, child's first action sqlite3 create/insert;
fork + lock held, child's first action importing stdlib modules; spawn + lock held;
forkserver + lock held; spawn with no threads (control). Exit codes: 0 acquired, 3 not
acquired, 4 error. Each record's `stack_head` stores the first 400 characters of the child's
faulthandler dump, joined with " | ", so published dumps are heads of longer stacks.

Second, separate probe (scripts/probe_logging_vs_own_lock.py). Two sides, two trials each:

  logging_then_own_lock — the child writes one log line, flushes the handler, then blocks in
  LOCK.acquire() on the inherited own lock.
  logging_only — the child writes the same log line, flushes and exits 0.

Rows are in results/probe.jsonl, one JSON object per trial with side, trial, outcome, wall_s,
child_reported, child_log_line_present, stack_has_lock_wait, stack_head, child_deadline_s,
kernel, py and utc. Command:

    python3 probe_logging_vs_own_lock.py <outdir> <rows.jsonl>

The rows cited in the article come from a re-run on 2026-12-25T00:26:04Z-00:26:16Z on the
same host (Linux 7.0.0-1020-oracle, CPython 3.12.3), after the 2026-12-23 aggregate counters
in summary.json were found to have no retained per-trial rows. That re-run recorded:
own-lock side 2 of 2 hung (killed at 6.006 s and 6.007 s, child_reported null, log line
present in both, stack in the cell's LOCK.acquire); logging-only side 2 of 2 exited 0 in
0.023 s with the log line present in both. Absolute paths in stack_head are elided to
<PROBE> and <TMPDIR>; nothing else is altered.

Known defect, kept in the record rather than edited out: the logging arm
(`fork_logging_lock_held`, both the 6 s-handler pass and the 5 s-timeout rerun) does not
measure lock inheritance. The slow handler sits on the root logger, so it is also on the
path of the child's own logging call: every one of the ten cells stopped in `emit`, and the
fixture's `emit` is `time.sleep(60)` at line 198. The record's stack_head is truncated at
400 characters and stops inside logging/__init__.py before the sleep frame, so "the sleep is
where the child waits" is established from line 198 of the fixture, not from the stored
stack, and this note is the attribution the article uses.

One detail of that arm is unexplained, and the record keeps it as it was recorded. In pass 1
four of the five cells carry child_reported = 0 while outcome = hung at 6.005-6.017 s. The
published fixture cannot produce that state: the child writes its exit code to the pipe only
after child_fn() returns, so a cell that reported 0 had already returned from
child_first_log and cannot also be parked in emit for the full cap. A private author re-run
of the published fixture during this correction (five cells of this arm, 2026-12-25T00:26:54Z-
00:27:34Z, scratch only) produced five plain hangs with no child code, 5.008-5.019 s at the
arm's 5 s cap and the log line absent in all five; those five rows are an author check and
were not retained as a file. The cause of the pass-1 codes was not recovered and no attempt
is made to explain it here; the arm is discarded as unreliable for the lock claim in both
passes. The reason logging does not
deadlock was verified in CPython's own source (logging/__init__.py, "Prevent a held logging
lock from blocking a child from logging": register_at_fork(before=_acquireLock,
after_in_child=_after_at_fork_child_reinit_locks, after_in_parent=_releaseLock)) and in the
probe above, where the post-fork logging call completed in 0.023 s in 2 of 2 trials.

What these numbers are not: five repetitions per cell on one kernel and one interpreter
build, all forks taken from a single helper thread holding the lock on purpose. That arm
proves the locked-inherited state is reachable and deterministic; it is not a probability
estimate of how often a production supervisor forks at the wrong instant. No unassisted
arm was run, so no frequency claim may be made from this data.
