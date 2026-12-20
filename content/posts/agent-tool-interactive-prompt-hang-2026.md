---
title: "The Tool Call That Waits Forever: stdin Inheritance, /dev/tty, and Three Outcomes of One Prompt (2026)"
date: 2026-12-19T00:00:00+00:00
lastmod: 2026-12-19T00:00:00+00:00
tags:
  - agent harness
  - subprocess
  - stdin
  - controlling terminal
  - tool calls
  - coding agents
  - timeouts
  - reliability
description: "A command that wants a human fails three different ways depending on what sits on fd 0. 75 trials on one Linux host: 30 blocked to the budget, 15 died with ENXIO, 30 exited 0 with nothing. The matrix, the descriptor policy, and a watchdog that names the failure."
cover:
  image: /images/agent-tool-interactive-prompt-hang-2026.png
  alt: 'Grid of the measured 15 cells: five stdin shapes (inherited, held pipe, /dev/null, tty with /dev/null, tty with the terminal) against three commands (reads stdin, bash read, opens /dev/tty), five trials each on one Linux host. Red cells are the 30 trials blocked to the 2-second budget, amber cells are the 30 that exited 0 with empty output, and blue cells are the 15 that exited 6 with ENXIO.'
  caption: 'Same prompt, three descriptors · fixture output, not a product survey'
draft: false
schema: "schema-agent-tool-interactive-prompt-hang-2026"
---

An agent runs `git push`, and git wants a password. Or `ssh host` and ssh wants a host key confirmed, or `apt-get install` and apt wants a `[Y/n]`, or a build script that calls `read -r answer`. Nothing in the tool call says a human is required. What happens next is decided by a file descriptor the harness never looked at, and on one Linux host those choices produced three completely different failures for the same intent: a child blocked in `read(0)` until something outside killed it, a child that exited 0 having done nothing, and a child that died with `No such device or address` from a command the agent cannot fix.

This article measures that split rather than asserting it. One driver, three child commands, five stdin shapes, two controlling-terminal conditions, five trials each: 75 runs at a 2-second budget, plus a nine-run supplementary shape for the Python `subprocess` PIPE case. Every row is in the published matrix. No git, ssh, package manager or credential helper was invoked, and no network or model was used, so nothing here is a claim about how a named vendor's harness behaves; it is a measurement of the kernel and stdlib behaviour every harness sits on.

## What a child inherits on fd 0

A spawned command gets three descriptors, and the harness decides all three. fd 0 is the one that decides whether an interactive prompt can be answered, ignored or hidden, and the five shapes below are the ones that real supervisors emit.

| Shape | fd 0 | Controlling terminal | Where a harness produces it |
|---|---|---|---|
| S1 inherited | the supervisor's own stdin | no | `Popen(cmd)` with no `stdin` argument, parent started from cron, systemd or a CI runner |
| S2 held pipe | read end of a pipe the supervisor keeps open and never writes | no | a supervisor that creates a pipe for the child and writes only when it has something to say |
| S3 devnull | `/dev/null` | no | `stdin=subprocess.DEVNULL`, the common non-interactive default |
| S4 tty + devnull | `/dev/null` | yes | a pty-based runner (`script(1)`, `docker run -t`, tmux, `pexpect`) that still redirects fd 0 |
| S5 tty terminal | the pty slave | yes | the same pty runner with fd 0 left on the terminal |

The three commands are deliberately small and self-contained: a Python child that calls `readline()` on stdin, `/bin/bash -c 'read -r line; echo "READ_OK:$line"'`, and a Python child that opens `/dev/tty`, writes `Password: ` and reads one line back. They cover the three ways a program can ask for input: read stdin, use the shell's `read`, and bypass stdin entirely by opening the terminal.

## The matrix: 15 cells, 75 trials, three outcomes

