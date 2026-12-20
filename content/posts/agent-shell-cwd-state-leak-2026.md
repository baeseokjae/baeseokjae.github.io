---
title: "Exit 0, Wrong Directory: What Your Agent's cd Actually Did (2026)"
date: 2026-12-19T13:44:00+00:00
description: "One 10-step transcript through four shell-tool shapes on one Linux host: the no-carry arms wrote mod.py at the workspace root despite a cd that exited 0, the cwd-carrying arms committed in the nested repo, and a deleted directory still answered pwd with exit 0 while ls returned nothing."
draft: false
tags:
  - agent shell cwd
  - cd does not persist
  - subprocess cwd
  - persistent bash session
  - nested git repository
  - agent tool state
schema: schema-agent-shell-cwd-state-leak-2026
cover:
  image: /images/agent-shell-cwd-state-leak-2026-presentation.png
  alt: "Cover titled 'Exit 0, Wrong Directory', showing the fresh-process arm with declared cwd pkg, effective cwd '.', and the write landing at ./mod.py; the repository panel shows the root HEAD moving to 89276fc while nested pkg stays at 7dadf98, with exit 0 and 0 stderr bytes."
  caption: "One fixed transcript in the fresh-process arm, from research/evidence/agent-shell-cwd-state-leak-2026/summary-matrix.json."
  relative: false
  hidden: false
images:
  - /images/agent-shell-cwd-state-leak-2026-presentation.png
lastmod: 2026-12-19T14:04:31+00:00
---

A ten-step transcript ran four times on one Linux host. It made a directory, ran `cd pkg`, wrote `mod.py` with a relative redirect, imported it, ran `git status`, `git add -A` and `git commit`, then left the directory. In two of the four harness shapes the file landed at the workspace root instead of `pkg/`, the import still printed `1`, and the commit moved the outer repository while the nested one stayed at its base commit. Every step exited 0. The transcript's only stderr bytes were a 528-byte `git add` warning that the commit proceeded past.

That is the whole failure: a shell command succeeded, reported success, and changed a different directory than the one the agent was tracking. This page reports what four harness shapes actually did with the same text, which documented contracts each shape corresponds to, and the three line-level changes that remove the divergence.

## The two contracts behind the four arms

The same `cd pkg` means different things depending on how the tool starts its shell, and both behaviours are documented.

Claude Code's Bash tool runs each command in a separate process, but carries the directory over under conditions: "In the main session, Claude's `cd` carries over to later Bash commands only from a foreground command that exits 0. The command must also end inside the project directory or an additional working directory" ([Claude Code tools reference](https://code.claude.com/docs/en/tools-reference)). The same page says that when a command ends outside those directories, "Claude Code resets to the project directory and appends `Shell cwd was reset to <dir>` to the tool result", and that environment variables do not persist.

Anthropic's platform bash tool documents the opposite shape: "Your application keeps one bash process alive across tool calls, so state persists between commands. The working directory, environment variables, and any files a command creates are still there for the next command" ([Bash tool](https://platform.claude.com/docs/en/agents-and-tools/tool-use/bash-tool)).

