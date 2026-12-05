---
title: "Agent tool exit code 0 after a failed build: why the pipe hides it"
date: 2026-12-04T00:00:00+00:00
lastmod: 2026-12-04T00:00:00+00:00
tags:
  - agent harness
  - exit codes
  - shell pipeline
  - bash
  - tool calls
  - coding agents
  - reliability
  - pipefail
description: "A step exits 3, the harness is told 0, and the plan continues. Sixteen wrapper shapes agents emit were measured on one host: ten misreport. Here is the mechanism, the matrix, and a wrapper that cannot pass a failed step."
cover:
  image: /images/agent-tool-exit-status-false-success-2026.png
  alt: 'Diagram of a measured 16-shape fixture: the wrapped command exits 3 in every row, but ten shapes (tee, tail, head, grep -c, background, || true, ; echo, set -e with a pipe, timeout wrapping a pipe, venv prefix with a pipe) report exit 0 to the harness, while six (bare command, two redirections, pipefail, pipefail inside bash -c, subprocess.run without a shell) report exit 3.'
  caption: 'Same failing command, sixteen wrappers · fixture output, not a product survey'
draft: false
schema: "schema-agent-tool-exit-status-false-success-2026"
---

Your agent runs the build as `npm run build 2>&1 | tail -40` to keep the tool result small. The build fails. Forty lines of stack trace sit in the output the model reads. The harness records the step as successful, because in a shell pipeline the exit status belongs to the last element, and `tail` exited 0. The agent moves on to test, migrate, and deploy steps that were built on a build that never happened. Nothing raises, so no retry fires; the monitor that would have caught it reads the same wrong number.

This article is about that channel — not about what the agent decides, but about how the harness learns whether the step worked, and what happens when the answer is wrong in the permissive direction. The measurements below come from a CPU-only fixture that runs one command, which exits 3, through sixteen shell shapes that agents and harnesses actually emit. Ten of the sixteen reported success. No coding agent, harness or vendor product was run, so nothing here is a claim about any named product's internals; it is a measurement of the shell behaviour every one of them sits on. The fixture runs in a few seconds on one machine, and the scripts are published so you can repeat the matrix on your own shell.

## The step failed and the harness was told it succeeded