Everything below was measured on one host — Linux 7.0.0-1020-oracle, aarch64, CPython 3.12.13, `/bin/bash` — with a 2.0 s budget per trial on 2026-12-19 between 06:14 and 06:15 UTC. The driver's own stdin was `/dev/null`, which matters for shape S1 and is why that shape is an empty success here rather than a hang.

| Cell | stdin → EOF | bash `read` | `/dev/tty` prompt |
|---|---|---|---|
| S1 inherited | exit 0, 18 B | exit 0, 9 B | exit 6, ENXIO |
| S2 held pipe | **blocked 2.002–2.005 s**, 0 B / 0 B, `anon_pipe_read` | **blocked**, 0 B / 0 B | exit 6, ENXIO |
| S3 devnull | exit 0, 18 B | exit 0, 9 B | exit 6, ENXIO |
| S4 tty + devnull | exit 0, 18 B | exit 0, 9 B | **blocked 2.006–2.009 s**, pty got `Password: ` |
| S5 tty terminal | **blocked 2.009–2.012 s**, nothing anywhere | **blocked**, nothing anywhere | **blocked**, pty got `Password: ` |

The totals are 30 blocked, 30 exit 0, 15 exit 6, from 75 trials. Every blocked trial consumed the whole budget: blocked runs ended between 2.002 and 2.016 s, completed runs between 0.004 and 0.120 s. The two wchan values distinguish the blocking cells — `anon_pipe_read` when fd 0 is a pipe, `wait_woken` when fd 0 is a pseudo-terminal. The byte counts in the success cells are the fixture's own instrumentation (`STDIN_EOF_BYTES=0`, `READ_OK:`); a real command in that shape would print nothing at all.

One further shape sits outside those 15 cells and outside the 75 trials, so it is not in the table: `subprocess.run(stdin=subprocess.PIPE)`, measured separately at three trials per command — nine runs, from `pipe_stdin_supplement.json`. It reads EOF instead of blocking, and it gets its own section below.

## Outcome one: it blocks, and only the run timeout ends it

Shape S2 is the one that burns a run. The supervisor creates a pipe, hands the read end to the child, and keeps the write end — which is exactly what any harness does that writes to a child on demand. If nothing is ever written and the write end is never closed, the child's `read(0)` has no reason to return. All five trials of both stdin-reading commands sat in `anon_pipe_read` for the full 2.002–2.005 s with zero bytes on stdout and zero on stderr, and the process state was `S`.

A 2-second budget is a measurement of the first two seconds, not of the block's length; the block ends when the parent writes, closes, or kills. In a harness without a per-tool deadline, that is the outer run timeout, and the retry then buys the same wait again. That is the failure mode covered in [what a tool timeout kills](/posts/agent-tool-timeout-orphan-process-2026/), which is the page a reader usually reaches first: by the time a timeout fires, three of its five wrapper shapes left a live descendant holding a port. Here the process is not leaking — it is waiting, politely, for input that does not exist.

Shape S5 is worse, because fd 0 is the terminal and the pipe is not involved at all. Both silent commands blocked there too — 2.005–2.011 s for the bash `read`, 2.009–2.012 s for stdin — and the record has nothing to show for it: zero bytes on stdout, zero on stderr, zero on the pty. A reviewer opening that trajectory later sees a step that started and never ended, with no output to explain it.

## Outcome two: it exits 0 and the step looks done

With `/dev/null` on fd 0, the same two commands read EOF immediately and exit 0 — 18 bytes and 9 bytes of the fixture's own bookkeeping, then a clean status. A harness that treats `returncode == 0` as success records a completed step with an empty result, which is the quietest of the three failures and the one most likely to survive review, because there is nothing to review.

This is not the same defect as output produced and then cut, which is [the truncation case](/posts/agent-tool-result-truncation-loss-2026/), and it is not the masked exit status covered in [the false-success pipeline case](/posts/agent-tool-exit-status-false-success-2026/). In both of those, something went wrong on the way out. Here the exit path is fine: nothing was ever produced, because the command treated EOF as a complete answer. The distinction matters for detection — a truncation check looks at the last line, a status check looks at the integer, and neither looks at whether the command ever asked a question.

