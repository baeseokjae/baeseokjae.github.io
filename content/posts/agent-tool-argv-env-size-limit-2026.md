---
title: "The Tool Call That Dies at 128 KiB: Passing Prompts Through argv and Environment Variables"
date: 2026-12-17T20:19:00+00:00
lastmod: 2026-12-17T21:12:00+00:00
tags:
  - agent harness
  - subprocess
  - execve
  - argv
  - environment variables
  - tool calls
  - reliability
  - linux
description: "A prompt that fits in memory can still be refused by execve. On one 4 KiB-page Linux host a single argument was capped at 131071 bytes, the same payload as an environment value at 131057, and the whole argv+envp block near 2 MiB. Measured with a stdlib fixture, plus the wrapper shapes that fail first."
cover:
  image: /images/agent-tool-argv-env-size-limit-2026.png
  alt: 'Cover chart: on one Linux host a single argv[1] string of 131071 bytes was accepted and 131072 bytes refused with errno 7, an environment value under a 13-byte name accepted 131057 and refused 131058, and a 160 KiB prompt on stdin or through a temp file was delivered in full.'
  caption: 'Two exec ceilings, measured on one host · fixture output, not a product survey'
draft: false
schema: "schema-agent-tool-argv-env-size-limit-2026"
---

The wrapper works for weeks. Then a retrieval step returns twenty documents instead of three, the assembled prompt crosses a few hundred kilobytes, and the tool call dies with `OSError: [Errno 7] Argument list too long: '/usr/bin/python3'`. Nothing in the message mentions the prompt. The path in the message is the program you were trying to start, so the first guess is that the binary moved, that the virtualenv broke, or that the sandbox blocked it. The second guess is to move the text into an environment variable, which fails the same way for the same reason.

This article is about the boundary itself: what `execve` refuses, at which byte counts, and which wrapper shapes cross it. The numbers come from a stdlib-only fixture that spawns a child process with a payload of increasing size and has the child report the length it actually received. No model and no network were involved, so nothing here is a claim about a model's context window, a vendor's CLI internals, or anyone's error message but the kernel's. The fixture runs in about two and a half seconds on one machine and the scripts are published so you can measure your own host's boundary instead of trusting the one in this article's title.

## The error names the program, not the payload

`subprocess.run([helper, prompt, "--json"])` is the tidiest wrapper shape there is: one list, no shell, no quoting. The kernel refuses it at the `execve` call, before `helper` exists as a process, so the `OSError` Python raises carries the filename of the program it could not start. On the measured host the exception text was exactly `[Errno 7] Argument list too long: '/usr/bin/python3'`.

The shell shape is worse in a specific way. With `shell=True`, the string is passed to `/bin/sh -c`, and it is the parent's exec of `/bin/sh` that the kernel refuses. The exception text then reads `[Errno 7] Argument list too long: '/bin/sh'`, which is a sentence that looks like a missing shell. The measured shell arm did not reach a shell at all: no `/bin/sh` process was created, so the failure is one process earlier than most people picture when they read that message. Wrappers that build their own exec after a shell has already started fail one process later, with the shell's own error text, and are outside what this fixture measured.

The limit also has nothing to do with available memory. A host with 64 GiB free refuses a 200 KiB argument, because the check is a fixed budget per string and per block, not a memory allocation. That is why the failure appears on the day a diff, a transcript or a retrieval result crosses the line, and not on the day anything in the code changed.

## Two ceilings, and the constant behind the first one

