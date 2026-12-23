---
title: "Exit 141: When the Tool Call That Worked Reports Failure (2026)"
date: 2026-12-22T00:00:00+00:00
lastmod: 2026-12-22T00:00:00+00:00
tags:
  - agent harness
  - exit code 141
  - sigpipe
  - shell pipeline
  - pipefail
  - broken pipe
  - tool calls
  - coding agents
description: "A step pipes its output through head, the producer dies of SIGPIPE at 141, and one shell option decides whether the harness reads 0 or 141. Thirty-eight measured cells, the truncated log, and the retry that repeats the work."
cover:
  image: /images/agent-sigpipe-false-failure-2026.png
  alt: 'Two panels from a measured fixture: with pipefail off the same seq | head -n 1 pipeline reports 0 while PIPESTATUS shows [141 0]; with pipefail on it reports 141, so a step that produced exactly the requested output is reported as failed.'
  caption: 'Same kill, two numbers · fixture output on bash 5.2.21, not a product survey'
draft: false
schema: "schema-agent-sigpipe-false-failure-2026"
---

Your agent runs `seq 1 2000000 | head -n 1` because its instructions say to keep tool output small. It gets its line. The producer is killed before it finishes writing, and the pipeline reports `141` — the status a harness reads as "the command failed". The step that produced exactly the output it was asked for is now a failed step. If the harness retries on non-zero, the step runs again, and anything it had already written, committed or uploaded happens a second time.

This is the mirror image of the failure I measured three weeks ago, and the connection is not incidental. [That article](/posts/agent-tool-exit-status-false-success-2026/) measured a pipeline whose command fails and whose harness is told `0` because the last element of the pipeline was `tail`; its first recommendation is `set -o pipefail`. This article measures the same option working correctly and producing the opposite misreport: a step that succeeded is reported as failed, with a status that a retry policy cannot tell apart from a real command failure. If you have already taken that advice, you have turned on the mechanism described here. Nothing in the earlier article is wrong — its "What pipefail fixes, and the three things it does not" section lists three shapes, and this false-failure direction is not one of them.

The measurements come from a fixture that crosses five producers with four consumers and two shell settings: thirty-eight recorded cells, plus twenty-four repeat runs, six runs of a `tee` capture arm and four runs of a retry arm, executed on one two-CPU Linux host with bash 5.2.21, GNU coreutils 9.4 and CPython 3.12.3. No coding agent, harness or vendor product was executed, so nothing below is a claim about a named product's internals; it is a measurement of the shell behaviour every one of them sits on. Every cell took under five seconds, and eighteen of the thirty-eight finished in under a tenth of a second; the raw records are published so you can check the arithmetic.

## What the shell actually reports