The scope of this cell is a command class, not all commands. It requires a command that treats EOF as a complete input: a `while read` loop over stdin, a `cat`-like filter, `git` reading a commit message with editor off, a script that reads until EOF. A command that requires a non-empty line, or loops until it sees a sentinel, would do something else — the empty-success result is a property of the command's input handling, and each command has to be classified on its own.

## Outcome three: ENXIO, from a command nobody can fix

The `/dev/tty` arm failed in every shape that had no controlling terminal — S1, S2 and S3 at five trials each, plus the three supplementary `subprocess.run(stdin=PIPE)` trials — exiting 6 with the same 68-byte line on stderr:

```
DEVTTY_OPEN_FAILED errno=6 name=ENXIO msg=No such device or address
```

The mechanism is documented in two places that fit together. [tty(4)](https://man7.org/linux/man-pages/man4/tty.4.html) defines the file: `/dev/tty` is "a synonym for the controlling terminal of a process, if any". [open(2)](https://man7.org/linux/man-pages/man2/open.2.html) defines the failure: ENXIO is returned when "the file is a device special file and no corresponding device exists". Combine them and the sentence is: opening `/dev/tty` asks for the controlling terminal, and a process with no controlling terminal has no such device. What fd 0 contains is irrelevant, which the matrix shows directly — the held pipe and `/dev/null` produce the identical ENXIO.

That is why this outcome is the most confusing to read. The agent sees an errno 6 from a command it did not write, in a shape it did not choose, and the error names a device rather than a missing capability. The useful response is not to retry; it is to recognise that the command wanted a terminal and decide whether the harness should provide one, or whether the command should have been run with a switch that stops it asking.

## The cell that surprises: a controlling terminal plus redirected stdin

Shape S4 attaches a controlling terminal to the child with `setsid()` and `TIOCSCTTY` on a pty slave, then still points fd 0 at `/dev/null`. The intuition is that redirecting stdin suppresses the prompt. It does not: in all five trials the child wrote `Password: ` to the terminal — captured verbatim from the pty master, 10 bytes — and then blocked until the budget expired at 2.006–2.009 s.

[The TIOCSCTTY page](https://man7.org/linux/man-pages/man2/TIOCSCTTY.2const.html) explains why the shape is available to a harness at all: the ioctl makes a terminal the controlling terminal of the calling process, and "the calling process must be a session leader and not have a controlling terminal already". A pty runner that starts each command in its own session and attaches the slave satisfies both conditions without privileges — the construction this fixture uses. Which of `script`, container `-t`, tmux or `pexpect` does exactly that, and in which mode, is not measured here; those names in the shape table are analogues of the mechanism, not product behaviour claims.

So the split is complete. Redirecting stdin decides what a command that reads stdin sees. It decides nothing about a command that opens `/dev/tty`, because that call bypasses fd 0 entirely — and the same is true of credential prompts written specifically to survive a piped stdin. Reading stdin as a *feature* is a different story, and [the stdin-driven CLI review](/posts/clai-ai-command-line-stdin-llm/) shows the same descriptor used on purpose; the defect here is that nothing on the harness side ever looks at which of the two it is.

## The shape that is not a hang

One common belief is worth correcting with data, because it sends people to the wrong fix: `subprocess.run(cmd, stdin=subprocess.PIPE)` is not a hang shape. The supplementary fixture ran it three times per command, nine trials total, and every stdin-reading trial read EOF and exited 0 — 18 and 9 bytes of fixture output, no blocking.

The reason is in the API, not the kernel: `subprocess.run` without `input=` closes the pipe it handed the child, so the child's read returns 0. The hang requires the parent to keep the write end open, which is a hand-rolled `Popen(stdin=PIPE)` that never writes and never closes — shape S2. `subprocess.PIPE` is therefore a version-sensitive observation about this stdlib rather than a documented guarantee, and the distinction between "asked for a pipe" and "kept the pipe open" is the whole difference between an empty success and a dead run.

## Three controls the matrix supports

**Per-command non-interactive switches, not one global variable.** There is no universal "don't prompt" environment variable, because the prompt is produced by the command. [git's documentation](https://git-scm.com/docs/git) gives one for git: if `GIT_TERMINAL_PROMPT` "is set to false, git will not prompt on the terminal (e.g., when asking for HTTP authentication)". [ssh_config(5)](https://man7.org/linux/man-pages/man5/ssh_config.5.html) gives one for ssh: with `BatchMode yes`, "user interaction such as password prompts and host key confirmation requests will be disabled. This option is useful in scripts and other batch jobs where no user is present". Both are read from the configuration of the tool that asks, so the fix is a per-command table in the harness — this command gets `GIT_TERMINAL_PROMPT=0`, that one gets `-o BatchMode=yes`, a package manager gets its `--yes` or `--no-input` — plus a test for each entry. A single exported variable covers neither of these two, and it certainly does not cover a script that calls `read`.

**An explicit descriptor policy rather than an inherited fd 0.** The matrix says the choice is not cosmetic: inherited fd 0, `/dev/null` and a held pipe produce three different verdicts for the same command. So the wrapper should decide, in code, what fd 0 is for every child — `/dev/null` for commands that must never wait, a pipe only when the harness writes to it and closes it, a controlling terminal only when the command is genuinely allowed to prompt — and assert the decision in a test. That is the same discipline as the explicit descriptor accounting in [the descriptor-exhaustion page](/posts/agent-tool-file-descriptor-exhaustion-2026/), applied to input instead of count.

**A watchdog that names the failure instead of waiting for the deadline.** A step that is blocked in `read` and a step that is compiling look identical from outside until the deadline. The difference is observable: no bytes on any channel plus a process blocked in read, or a last output that ends in a prompt. A watchdog can fail on either and return a name rather than a timeout.

```python
# inside the tool runner, after the child is spawned on a pty or a pipe
if now - last_output_at >= tool_budget and proc.poll() is None:
    if saw_output and PROMPT.search(last_line):          # "Password: ", "[y/N] ", "Overwrite?"
        return ToolError("PROMPT_UNANSWERED", last_line) # a human was asked; none exists
    return ToolError("SILENT_INPUT_BLOCK", wchan(proc))  # blocked in read, nothing emitted
```

The published watchdog is a working version of that idea: it spawns the command on a pty with the controlling terminal attached, watches the master for bytes, and fails with `SILENT_INPUT_BLOCK` or `PROMPT_UNANSWERED` when nothing arrives for the budget. Five runs against the same fixture: the pty plus `stdin` command returned `SILENT_INPUT_BLOCK` at 2.015 s with `wchan=wait_woken`, the bash `read` command the same at 2.007 s, the `/dev/tty` command `PROMPT_UNANSWERED` at 2.052 s with the captured prompt, and the two `/dev/null` control runs finished in 0.041 s — the child exited 0 in one and 6 in the other — so neither came near the budget. That pair is also where the script's own limit shows. In the `/dev/null` shape it sets `stdout=PIPE, stderr=STDOUT` and never drains that pipe, so it records `OK` for both, captures neither the child's stderr nor its failure, and returns exit 0 even when the child exited 6. The ENXIO name in this article therefore comes from the command's own stderr in the matrix rows above, not from the watchdog; naming a non-zero child would mean draining the pipe first, which this version does not do.

The distinction that makes this worth writing is the third control: a watchdog turns an outer deadline — say, 40 minutes, an illustrative figure rather than one measured here — into a two-second failure with a cause. The retry path that follows a killed step is a separate cost, covered in [what a retry after a crash inherits](/posts/agent-crash-restart-step-replay-2026/), and the pipe that a child writes to — the same kernel object from the other side — is [the MCP stdio lifecycle](/posts/mcp-stdio-transport-lifecycle-2026/).

## What this fixture cannot tell you

- One host, one kernel, one stdlib, one shell: Linux 7.0.0-1020-oracle on aarch64, CPython 3.12.13, bash. The `/dev/tty` arms rest on this kernel's behaviour plus documented semantics, not on a second-host reproduction.
- The 15 cells were chosen, not sampled. Nothing here supports a rate such as "x% of tool calls hang", and no such number is offered.
- The 2-second budget measures the first two seconds of a block, not its duration. The block is unbounded only because the fixture never writes and never closes.
- The empty-success cell is command-class specific: it needs a command that treats EOF as a complete input, and the commands that do are named rather than generalised.
- No credential helper, network or real git/ssh invocation was exercised. The prompts are the fixture's own strings; the two switches are cited from primary documentation, not demonstrated end to end.
- Shape S2's pipe is created by the fixture for the child, which is what a supervisor that writes on demand does. It is deliberately distinguished from the stdlib `stdin=PIPE` shape, which was measured separately and does not block.

## Six questions for your own harness

- What is on fd 0 for a spawned step — inherited, `/dev/null`, a pipe the harness holds, or a terminal? If the answer is "whatever we inherit", the outcome depends on where the agent was started.
- Can the child get a controlling terminal? If yes, redirecting stdin buys nothing for commands that open `/dev/tty`.
- Does the success rule read the exit status alone? An exit 0 with no output is a completed step in most harnesses, and it can mean the command read EOF and did nothing.
- Which commands in your tool table get an explicit non-interactive switch, and where is that table tested? `GIT_TERMINAL_PROMPT=0` and `ssh -o BatchMode=yes` are two entries, not a policy.
- Does the per-tool deadline distinguish "no output yet" from "blocked in read"? Without that, every hung prompt costs the full deadline, twice with the retry.
- When a step fails this way, does the error name the cause — prompt unanswered, input blocked, device missing — or does it say only that the step timed out?

## Sources, files and how to re-run it

Five primary sources were re-opened over HTTPS on 2026-12-19 and are linked where used: [git's environment variables](https://git-scm.com/docs/git) (HTTP 200, 245,166 bytes, 06:22Z), [ssh_config(5)](https://man7.org/linux/man-pages/man5/ssh_config.5.html) (200, 93,262 bytes, 06:22Z), [tty(4)](https://man7.org/linux/man-pages/man4/tty.4.html) (200, 8,953 bytes, 06:22Z), [open(2)](https://man7.org/linux/man-pages/man2/open.2.html) (200, 76,642 bytes, 06:22Z) and [TIOCSCTTY(2const)](https://man7.org/linux/man-pages/man2/TIOCSCTTY.2const.html) (200, 8,928 bytes, 06:22Z).

The fixture is stdlib-only and needs no network, credentials, model or GPU. It runs in about a minute: [`driver.py`](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-tool-interactive-prompt-hang-2026/driver.py) writes [the 75-row matrix](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-tool-interactive-prompt-hang-2026/matrix.csv) and [the per-trial JSON](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-tool-interactive-prompt-hang-2026/probe.json), [the supplement](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-tool-interactive-prompt-hang-2026/supplement_pipe_stdin.py) writes [the PIPE result](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-tool-interactive-prompt-hang-2026/pipe_stdin_supplement.json), and [`prompt_watchdog.py`](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-tool-interactive-prompt-hang-2026/prompt_watchdog.py) produced [the five watchdog runs](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-tool-interactive-prompt-hang-2026/prompt_watchdog_result.json). The child program they drive is [`child.py`](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-tool-interactive-prompt-hang-2026/child.py), and [the method](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-tool-interactive-prompt-hang-2026/method.md) records the environment, the cell list and the two places where the observed result was worse than the plan predicted.

Reproduce with `python3 driver.py` and `python3 supplement_pipe_stdin.py` in that directory, then `python3 prompt_watchdog.py --shape tty -- python3 child.py stdin` and watch it exit 3 in two seconds instead of hanging.