The man page states both limits in one paragraph. [execve(2)](https://man7.org/linux/man-pages/man2/execve.2.html) says the total argument and environment size for architectures that support a stack-derived limit is "limited to 1/4 of the allowed stack size", with a floor of 32 pages, and then: "Additionally, the limit per string is 32 pages (the kernel constant MAX_ARG_STRLEN), and the maximum number of strings is 0x7FFFFFFF."

The constant is in the kernel headers as a page multiple. [include/uapi/linux/binfmts.h](https://raw.githubusercontent.com/torvalds/linux/master/include/uapi/linux/binfmts.h) defines it as `#define MAX_ARG_STRLEN (PAGE_SIZE * 32)`, with the comment that it "is essentially random but serves to prevent the kernel from being unduly impacted by misaddressed pointers."

At 4 KiB pages that is 131072 bytes, and the terminating NUL is counted inside it — the man page's E2BIG entry says so explicitly: "The terminating null byte is counted as part of the string length." A 131072-byte string therefore needs 131073 bytes of budget and is refused. The practical ceiling is 131071 bytes of payload. For an environment entry the string being measured is `NAME=VALUE`, not the value alone, so the value ceiling is 131072 − `len(NAME)` − 2: 131057 bytes under the thirteen-byte name measured below. On a kernel built for 16 KiB pages the same constant is 512 KiB; the number in this article's title is a property of the page size on this host, not a universal constant.

The second ceiling is the whole `argv` + `envp` block, which shares one budget. [fs/exec.c](https://raw.githubusercontent.com/torvalds/linux/master/fs/exec.c), in `bprm_stack_limits()`, computes `limit = _STK_LIM / 4 * 3`, takes the minimum with `bprm->rlim_stack.rlim_cur / 4`, floors it at `ARG_MAX`, and then notes: "We must account for the size of all the argv and envp pointers to the argv and envp strings, since they will also take up space in the stack." The pointer arrays are charged to the same budget as the strings, which is why `getconf ARG_MAX` and the number you can actually pass are not the same number.

## Measured: 131071 bytes accepted on argv, 131072 refused

The fixture steps a single string through `execve` via `subprocess.run` in sixteen sizes from 1 KiB to 256 KiB, once as `argv[1]` and once as the single value of an environment variable, and the child reports its own received byte count so that a truncated delivery would show up as a shorter value rather than being inferred. Every step either completed with the full length echoed back or failed with the exception recorded.

| Payload | As one argument | As one env value | Child received |
|---|---|---|---|
| 122880 B (120 KiB) | ok | ok | 122880 |
| 126976 B (124 KiB) | ok | ok | 126976 |
| 131072 B (128 KiB) | errno 7 | errno 7 | — |
| 135168 B (132 KiB) | errno 7 | errno 7 | — |
| 262144 B (256 KiB) | errno 7 | errno 7 | — |

The two runs agree on every graded step, but the steps are 4096 bytes apart, so a second probe pins the edge at the exact byte with the same child. It shows that the two transports do not share a value ceiling, because the string the kernel measures is not the same string:

| Transport | Largest accepted | First refused | String the kernel counts |
|---|---|---|---|
| `argv[1]` | 131071 B | 131072 B | the argument plus its NUL |
| env value under `ROCKB_PAYLOAD` (13 B name) | 131057 B | 131058 B | `ROCKB_PAYLOAD=` plus the value plus its NUL |
| env value under `X` (1 B name) | 131069 B | 131070 B | `X=` plus the value plus its NUL |

Every cell is a recorded row, and the child reported receiving exactly 131057 bytes under the long name and 131069 under the short one, so the accepted values arrived whole. The two environment ceilings are twelve bytes apart and the two names are twelve bytes apart: one byte of name costs one byte of value, and the two fixed bytes are the `=` and the NUL. The failure message in every refused row named the interpreter path, not the payload, and the child never started. So the per-string cap does apply to `envp`, exactly as it does to `argv` — but the budget it spends includes the name, which is why a wrapper that "fixes" the problem by exporting a prompt into the environment trades a known ceiling for a slightly smaller one.

## The environment is not extra space; it is the same space

`getconf ARG_MAX` on this host reported 2097152 bytes, a quarter of the 8 MiB soft `RLIMIT_STACK`. The fixture's arm C adds 4096-byte arguments until the block is refused and bisects the count: with the environment it inherited from the research shell it accepted 506 arguments (2072576 bytes of string data) and refused 507 (2076672 bytes), a 24576-byte gap to `ARG_MAX`.

To find out where that gap goes, a second probe repeats the same bisection with the environment pinned instead of inherited. [total_probe.py](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-tool-argv-env-size-limit-2026/total_probe.py) sets only `PATH`, then adds one 4096-byte environment value, then a 65536-byte one:

| Environment passed | 4096-byte args accepted | String bytes accepted |
|---|---|---|
| `PATH` only | 510 | 2088960 |
| `PATH` + 4 KiB value | 509 | 2084864 |
| `PATH` + 64 KiB value | 494 | 2023424 |

With a minimal environment the accepted payload was 2088960 bytes, exactly 8192 below `ARG_MAX`; the pointer arrays, the string terminators and the executable path are charged to the same budget, which is the accounting `bprm_stack_limits()` describes. The decomposition of that 8192 bytes was not isolated here and is an inference from the source, not a measurement.

The gradient is the useful part. Adding 4096 bytes of environment cost exactly one 4096-byte argument; adding 65536 bytes cost exactly sixteen. The environment and the argument list are not two budgets that a wrapper can choose between — every byte exported into the environment is a byte the argument list no longer has, and each string in it still has to fit the same 131072-byte per-string budget, of which the `NAME=` prefix and the NUL are spent first. The recorded fixture run accepted 506 arguments where the pinned-environment probe accepted 510; four arguments, 16384 bytes, is the size of the environment that run inherited, which is consistent with the probe's gradient but was not measured directly.

## Four wrapper shapes at 160 KiB

The reader problem names two ordinary shapes, and the fixture runs both at 160 KiB (163840 bytes), alongside the two shapes that are usually proposed as the fix.

| Shape | What happens | Exit status | Child received |
|---|---|---|---|
| `subprocess.run([py, child, prompt, "argv"])` | parent's exec refused, errno 7 | — | none |
| `subprocess.run(f"{py} {child} {prompt} argv", shell=True)` | parent's exec of `/bin/sh` refused, errno 7 | — | none |
| prompt on stdin | delivered in full | 0 | 163840 |
| prompt in a temp file, path as argv | delivered in full | 0 | 163840 |

Two of the four fail before the child exists; two deliver every byte. The failing rows are not exotic misuse — they are the documented way to call a CLI with a prompt, which is why the same shape shows up in [the Ollama CLI reference](https://docs.ollama.com/cli), where `ollama run gemma4 "What's in this image? ..."` puts the prompt in a positional argument. The same page also documents the pipe form, `echo "Hello world" | ollama run nomic-embed-text`, which is the shape that survives a large payload. The limit is the kernel's, not Ollama's; the CLI reference states no size ceiling at all, and [the API and CLI guide for local models](/posts/ollama-api-local-llm-integration-developer-guide-2026/) is where the surrounding call surface is documented.

## The quiet failure is the one that costs you an answer

A wrapper that has learned about the limit sometimes handles it by shortening the prompt before exec. That shape produces no error at all. In arm E the caller declared 163840 bytes, sent 4096 to keep under the cap, and the child reported receiving 4096: 159744 bytes gone, exit status 0, stderr empty. Nothing in the tool result distinguishes that call from a complete one. The model answers the question it received, and the trajectory looks clean.

That is the same payload problem as [truncation on the way out of a tool](/posts/agent-tool-result-truncation-loss-2026/), only in the other direction: there the harness shortens what comes back, here the wrapper shortens what goes in, and in both cases the log records success. The only reliable detector is the byte count the child reports, which is why the fixture's child returns its own length and SHA-256 prefix instead of trusting the caller's notion of what it sent. If you take one operational habit from this article, make it that: log the length the receiving process observed, not the length the sending process declared.

## A wrapper that fails in the safe direction

The shape below keeps the positional form for small prompts and refuses to build an oversized `argv` at all. The size check is the load-bearing part: it fails before `execve`, and the message carries the payload length so the next reader does not have to rediscover the limit.

```python
import os
import subprocess
import sys

PAGE = os.sysconf("SC_PAGESIZE")
MAX_ARG_STRLEN = PAGE * 32          # 131072 on 4 KiB pages; the NUL is inside it
HELPER = ["/usr/local/bin/lm-helper", "--json"]

def run_helper(prompt: str) -> subprocess.CompletedProcess:
    size = len(prompt.encode())
    if size >= MAX_ARG_STRLEN:
        # Do not shorten. Pass it out of band or fail with the number.
        sys.stderr.write(
            f"prompt is {size} bytes, over the {MAX_ARG_STRLEN}-byte exec limit; "
            "use the stdin form\n"
        )
        raise SystemExit(2)
    return subprocess.run(HELPER + [prompt], capture_output=True, check=False)
```

The same rule in shell, for the CLI shape in the Ollama reference: put the prompt on standard input and leave the argument list holding only flags.

```bash
# refuses at the kernel boundary, with a message that names the payload
bytes=$(wc -c < prompt.txt)
if [ "$bytes" -ge "$(getconf PAGESIZE | awk '{print $1 * 32}')" ]; then
  echo "prompt is $bytes bytes; sending on stdin" >&2
fi
ollama run qwen3:8b < prompt.txt
```

Three things about the fix are easy to get wrong. First, `MAX_ARG_STRLEN` is per string, so splitting a long prompt into several arguments does not raise the per-string ceiling — it moves the failure to the total budget, where the practical limit is far below `ARG_MAX`. Second, the environment is not a second channel: the numbers above show it shares the total budget, and each of its strings is charged to the same 131072-byte cap with the `NAME=` prefix and NUL counted first, so the value ceiling is the smaller one. Third, a helper that does not read stdin needs a file path or an API request body, not a bigger argument; the wrapper cannot invent that capability, so it has to check for it at wiring time rather than at 2 a.m.

## What to check in your own wrapper

- Find every `subprocess` call that puts caller-supplied text into the argument list. A prompt, a diff, a transcript, a base64 blob and a JSON body are all the same risk.
- Measure your own boundary instead of copying this article's. The per-string limit is `sysconf(SC_PAGESIZE) * 32`; the total is a quarter of the soft `RLIMIT_STACK`, floored at 32 pages, minus the pointer arrays and the environment you pass.
- Check `len(payload.encode())`, not `len(payload)`. Multi-byte text crosses the byte limit earlier than the character count suggests.
- Treat `errno 7` / `E2BIG` as a payload-size signal. The filename in the exception is the program you failed to start, which is the most misleading part of the message.
- Log the received length in the child and compare it with the sent length. A mismatch with exit status 0 is the only evidence that the quiet shape happened.
- Check what happens after a failure. [A wrapper that fails before the child starts](/posts/agent-tool-timeout-orphan-process-2026/) has no orphan to reap and no partial work to clean up, while [a wrapper that misreads its own exit status](/posts/agent-tool-exit-status-false-success-2026/) can report the same failure as success — the two failure classes meet in the same harness and need different handling.

## Limits of this measurement

One host: Linux 7.0.0-1020-oracle on aarch64, glibc 2.39, Python 3.12.3, 4 KiB pages, 8 MiB soft `RLIMIT_STACK`, `/bin/sh` pointing at dash. The `argv` boundary reproduced exactly across the graded runs and the precision probes; the total-block boundary moved by four 4096-byte arguments — 16384 bytes — between the fixture's inherited environment (506 arguments accepted) and the pinned-environment probe (510 accepted). That difference is the budget sharing described above, not a measurement error. The env-value ceiling is not a constant either: two names twelve bytes apart produced ceilings twelve bytes apart, which matches the `len(NAME) + 2` accounting but was not swept across arbitrary name lengths. The block limit is therefore best treated as "about 2 MiB here, minus whatever you put in the environment", and the per-string limit as 131072 bytes of `NAME=VALUE`, not of value.

No model was invoked, so the truncation arm measures byte loss and the absence of an error, not a change in answer quality. Only exec-time failures are covered: a wrapper that hands a prompt to a shell that then re-executes it will surface the error one process later, with the shell's own wording. And the topic itself is an editorial experiment rather than an observed search trend — this family of pages has no measured search visibility, so the fixture is the basis for the piece, not a demand estimate.

## Sources and methodology

Four remote primary sources were re-opened over HTTPS for this article and are linked where they are used: [execve(2) from man-pages](https://man7.org/linux/man-pages/man2/execve.2.html) (retrieved 2026-12-17T20:15:21Z), [the kernel's `binfmts.h`](https://raw.githubusercontent.com/torvalds/linux/master/include/uapi/linux/binfmts.h) and [`fs/exec.c`](https://raw.githubusercontent.com/torvalds/linux/master/fs/exec.c) on the master branch (2026-12-17T20:15:22Z), and [the Ollama CLI reference](https://docs.ollama.com/cli) (2026-12-17T20:15:22Z). Each returned HTTP 200; the quoted sentences were checked against the returned bodies on that date.

The fixture is [fixture.py](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-tool-argv-env-size-limit-2026/fixture.py) plus [child.py](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-tool-argv-env-size-limit-2026/child.py), stdlib only, no network and no model. Run 1's rows are [results.jsonl](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-tool-argv-env-size-limit-2026/results.jsonl) with [run.log](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-tool-argv-env-size-limit-2026/run.log); the reproducibility run is [results.run2.jsonl](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-tool-argv-env-size-limit-2026/results.run2.jsonl); the argument-side boundary probe is [precision.jsonl](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-tool-argv-env-size-limit-2026/precision.jsonl); the env-side probe that produced the three-ceiling table is [env_precision.py](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-tool-argv-env-size-limit-2026/env_precision.py) with its rows in [env_precision.jsonl](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-tool-argv-env-size-limit-2026/env_precision.jsonl) and its timed transcript in [env_precision.log](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-tool-argv-env-size-limit-2026/env_precision.log); the environment is [environment.json](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-tool-argv-env-size-limit-2026/environment.json); the environment-versus-argument probe is [total_probe.jsonl](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-tool-argv-env-size-limit-2026/total_probe.jsonl), and the timed rerun behind the two-and-a-half-second figure is [timing.txt](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-tool-argv-env-size-limit-2026/timing.txt) (`/usr/bin/time -p`, 2.52 s wall, 45 rows, same per-string boundary and both failing shapes). The [README](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-tool-argv-env-size-limit-2026/README.md) records the command used for each run. To reproduce, copy the fixture files into an empty directory and run `python3 fixture.py`; it finishes in seconds and rewrites `results.jsonl`, `run.log` and `environment.json` next to itself. `python3 env_precision.py` runs the env-side probe in under a second and rewrites `env_precision.jsonl`. The environment was captured at 2026-12-17T20:04:47Z and both graded runs started within ten seconds of each other.