The mechanism is two lines of the bash manual. [Bash's `set` builtin](https://www.gnu.org/software/bash/manual/html_node/The-Set-Builtin.html) defines `pipefail`: "If set, the return value of a pipeline is the value of the last (rightmost) command to exit with a non-zero status, or zero if all commands in the pipeline exit successfully. This option is disabled by default." With it unset, the return value is the last command's — the consumer's. [Bash's Pipelines section](https://www.gnu.org/software/bash/manual/html_node/Pipelines.html) adds the part that matters for a harness: "If a pipeline is not executed asynchronously, the shell waits for all commands in the pipeline to complete." The shell waits for the producer, knows how it died, and still hands the caller one number.

The number itself is a convention, not a syscall result. [signal(7)](https://man7.org/linux/man-pages/man7/signal.7.html) lists `SIGPIPE` as signal 13, "Broken pipe: write to pipe with no readers", and the 128+N convention turns that into 141. [The coreutils manual](https://www.gnu.org/software/coreutils/manual/html_node/head-invocation.html) describes what `head` does: "head prints the first part (10 lines by default) of each file", and "it reads from standard input if no files are given". Reading forty lines and exiting is the whole job. The consumer is not misbehaving; the producer is not failing; the pipeline status is simply reporting the wrong element's fate.

## Thirty-eight cells: same pipeline, two numbers

Each cell ran one producer through one consumer inside a generated bash script, with the whole pipeline's stdout and stderr redirected to files, and printed the shell's `$?` together with `${PIPESTATUS[@]}` so the per-element wait statuses survived. The producers were `seq 1 2000000`, `yes rockb-payload-line`, `python3 py_producer.py 2000000` (a loop printing numbered lines, last line `SENTINEL-END`), `grep -r ROCKBTOKEN` over a 24 MiB tree of 48 files, and a side-effect producer that appends a line to a side file every 1,000 lines. The consumers were `head -n 1`, `head -n 40`, `grep -q -m1`, and `wc -l`. `yes | wc -l` was excluded because an unbounded producer never lets the consumer return.

| Producer | Consumer | pipefail off | pipefail on | PIPESTATUS (both settings) |
|---|---|---|---|---|
| `seq 1 2000000` | `head -n 1` | 0 | 141 | `[141 0]` |
| `seq 1 2000000` | `head -n 40` | 0 | 141 | `[141 0]` |
| `seq 1 2000000` | `grep -q -m1` | 0 | 141 | `[141 0]` |
| `yes rockb-payload-line` | `head -n 1` | 0 | 141 | `[141 0]` |
| `yes rockb-payload-line` | `head -n 40` | 0 | 141 | `[141 0]` |
| `yes rockb-payload-line` | `grep -q -m1` | 0 | 141 | `[141 0]` |
| `grep -r ROCKBTOKEN` | `head -n 1` | 0 | 141 | `[141 0]` |
| `grep -r ROCKBTOKEN` | `head -n 40` | 0 | 141 | `[141 0]` |
| `grep -r ROCKBTOKEN` | `grep -q -m1` | 0 | 141 | `[141 0]` |
| `python3 py_producer.py` | `head -n 1` | 0 | 1 | `[1 0]` |
| `python3 py_producer.py` | `head -n 40` | 0 | 1 | `[1 0]` on, `[120 0]` off |
| `python3 py_producer.py` | `grep -q -m1` | 0 | 120 | `[1 0]` off, `[120 0]` on |
| side-effect producer | `head -n 1` | 0 | 1 | `[1 0]` |
| side-effect producer | `head -n 40` | 0 | 1 | `[1 0]` |
| side-effect producer | `grep -q -m1` | 0 | 1 | `[120 0]` off, `[1 0]` on |

Eight more cells read to end of stream: `wc -l` against all four producers reported `0` under both settings with `PIPESTATUS [0 0]`, because no element exits early and nothing is left to kill.

Two numbers need reading carefully. First, `PIPESTATUS` is identical in both settings across the eighteen shell early-exit cells and the eight `wc -l` cells; it differs in only three of the twelve interpreter cells, and there only because the interpreter's own code moved between 1 and 120. The information about which process died of what signal exists in the shell in every one of these cells; `pipefail` only chooses whether it is what the pipeline returns. A wrapper that captures `${PIPESTATUS[@]}` can answer "did the producer die of a signal" at any time, and the pipeline status alone never can.

Second, the interpreter rows are not 141 at all, and the reason is one line of the Python documentation: [the `signal` module](https://docs.python.org/3/library/signal.html) states that "SIGPIPE is ignored (so write errors on pipes and sockets can be reported as ordinary Python exceptions)". A Python producer does not die of signal 13. It gets `BrokenPipeError: [Errno 32] Broken pipe`, and the interpreter exits 1 — or, in three of the twelve interpreter cells and in none of the twenty-four repeats, 120. I did not find a documented explanation for the 120, and the repeats show it is not stable, so treat the exact non-141 code as unspecified and the fact that it is non-zero as the finding.

## The cost you do not see: a traceback in a successful step's log

All twelve interpreter cells wrote a traceback to stderr: 170 bytes or 294 bytes of `Traceback (most recent call last)` ending in `BrokenPipeError: [Errno 32] Broken pipe`. Six of those twelve cells reported the pipeline as `0` — the step was a success — and still produced that traceback in the captured stderr.

That combination is worse than either failure mode alone. A harness whose log scanner greps for `Traceback`, `Error` or `Exception` will flag a step that exited successfully and produced exactly the requested output. A harness that classifies on the exit code alone will call it clean and leave the traceback in the artifact for the next reader, human or model, to find. Note that this only appears if the wrapper redirects the whole pipeline: an earlier version of my harness attached `2>` to the consumer only and silently dropped producer stderr, which is also what a naive wrapper does. The corrected harness redirects the pipeline, and every number here comes from it.

## The artifact ends mid-token, and the pipeline says the step worked

The second consequence is the file the step was supposed to leave behind. `producer | tee step.log | head -n 1` is a common shape: keep the full output in a log, show one line to the model. When the consumer exits, `tee` gets SIGPIPE on its next write, the producer is killed, and the log stops wherever the kill landed.

| Producer | pipefail | Reported | PIPESTATUS | Log bytes | Log ends on a line boundary | Last bytes |
|---|---|---|---|---|---|---|
| `seq` | off | 0 | `[141 141 0]` | 65,536 | no | `1277` |
| `seq` | on | 141 | `[141 141 0]` | 8,192 | no | `1860` |
| `grep -r` | off | 0 | `[141 141 0]` | 8,192 | no | `.../f012.txt:ROCKBTOKEN f` |
| `grep -r` | on | 141 | `[141 141 0]` | 65,536 | no | `/tmp` |
| `python3` | off | 0 | `[1 141 0]` | 8,210 | yes | `row 259 payload payload payload` |
| `python3` | on | 141 | `[120 141 0]` | 8,210 | yes | `row 259 payload payload payload` |

The size of the truncated log is not a property of the step; it is an artefact of how much had been flushed when the kill arrived, which is why the same command produced 8 KiB in one setting and 64 KiB in the other. And "no trailing newline" is the only signal in the file that it was cut. The Python rows are the exception in the strict sense — buffered writes landed on a line boundary in both of that producer's `tee` runs — so the honest claim is that truncation is certain and mid-line is common, not that it is universal. A reader who opens `step.log` and finds 260 lines ending at `row 259` has no way to know the step was supposed to produce 2,000,000 rows unless a sentinel was expected and is missing.

## The retry turns one step into two

The expensive part is what a harness does with `141`. A reasonable policy is "retry while rc != 0, up to three attempts". I ran that policy over `producer | head -n 40` with two producer shapes.

| Producer | pipefail | Attempts | Attempt reported | Side-file lines | Commits in throwaway repo |
|---|---|---|---|---|---|
| shell loop, appends every 500 lines | off | 1 | 0 | 0 | 0 |
| shell loop, appends every 500 lines | on | 3 | 141, 141, 141 | 0 | 0 |
| Python, appends and commits every 500 lines | off | 1 | 0 | 1 | 1 |
| Python, appends and commits every 500 lines | on | 3 | 1, 1, 1 | 3 | 4 |

Read the two shell rows as a control: with `head -n 40` the shell producer is killed before it reaches its first 500-line checkpoint, so nothing had happened yet and the retry harms nobody — it just burns two more attempts on a step that was already fine. The duplicate only appears once the producer got far enough to do the work before dying, which is what the Python rows model: one attempt and one commit under `pipefail` off, three attempts, three side-file lines and four commits under `pipefail` on. In the fixture the side effect is a line in a file and a commit in a throwaway repository. In a real step it is the migration, the upload, the email, the cache invalidation — the class of side effects [the retry article](/posts/agent-tool-retry-duplicate-side-effects-2026/) exists to prevent, here triggered by a policy that is behaving exactly as written.

## Where the number came from, and what the consumer changed

The threshold decides whether you ever meet this. `head -n 1` on a producer that finishes in under a pipe-buffer's worth of bytes produces no SIGPIPE at all, because there is nothing left to write when the reader leaves. That is why `wc -l` is in the matrix: it reads to end of stream, so it reports `0` in all eight of its cells, under both settings, with `PIPESTATUS [0 0]`. The bug appears only on the large outputs the pipe was added to tame — the ones big enough that the producer is still writing when the consumer stops reading.

Nothing in this measurement distinguishes a harness that chose a small output budget from one that pipes to `head` because a prompt told it to. That distinction belongs to [the truncation article](/posts/agent-tool-result-truncation-loss-2026/), where the budget itself is the subject; here the loss comes from a process that was killed while writing, and the status channel is the thing that misreports it. A sibling shape is a tool blocked reading stdin that nobody writes to — [the same pipe pair seen from the other end](/posts/agent-tool-interactive-prompt-hang-2026/) — and a third is a killed parent leaving a live child, where [the status describes the parent while the child keeps working](/posts/agent-tool-timeout-orphan-process-2026/). All three end with a status the harness has to interpret rather than trust.

## The rule a harness needs

Three cases collapse into one integer in every shell above, and a harness that keeps only the integer cannot separate them: the command failed; the command succeeded but the consumer stopped reading; the reader went away mid-write and the producer was killed. The following follows from the cells, and each item is checkable in the records.

Never classify `128+N` as "the command failed" without reading the element statuses. In the nine pipefail-off early-exit cells the pipeline reported `0` while `PIPESTATUS` reported the producer's `141`; in the nine pipefail-on cells it reported `141`, which is the producer's signal death and not the step's outcome. Neither number tells you whether the work was done. If your wrapper cannot capture the per-element array, capture it from a generated script rather than an inline `eval` string, so the array survives quoting.

Treat "the consumer exited first" as a distinct classification, not an error. `PIPESTATUS` distinguishes it in one comparison: if the consumer's status is 0 and the producer's is 141, the step produced what was asked and the producer was cut off. That is a success with a caveat, and the caveat is the artifact.

Avoid `| head` inside the step; limit the output in the tool wrapper. A tool-side limit truncates a copy and leaves the producing process to finish, which is why the `wc -l` cells never show the fault. The pipe is the thing that kills, and it is usually not what the reader wanted — a tool-level cap, an explicit `-n` count on the command itself, or a `head` applied at the harness layer all avoid it. If you must keep the log, put the sentinel last and check for it; a captured file that lacks the sentinel is a truncated file, and no status code will tell you that.

For a Python producer, close the output and exit 0. `sys.stdout.close()` inside a `try/finally` after `flush()`, or writing through a wrapper that swallows `BrokenPipeError`, turns the same early exit into a clean exit — the work succeeded, and the traceback was only the interpreter tidying up a socket that had already been read.

Finally, order the retry: if the pipeline's non-zero status may be a producer signal, check the per-element array before retrying, and make retries idempotent for the side effects you cannot check. The duplicate in the table above cost one commit per attempt; the retry policy itself was not wrong, it was given a status it could not interpret.

## Limits

Single host, single kernel, two CPUs: bash 5.2.21 on Linux aarch64 with coreutils 9.4 and CPython 3.12.3. One trial per matrix cell, with twenty-four repeats only for the interpreter pairs, which is why the 120 exit code is described as unstable rather than characterised. The grep tree is 24 MiB rather than the 200 MB the plan named, to stay inside the fixture cap; the arm's purpose — a producer still writing when the consumer exits — holds at that size, and it produced `141` in every cell. The retry arm uses a shell loop and a throwaway git repository as a stand-in for a harness and for a real side effect; I did not run a harness, and the retry table is a model of the policy, not a measurement of any product. The `tee` arm's Python rows did not truncate mid-line, which is reported above rather than averaged away.

## Reproducing it

The four records behind the tables are published: [the cell matrix](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-sigpipe-false-failure-2026/cells.json), [the repeat runs](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-sigpipe-false-failure-2026/repeats.json), [the tee arm](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-sigpipe-false-failure-2026/tee_arm.json), [the retry arm](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-sigpipe-false-failure-2026/retry_arm.json), with [the method](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-sigpipe-false-failure-2026/method.md) and [the host inventory](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-sigpipe-false-failure-2026/env.json). The per-cell harness script itself was not kept, so the smallest honest reproduction is the twelve-line script below, which I wrote and ran on the same host while finishing this article: it reproduces the two headline numbers of the first table and the traceback of the third section, and nothing else.

```bash
#!/bin/bash
# bash repro_core.sh            -> reported=0   pipestatus=[141 0]
# bash repro_core.sh pipefail   -> reported=141 pipestatus=[141 0]
[ "${1:-}" = pipefail ] && set -o pipefail
exec 3>&1
exec >out.txt 2>err.txt
seq 1 2000000 | head -n 1
printf 'reported=%s pipestatus=[%s] out_bytes=%s\n' \
  "$?" "${PIPESTATUS[*]}" "$(wc -c <out.txt)" >&3
```

That script is [published too](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-sigpipe-false-failure-2026/repro_core.sh). Swap the producer for `python3 -c 'import sys; [sys.stdout.write("row %d payload\n" % i) for i in range(2000000)]'` and `err.txt` ends with `BrokenPipeError: [Errno 32] Broken pipe` while the pipeline reports `0` with `pipefail` off. Two things to keep in mind when you run it: `exec >` must cover the whole pipeline, or the producer's stderr is lost, and `head -n 1` on a fast producer can finish before the pipe fills, in which case no `141` appears at all — that is the threshold, not a failed experiment.

If you maintain a harness, the actionable version of this article is one check: read the per-element statuses, and do not let a single integer decide that a step failed when its consumer exited 0.