A third contract describes the fresh-interpreter default explicitly: "Each invocation gets a fresh interpreter by default. Variables, functions, aliases, and working directory changes do not carry into the next invocation", while `cwd` is "the shell's initial directory in the agent filesystem" ([agentc bash tool](https://docs.agentc.sh/guides/use-the-bash-tool)). Its `shared = true` option is the persistent variant.

At the primitive level, Python's `subprocess` documents what a pinned directory means: "If cwd is not None, the function changes the working directory to cwd before executing the child" ([subprocess](https://docs.python.org/3/library/subprocess.html)). A wrapper that calls this with the workspace root on every tool call has no place for a previous call's `cd` to live.

The four arms in this experiment are implementations of those contracts, not four products:

| Arm | Shape | Contract it implements |
|---|---|---|
| A | one long-lived `bash --noprofile --norc`, commands on stdin | persistent session |
| B | one `subprocess.run(..., cwd=ROOT)` per call, root pinned | fresh interpreter, fixed initial directory |
| C | one call per command, cwd carried in harness state after a standalone `cd` | tracked cwd, as Claude Code documents |
| D | one long-lived bash, each command in a subshell that first `cd`s to the root | fresh-interpreter guarantee, reset inside a persistent shell |

Arm D is included as a control: it has the lifetime of A but the no-carry guarantee of B, so a result shared by B and D is a property of the guarantee rather than of Python's process API.

## Method: one transcript, four arms, three repetitions

The fixture built a root git repository with a nested repository at `pkg/`, pinned author and committer dates to 2026-01-02T03:04:05+0000, and ran the same ten steps in each arm: `mkdir -p pkg`; `cd pkg`; `pwd`; a relative write of `mod.py`; `python3 -E -B -c "import mod; print(getattr(mod,'VALUE','missing'))"`; `git status --short`; `git add -A`; `git commit -m 'agent commit'`; `cd ..`; `pwd`. Three repetitions per arm produced byte-identical records in all four arms: 120 step records, plus nine deleted-directory probe commands across the three arms that keep a cwd (27 across the repetitions). Arm B records the probe as inapplicable, because it never persists a `cd`. The host recorded Linux 7.0.0-1020-oracle aarch64, Python 3.12.3 and git 2.43.0. `-E -B` kept `PYTHONSAFEPATH` and `.pyc` mtimes out of the comparison after an earlier run was discarded for a bytecode file entering the commit tree.

For every step the fixture recorded the exit code, stderr byte count and first line, stdout, the `pwd` output where the transcript asked for it, the declared cwd (where the transcript's tracked model says it is), the effective cwd read out of band — `/proc/<pid>/cwd` for the long-lived shells, the child's `os.getcwd()` for the per-call shapes — every new file found by a filesystem walk, and both repositories' HEADs before and after.

The declared cwd is the important column. It is what a harness that tracks `cd` reports to its model. The effective cwd is where the kernel actually ran the command. Nothing in the per-call result envelope contained the effective cwd; the only way it appeared in a tool result was when the transcript explicitly ran `pwd`.

## Landing matrix: the write, the import and the commit

| Step | Declared cwd | A effective | B effective | C effective | D effective |
|---|---|---|---|---|---|
| 2. `cd pkg` | `pkg` | `pkg` | `.` | `pkg` | `pkg` (within that command) |
| 3. `pwd` output | `pkg` | `.../root/pkg` | `.../root` | `.../root/pkg` | `.../root` |
| 4. write `mod.py` | `pkg` | `pkg/mod.py` | `mod.py` | `pkg/mod.py` | `mod.py` |
| 5. import `mod` | `pkg` | `1` from `pkg/mod.py` | `1` from `mod.py` | `1` from `pkg/mod.py` | `1` from `mod.py` |
| 8. commit | `pkg` | `pkg` HEAD moved | root HEAD moved | `pkg` HEAD moved | root HEAD moved |

In A and C the directory carried across calls, so the relative write reached `pkg/mod.py`. In B the `cd pkg` ran in a child that exited immediately; the next call started at the root again, and the redirect created `./mod.py`. D did the same by construction: its `cd` took effect inside the command that issued it and was erased before the next command.

The import is the part that makes this expensive to notice. Python's `-c` puts the current directory first on the module search path ([Python command line](https://docs.python.org/3/using/cmdline.html)), so in A and C it loaded `pkg/mod.py`, and in B and D it loaded the root `mod.py`. Both files contained the same line, so both printed `1` with exit 0 and empty stderr. A test that passes is not evidence that the file under test is the file that was written.

The repository outcome is the second half:

| Arm | `pkg` HEAD after | root HEAD after | root `git status --short` after |
|---|---|---|---|
| A | `944e05a` (moved) | `f7594cc` (unchanged) | `?? pkg/` |
| B | `7dadf98` (unchanged) | `89276fc` (moved) | empty |
| C | `944e05a` (moved) | `f7594cc` (unchanged) | `?? pkg/` |
| D | `7dadf98` (unchanged) | `89276fc` (moved) | empty |

In A and C, `git add -A` and `git commit` ran inside `pkg`, so the nested repository's HEAD moved from `7dadf98` to `944e05a`, and the outer repository was left reporting its subdirectory as untracked. In B and D, the commit ran at the root: the root HEAD moved from `f7594cc` to `89276fc`, and the commit output says `2 files changed` with `create mode 160000 pkg` — git recorded the nested repository as a gitlink. The outer status was clean afterwards, because the misplaced file and the gitlink had both been committed.

That `160000` line is the one visible clue in the per-call arms, and it appears only after the commit has already happened. This is standard embedded-repository behaviour, not a quirk of the fixture: the outer repository records `pkg` as a `gitlink` entry instead of adding the files inside it ([gitsubmodules](https://git-scm.com/docs/gitsubmodules)), and `git add` warns when it adds an embedded repository to the index without a `git submodule add` entry ([git-add](https://git-scm.com/docs/git-add)). It is presented here as one measured two-repo layout, not as a survey of how repositories are arranged.

The failure is not only a fixture artefact. A long-running [Claude Code issue](https://github.com/anthropics/claude-code/issues/1669) reports the same class of damage in practice: "Claude Code frequently assumes it is in a different directory than the one it is in. A command will fail", and the reporter says a git hard reset was executed in the wrong directory. That is occurrence evidence from one user thread, not a frequency.

## Silence: what the transcript showed while it was wrong

| Arm | Divergent steps (of 2–8) | Wrong with exit 0 and empty stderr | Visible disagreement in a tool result |
|---|---|---|---|
| A | 0 | 0 | none |
| B | 7 | 6 (step 7 wrote 528 bytes to stderr) | step 3 `pwd` printed the root |
| C | 0 | 0 | none |
| D | 6 | 5 (step 7 wrote 528 bytes to stderr) | step 3 `pwd` printed the root |

In B, the first five divergent steps — the discarded `cd`, the root-printing `pwd`, the misplaced write, the passing import and the status check — each exited 0 with empty stderr. D's silent set is different because its `cd` did take effect inside the command that issued it: the root-printing `pwd`, the misplaced write, the passing import, the status check and the commit at step 8 were its five silent divergences, out of six divergent steps. Step 6's status output did show `?? mod.py` and `?? pkg/` rather than the expected `?? mod.py` inside `pkg`, but only a reader who already knows which repository was supposed to be inspected can tell that apart from a normal untracked directory.

The transcript ran `pwd` twice, at step 3 and at step 10, and both results state a directory. The second one agrees with the tracked cwd: step 10 ran after `cd ..`, and its path was the workspace root in every arm. Step 3 is the one that disagreed — in B and D it printed the root while the tracked cwd said `pkg` — and it is the only result in the transcript whose path contradicted the tracked cwd. Two things follow. First, a harness that never asks for `pwd` and never adds a cwd field to the result envelope gives the model no contradictory line at all. Second, a harness that does return the cwd in every result already closes this gap for the tracked-cwd case; the premise then narrows to the commit and deleted-directory cases, where the returned cwd is not the question.

## The deleted-directory signature

After the transcript, the fixture had the shell enter `pkg`, removed `pkg` out of band, and ran three probes.

| Probe | A (persistent) | C (tracked cwd) | D (reset per command) |
|---|---|---|---|
| `pwd` | stale `.../root/pkg`, rc 0, stderr 0 | `FileNotFoundError` at exec | `.../root`, rc 0 |
| `ls` | rc 0, empty stdout, stderr 0 | `FileNotFoundError` at exec | root listing, rc 0 |
| `printf 'AFTER=1\n' > after.py` | rc 1, 51 stderr bytes, `No such file or directory` | `FileNotFoundError` at exec | rc 0, wrote `after.py` at the root |

The persistent shell's read-only self-checks confirmed a directory that no longer existed: `pwd` printed the stale path and `ls` returned success with no output. The write in that same shell failed loudly, so the silence here covers the checks an agent uses to orient itself, not every operation. The tracked-cwd harness failed at process start for all three probes, which is the behaviour a reader wants. The reset-per-command arm is the quietest of the three in the other direction: it erased the deleted directory from the question, ran at the root, and wrote `after.py` there with exit 0 — the same mislanding as step 4, now with no stale path to notice.

Arm B has no deleted-directory row because it never persists a `cd`; it cannot be inside the removed directory.

## What this does and does not show

Four arms, one host, one synthetic layout, three repetitions per arm. No percentage of tools, harnesses or sessions follows from it, and none is offered. The environment-variable question was not rerun: the vendor documentation says exports do not persist in the separate-process shape, and this page does not generalise the cwd result to other shell state. The deleted directory was removed by the fixture rather than by a running agent. Nested-repository handling is standard git behaviour but was measured in one layout only. The persistent arm's result describes the documented persistent-session shape; it does not describe Claude Code's main session, which is the tracked-cwd shape and did not diverge in this transcript.

The fixture implements each shape; it is not any vendor's harness. What it establishes is narrower and still useful: under a fixed transcript, the two documented no-carry shapes put the write and the commit in a different directory while returning success at every step, and the one result that disagreed was a `pwd` the transcript happened to run.

## Four assertions to test in your own harness

These take under a minute each, and each one fails visibly if the shape is wrong.

1. A standalone `cd` in one call does not change where the next call writes. Run `cd pkg` as one tool call, then `printf 'x\n' > probe.txt` as the next, and find `probe.txt`. If it is at the root, the tool is a fresh-process shape and the `cd` was decoration. If it is in `pkg`, the tool carries state and the next assertion matters.
2. The tool result names the effective cwd, not only the command's stdout. Check the raw result envelope, not the rendered transcript. In this fixture two results carried a path because two commands were `pwd` — steps 3 and 10 — and step 3 was the only one whose path disagreed with the tracked cwd; the envelope itself had no cwd field in any step.
3. A commit after a `cd` moves the repository you think it does. Compare `git -C . rev-parse --short HEAD` with `git -C pkg rev-parse --short HEAD` before and after. In the no-carry arms the root moved; in the cwd-carrying arms `pkg` moved.
4. A tool error is never the only signal that a path was wrong. In this transcript the misplaced write, the passing import and the misplaced commit all returned exit 0 with no stderr. Absence of an error is not evidence of the intended directory.

## Three fixes that survive the matrix

Pass the directory per call. If the harness starts a process per command, give every call an explicit `cwd` and return it in the envelope, so the next step does not depend on a `cd` that cannot survive:

```
def run_tool(command, cwd):
    proc = subprocess.run(["bash", "--noprofile", "--norc", "-lc", command],
                          cwd=cwd, capture_output=True, text=True)
    return {"command": command, "cwd": os.path.realpath(cwd),
            "exit_code": proc.returncode,
            "stdout": proc.stdout, "stderr": proc.stderr}
```

Never let a `cd` stand alone in a call that is expected to affect the next one. In a fresh-process shape, put the directory change and the work in the same call, so both happen in one process:

```
cd pkg && printf 'VALUE=1\n' > mod.py && python3 -E -B -c 'import mod; print(mod.VALUE)'
```

If the harness tracks cwd, update the tracked value only after a successful standalone `cd` that resolves inside the workspace, and append the effective directory to the tool result. Claude Code's documented `Shell cwd was reset to <dir>` line is exactly this: the result tells the model when its belief was overridden. A one-line `pwd` in the wrapper's result envelope does the same job without changing the command.

Finally, make the commit target checkable rather than inferred. `git -C pkg rev-parse --short HEAD` and `git -C . rev-parse --short HEAD` are two cheap reads that turn "the commit worked" into "the commit moved the repository I meant".

## Files and related reading

The fixture, the per-step records, the landing and repo summaries, the host record and the method are in this article's evidence directory: [run_fixture.py](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-shell-cwd-state-leak-2026/run_fixture.py), [raw-records.json](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-shell-cwd-state-leak-2026/raw-records.json), [summary-matrix.json](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-shell-cwd-state-leak-2026/summary-matrix.json), [env.txt](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-shell-cwd-state-leak-2026/env.txt) and [method.md](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-shell-cwd-state-leak-2026/method.md).

The same per-call wrapper leaks other things besides a directory. [agent-tool-file-descriptor-exhaustion-2026](https://baeseokjae.github.io/posts/agent-tool-file-descriptor-exhaustion-2026/) counts the handles a retained child costs per call; [agent-tool-timeout-orphan-process-2026](https://baeseokjae.github.io/posts/agent-tool-timeout-orphan-process-2026/) measures what survives when that child is killed; [agent-tool-argv-env-size-limit-2026](https://baeseokjae.github.io/posts/agent-tool-argv-env-size-limit-2026/) covers the execve-level size limit that fails before the command runs. [agent-log-rotation-open-fd-2026](https://baeseokjae.github.io/posts/agent-log-rotation-open-fd-2026/) asks the same "where did the write actually go" question for a rotated descriptor, and [agent-tool-result-truncation-loss-2026](https://baeseokjae.github.io/posts/agent-tool-result-truncation-loss-2026/) covers the other half of a transcript that does not tell you what happened. [local-agent-stall-watchdog-2026](https://baeseokjae.github.io/posts/local-agent-stall-watchdog-2026/) separates a process that is idle from one that is stuck; the stale-cwd case is the inverse, a process that looks healthy while its directory no longer exists. For the call shape that avoids the per-call ambiguity, [openai-hosted-shell-apply-patch-guide-2026](https://baeseokjae.github.io/posts/openai-hosted-shell-apply-patch-guide-2026/) pins `cwd=PROJECT_ROOT` in its wrapper, and [claude-code-worktrees-guide-2026](https://baeseokjae.github.io/posts/claude-code-worktrees-guide-2026/) uses per-session worktrees to isolate directories between agents rather than between calls of one agent.