The defect is one sentence in the shell standard. [The Open Group Base Specifications, Issue 8 (IEEE Std 1003.1-2024), section 2.9.2](https://pubs.opengroup.org/onlinepubs/9799919799/utilities/V3_chap02.html) states the exit status of a pipeline: with the `pipefail` option disabled, it is "the exit status of the last (rightmost) command specified in the pipeline". That is the whole mechanism. `tail`, `head`, `tee` and `grep` are ordinary commands that do their own job correctly; the pipeline's status is the filter's, not the producer's.

The same section gives the alternative: with `pipefail` enabled, the status is "zero, if all commands in the pipeline returned an exit status of 0; otherwise, the exit status of the last (rightmost) command specified in the pipeline that returned a non-zero exit status." And 2.9.3.3 shows why the `a; b` shape is also a trap: the status of an AND list "shall be the exit status of the last command that is executed in the list", so a trailing `; echo done` answers for the step.

The client side makes this concrete rather than theoretical. [Python's `subprocess` documentation](https://docs.python.org/3/library/subprocess.html), under `Popen.returncode`, warns that with `shell=True` "the return code reflects the exit status of the shell itself (e.g. /bin/sh), which may map signals to codes such as 128+N". A harness that shells out and stores that integer has stored the pipeline's status — the filter's status — and has no second channel in which to notice. The structured tool result it returns is that integer, and every consumer downstream inherits it. If you are wiring a hosted shell instead of a local one, the same contract is described from the platform side in [the hosted shell and apply_patch guide](/posts/openai-hosted-shell-apply-patch-guide-2026/); this article is about the client-side number that contract returns.

## Ten of sixteen wrapper shapes reported success

The fixture wraps one command that writes `Traceback: build failed` to stderr and exits 3, then records what the shell reported, whether a harness rule of the form `ok = returncode == 0` would have marked the step successful, whether the step's declared artifact existed, and how many bytes of the failure text survived in the output the harness would read. The command lives in a fixture file rather than an inline one-liner on purpose: inline quoting inside `bash -c '...'` mangles the shape and silently changes what is measured.

| Wrapper shape | Command | Reported | Log has error | Artifact present |
|---|---|---|---|---|
| tee | `cmd 2>&1 \| tee log.txt` | 0 | yes | yes |
| tail | `cmd 2>&1 \| tail -5` | 0 | yes | no |
| head | `cmd 2>&1 \| head -1` | 0 | yes | no |
| grep -c | `cmd 2>&1 \| grep -c Traceback` | 0 | no | no |
| background | `cmd &` | 0 | no | no |
| or-true | `cmd \|\| true` | 0 | no | no |
| semicolon-echo | `cmd; echo done` | 0 | no | no |
| set -e + pipe | `set -e; cmd 2>&1 \| tee log.txt` | 0 | yes | yes |
| timeout wrap | `timeout 30 bash -c 'cmd \| tee'` | 0 | yes | yes |
| venv prefix + pipe | `VENV=... cmd 2>&1 \| tee` | 0 | yes | yes |
| bare | `cmd` | 3 | no | no |
| redirect both | `cmd > log.txt 2>&1` | 3 | yes | yes |
| stdout only | `cmd > log.txt` | 3 | no | yes |
| pipefail | `set -o pipefail; cmd \| tee` | 3 | yes | yes |
| pipefail in bash -c | `bash -c 'set -o pipefail; cmd \| tee'` | 3 | yes | yes |
| no shell | `subprocess.run([...])` | 3 | yes | — |

Ten rows are wrong in the same direction: the harness was told 0 after the command had exited 3. The six that reported the truth are the bare command, both plain redirections, `pipefail` (directly and inside `bash -c`, which matters because agents often emit a wrapper inside a wrapper), and `subprocess.run` without a shell. The artifact column is the second half of the story: in the piped shapes that capture output to a log, the artifact exists because the log file exists, which is not the artifact the step was supposed to produce. The full per-row record, including elapsed time and the recovered-byte count, is the [raw matrix JSON](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-tool-exit-status-false-success-2026/status_matrix_result.json), and the [generator](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-tool-exit-status-false-success-2026/status_matrix.py) with its [fixture script](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-tool-exit-status-false-success-2026/run_step.sh) reproduce it.

This is a judgement sample of shapes, not a census, and the count is fixture-specific. What makes it worth reporting is the split: the shapes that fail are the ones added for readability, and the shape that would have been correct is the one an agent removes because raw output is too long.

## The log is right and the status is wrong, or the log is gone too

Six of the ten false-success shapes still delivered the failure text: `tee`, `tail`, `head`, `set -e` with a pipe, `timeout` wrapping a pipe, and a venv prefix with a pipe all wrote the traceback into the output the harness captured. That is the confusing case for a human reading a trajectory later — the evidence is present in the same tool result as a verdict that contradicts it, and a reviewer who reads the log sees nothing wrong until they look at the status field, which no one displays.

The other four lose the evidence as well, and they do it in ways that look tidy. `cmd &` returns the status of the job launch, so the shell answers 0 immediately and the failure is reaped by nobody. `cmd || true` exists precisely to suppress the status, which is fine when you know why you wrote it and fatal when a template writes it for you. `cmd; echo done` replaces the status with `echo`'s. `grep -c Traceback` is the most misleading of the four, because its status is a function of the log's wording rather than of the outcome: exit 0 when the pattern matched, which here means the command failed and said so.

[GNU grep's manual](https://www.gnu.org/software/grep/manual/html_node/Exit-Status.html) is explicit about what that number means: "Normally the exit status is 0 if a line is selected, 1 if no lines were selected, and 2 if an error occurred." It also documents a second, independent path from error to success — "if the -q or --quiet or --silent option is used and a line is selected, the exit status is 0 even if an error occurred". A harness that filters with grep has therefore made the step's verdict depend on whether the failure message happened to contain the string it searched for. Reword the error, and the same failing build flips from success to failure without any change in behaviour.

## It propagates: a five-step plan that never noticed

A single wrong status is a curiosity; the reason it matters is that the next step consumes it. The second fixture runs a five-step plan — lint, build, unit, migrate, package — where the build step is the same failing command and each step writes its declared artifact only if it runs to completion. Three shapes were measured.

| Shape | Steps reported successful | Steps whose artifact exists | Build step reported |
|---|---|---|---|
| bare | 4 of 5 | 4 of 5 | failed (3) |
| piped tee | 5 of 5 | 4 of 5 | success (0) |
| pipefail | 4 of 5 | 4 of 5 | failed (3) |

Under the piped shape the plan reported every step successful while the build artifact was absent at that step, and unit, migrate and package all proceeded on top of a build that never produced anything. The bare and pipefail shapes reported the build failure correctly and still ran all three downstream steps, because a status is only useful if the plan has a stop rule that reads it — an observation worth separating from the wrapper question, since it means fixing the status channel alone does not fix the plan. The end-state check is the third trap: `dist/app.tar` is absent after the failed build, but the package step later creates a `dist/app.tar` of its own, so a verification that runs only at the end of the plan passes. That is what the raw per-step trace shows, and it is why the wrapper below asserts the artifact per step rather than once at the end. The [plan trace JSON](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-tool-exit-status-false-success-2026/plan_runner_result.json) and the [plan runner](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-tool-exit-status-false-success-2026/plan_runner.py) carry the per-step rows.

## What `pipefail` fixes, and the three things it does not

`set -o pipefail` is the right first move and it is not a complete one. In the fixture it corrected every pipeline shape it was applied to, including a pipeline inside `bash -c`. It does nothing about `|| true`, a trailing `&`, or `; echo done`, because those forms never put the producer's status in the pipeline in the first place. It also does nothing about the artifact: `pipefail` tells you the command failed, and says nothing about whether a command that returned 0 did the work. And it is not inherited into a subshell an agent spawns without the option set, which is why the `bash -c '...'` control row exists.

Two smaller points from the same measurements belong here. `set -e` with a pipe never fires, because the pipeline's status is the filter's — `set_e_pipe` reported 0 in the matrix, so a plan relying on `set -e` for stop-on-error has the same hole as a plan relying on the status. And `timeout 30 bash -c '... | tee'` reports the status of `timeout`, which is the exit status of the `bash -c`, which is the filter's — a wrapper that looks like a safety net and passes the wrong number through it.

The failure classes this does not cover are worth naming so the boundary is clear: a step that hangs until killed, a step that exits 0 while writing the wrong artifact, and a step whose artifact is correct but too old. Those need separate checks; a status-plus-artifact wrapper will not catch them.

## A wrapper that can only be wrong in the safe direction

The fix is small enough to read. It runs the step itself, keeps the log short by filtering inside the pipeline where `pipefail` and `PIPESTATUS` are visible, and refuses to report ok unless the declared artifact exists.

```bash
#!/usr/bin/env bash
# run_status_wrapper.sh <step> <declared-artifact|-> <command...>
set -o pipefail
step=$1; artifact=$2; shift 2
log="$step.log"
"$@" 2>&1 | tail -n 40 | tee "$log"
status=${PIPESTATUS[0]}              # the producer, not tail or tee
[ "$status" -eq 0 ] || { echo "FAIL $step: exit $status (log $log)" >&2; exit "$status"; }
if [ "$artifact" != "-" ] && [ ! -e "$artifact" ]; then
  echo "FAIL $step: $artifact missing (log $log)" >&2; exit 1
fi
echo "OK $step"
```

Three cases were run against it: a failing command with a declared artifact returned 3 and printed the failing line; a passing command that wrote its artifact returned 0; a passing command that wrote nothing returned 1 with `FAIL package: dist/app.tar missing`. The same failing command behind `2>&1 | tail -n 5`, without the wrapper, returned 0 in the same session — that pair is the whole argument in two rows. The [wrapper](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-tool-exit-status-false-success-2026/run_status_wrapper.sh), the [case record](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-tool-exit-status-false-success-2026/wrapper_check_result.json) and the control row are published with the rest of the evidence.

Read the limit of this fix carefully, because it is the part people skip. The wrapper is only authoritative if its own exit status reaches the harness. If your harness appends a pipe to every command it runs — `bash run_status_wrapper.sh build dist/app.tar -- cmd | tail` — the harness has re-created the defect one level up, and the fix has to move inside the harness, where the pipe is added. The wrapper removes the defect from the command you write; it cannot remove it from a caller you do not control.

## What to check in your own harness this week

- Find the success rule. If it is `returncode == 0` or the moral equivalent, the rest of this list applies to you. In the fixture, that rule marked ten of sixteen shapes successful after the command had exited 3.
- Look at the emitted command strings, not the tool descriptions. A wrapper that adds `2>&1 | tail -N` for readability, a `|| true` in a template, or a trailing `&` in a background-step helper is the defect; the tool's documentation rarely shows it.
- Test the artefact, not the exit code alone. The plan fixture reported 5 of 5 successes while the build artifact was absent, and a final-state check passed because a later step wrote the same path.
- Check the stop rule separately. Both shapes that reported the build failure correctly still executed unit, migrate and package.
- Try the same plan on a second shell before trusting a fix, and record the shell version with the result. This matrix is bash 5.2.21 on aarch64; the rule is the standard's, but the shapes and the option inheritance are the shell's.

If you already have retries in place, the ordering matters: [duplicate side effects on retry](/posts/agent-tool-retry-duplicate-side-effects-2026/) is a different failure that starts where this one ends, and a retry policy that reads a false success never starts at all. The timeout path that produces the cancel status a wrapper then reports is covered in [the turn time budget](/posts/local-agent-turn-time-budget-2026/), and the same "the status is the only signal" problem appears at the other end of a tool call in [the MCP stdio lifecycle](/posts/mcp-stdio-transport-lifecycle-2026/). Verification products built on a `done` claim — [the adversarial verification skill](/posts/prove-it-adversarial-verification-skill/) and [CI diff verification](/posts/agentproof-ci-diff-verification-2026/) — sit one layer above this one, and [the debug-logs guide](/posts/coding-agent-debug-logs-guide-2026/) is where a reader usually arrives after the log looked fine.

## Questions this measurement answers

Does `set -e` stop the plan when the step is piped? No. The pipeline's status is the filter's, so `set -e` never sees a failure; the `set_e_pipe` row reported 0.

Is `set -o pipefail` enough? For the pipe, yes; for the plan, no. It does not cover `|| true`, a trailing `&`, or `; echo done`, and it never checks the artifact.

Is this bash-specific? The rightmost-command rule is in the published standard, not in bash, and the `pipefail` semantics quoted above are the standard's table. The measured fixture is bash 5.2.21; dash and zsh were not run here.

Does my agent framework already handle this? Unverified. No shipped harness was instrumented for this piece, so no claim is made about which product emits which shape or which one reads `PIPESTATUS`. The three checks in the previous section take a few minutes each and answer it for your own setup.

## Sources and methodology

Three remote primary sources were re-opened over HTTPS for this article, and each is linked where it is used: [the Open Group Base Specifications Issue 8, chapter 2](https://pubs.opengroup.org/onlinepubs/9799919799/utilities/V3_chap02.html) (retrieved 2026-12-04T07:16:40Z), [Python 3 subprocess documentation](https://docs.python.org/3/library/subprocess.html) (2026-12-04T07:16:40Z), and [GNU Grep 3.12 exit status](https://www.gnu.org/software/grep/manual/html_node/Exit-Status.html) (2026-12-04T07:16:41Z). The retrieval log with HTTP status, byte count and excerpt containment for each is the [source check record](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-tool-exit-status-false-success-2026/source_recheck_writer.json).

The fixture numbers are from one CPU-only host: GNU bash 5.2.21(1)-release on aarch64, GNU coreutils, Python 3.12.3, no model and no network, run on 2026-12-04 between 06:24 and 07:16 UTC. Sixteen shapes, one command that exits 3, one run; the matrix was re-run for this article and the outcome columns matched the recorded rows exactly. To reproduce, copy the three scripts into an empty directory and run `python3 status_matrix.py` and `python3 plan_runner.py`; both finish in seconds and write their JSON next to themselves.

Known limits, stated so the claims are not read wider than the measurement: one shell and one host, no dash or zsh; a synthetic plan with no real build system; a command that exits cleanly with 3 rather than hanging or being killed; and no instrumented product, so the shape list is a judgement sample of what agents emit rather than a census of what any named harness does. The count `10 of 16` is a property of this fixture's shape list — adding the `bash -c` pipefail control row moved it from the pilot's 10 of 15 while leaving the false-success set unchanged.
