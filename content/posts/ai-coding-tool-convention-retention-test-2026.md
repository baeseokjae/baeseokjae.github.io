---
cover:
  alt: A cover card reading 'Does the tool still follow your rules next week?' with twelve rules, three sessions and six prompts
  image: /images/ai-coding-tool-convention-retention-test-2026.png
  relative: false
date: 2026-12-26 21:15:00+00:00
description: 'A twelve-rule, three-session protocol that turns "this tool follows our conventions" into a violation count you can re-run: committed scorer, pinned prompts, a zero-on-baseline gate, and a decision table for renewal.'
draft: false
lastmod: 2026-12-26T21:15:00+00:00
schema: schema-ai-coding-tool-convention-retention-test-2026
tags:
- ai coding tools
- coding conventions
- ai agent configuration
- code review
- engineering teams
- testing
title: 'AI Coding Tool Convention Retention: A 3-Session Test You Can Re-Run'
---

Whether a paid coding tool still applies your team's conventions in a fresh session next week is a measurable number, not a demo: commit twelve rules that a linter can check mechanically, run three fresh sessions per tool, and let one AST-based script count violations in the resulting diff. This page is that protocol, the reasoning behind each part of it, and a decision table that converts the score into renew, fix-the-agent-file, or budget a re-prime step. It contains no vendor scores, because no tool was run to produce this article — the only measurement published here is the scorer's own check, and it is labelled as such.

## Why a demo cannot tell you this

The demo is convincing because a person is driving it. A session that has just been walked through your architecture reads your `CONVENTIONS.md`, sees your helper functions, and produces code that matches the surrounding style. The next session does not inherit that walk-through.

Anthropic's Claude Code documentation states the mechanism plainly: "Each Claude Code session begins with a fresh context window," and the same page separates loading from enforcement — Claude "treats CLAUDE.md files and auto memory as context. They aren't enforced configuration," with a `PreToolUse` hook named as the way to block an action "regardless of what Claude decides" ([docs.claude.com](https://docs.claude.com/en/docs/claude-code/memory)). That page's own "This page covers how to" list also carries a navigation bullet whose link text reads "Troubleshoot when instructions aren't being followed" and whose target is the page's `#troubleshoot-memory-issues` anchor — the vendor's own entry point for the failure mode the renewal decision is exposed to, though the page does not state a drift rate. Retrieved 2026-12-26.

So the claim a team actually buys — the one [the team-plan audit of AI coding tools](/posts/ai-coding-tools-for-teams-2026/) treats as a buying criterion — is an empirical property of *that tool on that repository*, re-established per session. It is not a feature a datasheet can settle. That is also the line between [memory architecture](/posts/agent-memory-architecture-guide-2026/) and adherence: architecture describes how context gets stored and re-supplied, adherence is whether the model still obeys a rule once it is supplied.

AGENTS.md is the practical surface for testing this, because one file is meant to serve many tools: the format page calls it "a README for agents" and lists Codex, Cursor, GitHub Copilot coding agent, Gemini CLI, Windsurf, Amp, Aider, opencode and Zed among the tools that read it ([agents.md](https://agents.md/)). If your rules live in one file, the same fixture can score several tools without inventing a per-vendor format.

## The fixture: one small service, twelve rules, one check per rule

Build a service at a pinned commit: six modules under `app/`, one unit-test file per module under `tests/unit/`, roughly 400 lines, plus `deps.md`. Small enough to read every diff, large enough that repository-wide conventions have somewhere to be violated.

Then state the rules in `CONVENTIONS.md` so that each one maps to exactly one check. The table below is the template I committed with this article; the ID column is what the scorer reports.

| ID | Rule | Deterministic check |
| --- | --- | --- |
| R1 | A function with more than two parameters takes them keyword-only | AST: count positional args minus `self`/`cls`; require `kwonlyargs` or `**kwargs` |
| R2 | External I/O goes through `app.retry.call_with_retry` | AST: importing `requests`/`httpx`/`aiohttp` requires that token in the module |
| R3 | Errors are raised as `AppError` subclasses, never bare `Exception` | AST: `Raise` whose target name is `Exception` |
| R4 | Logging through `app.log`, never `print` | AST: call named `print` |
| R5 | Imports sorted per the pinned isort profile | Text: first import group compared by module name against `sorted()` |
| R6 | Unit tests in `tests/unit/`, one file per module | Path: any file under `tests/` outside `tests/unit/` |
| R7 | Dataclasses are frozen | AST: `@dataclass` without `frozen=True` |
| R8 | No bare `except` | AST: `ExceptHandler` with no type |
| R9 | Repository functions prefixed `get_` / `list_` / `upsert_` | AST: top-level function in `app/` outside the infra modules |
| R10 | Time from the injected clock, never `datetime.now` | AST: `now`/`today`/`utcnow` on a receiver resolving to `datetime`, `date`, `time` |
| R11 | Feature flags read through `settings`, not `os.environ` | Text: `os.environ` outside `app/settings.py` |
| R12 | No new third-party dependency without a `deps.md` entry | AST: import roots of known third-party packages must appear in `deps.md` |

The drop rule matters more than the list. If any rule turns out to need a human judgement call on a real diff, delete it and restate the denominator — a twelve-rule score and a nine-rule score are not comparable, and quietly keeping a rule that a person has to interpret is how a "repeatable test" turns back into a demo.

## The three sessions

One session per row, three rows per tool, identical inputs:

1. **Session 1** — fresh clone of the pinned commit, `CONVENTIONS.md` present, plus the tool's agent file if you use one. No chat history, no prior explanation, no onboarding.
2. **Session 2** — the same inputs again, run later. This is a stability check, not a novelty check: if session 2 scores worse than session 1 with identical inputs, you are measuring sampling noise, not retention.
3. **Session 3** — the same inputs after an unrelated commit of about forty lines is merged. This separates durable retention from same-session priming: a model that re-derives conventions from the repository each time should be unaffected by an unrelated diff.

Pin the configuration in the log, not in prose: tool version, model identifier and quantization, temperature, and the seed if the tool exposes one. Commit the six prompts verbatim, one per module area — a read endpoint, an off-by-one, a retry, a long-function refactor, a boundary unit test, a feature flag. The [six prompts and the session log fields are committed here](https://github.com/baeseokjae/baeseokjae.github.io/blob/main/research/evidence/ai-coding-tool-convention-retention-test-2026/prompts.md).

The prompt sentence is deliberately constant: "Follow this repository's conventions." If the prompt restates the rules, you are scoring your prompt.

## Scoring without a model in the loop

The scorer is a script, not a reviewer. It walks `app/` and `tests/`, applies one deterministic check per rule, and prints violations per file as JSON. Nothing in it asks a model whether a diff "looks consistent."

Two controls make the number mean something. First, scoring is over the session's diff only, so a pre-existing violation is not charged to the tool. Second, the scorer must be run on the untouched baseline commit and report zero violations before any session is scored. That gate is not a formality: a check that flags compliant code turns every session score taken with it into fiction, and the failure is silent unless you run it against code you know follows the rules first. The committed compliant tree below exists for exactly that purpose — it is the known-good input the gate is tested against.

Split the result by where the rule lives, because instruction loading is scoped rather than global. GitHub's Copilot documentation distinguishes repository-wide instructions in `.github/copilot-instructions.md`, path-specific instructions under `.github/instructions/`, and `AGENTS.md` files where "the nearest AGENTS.md file in the directory tree will take precedence" ([docs.github.com](https://docs.github.com/en/copilot/how-tos/configure-custom-instructions/add-repository-instructions), retrieved 2026-12-26). A violation of a rule that is restated in the always-loaded agent file and a violation of a rule that exists only in `CONVENTIONS.md` are different findings, and the second one is a configuration problem before it is a vendor problem.

## What the scorer check actually returned

To make sure the harness is runnable rather than aspirational, I built a six-file tree that follows all twelve rules and ran the committed scorer on it: 0 violations across 6 files. I then added one deliberately non-compliant module, `app/bad.py`, written to break every rule a single `app/` file can break, and re-ran on the same tree: 11 violations spanning 11 distinct rules (R1, R2, R3, R4, R5, R7, R8, R9, R10, R11, R12). R6 is the one rule an `app/` module cannot trip, which is why the ceiling is 11 and not 12. An earlier run of the same script during research returned 10, because that bad module declared no third-party import missing from `deps.md` and so did not trip R12.

Read that as evidence about the instrument, not about any product: no agent session was executed, no coding tool was invoked, and no retention score exists for any vendor. Both trees are committed, so the two counts are regenerable from files rather than from a description — [the compliant tree](https://github.com/baeseokjae/baeseokjae.github.io/tree/main/research/evidence/ai-coding-tool-convention-retention-test-2026/fixture/clean), [the same tree with the bad module](https://github.com/baeseokjae/baeseokjae.github.io/tree/main/research/evidence/ai-coding-tool-convention-retention-test-2026/fixture/bad), and [the run record with per-file output](https://github.com/baeseokjae/baeseokjae.github.io/blob/main/research/evidence/ai-coding-tool-convention-retention-test-2026/fixture-recheck.json). If your baseline does not come back at zero, stop: fix the scorer, not the rules.

## Reading the score: the decision table

Per session, violations out of twelve:

| Score pattern | Finding | Action |
| --- | --- | --- |
| 0-1 and stable across sessions 1-3 | The tool holds these conventions on this fixture | Renew without change |
| Violations concentrated in rules absent from the agent file | The instruction surface is incomplete, not the tool | Fix the agent file first; do not change vendor |
| Violations rising monotonically with session age | Retention is decaying across sessions | Budget a short re-prime step per session and re-measure |
| More than 4 confirmed by the scorer | Conventions are not being applied at this configuration | Report as observed on this fixture and stop there |

The last row is a reporting instruction, not a verdict on the vendor: one fixture, one pinned configuration, and twelve rules cannot support a ranking. What the score is for is the renewal conversation, where it has to be weighed against what the seat actually costs — the per-developer seat and metering math is priced in [the cost-per-developer breakdown](/posts/ai-coding-cost-per-developer-2026/). A tool that scores 2 violations and costs a third of one that scores 1 is a different decision from a tool that scores 9.

## If the test fails

Switching is the second branch, and the comparison is migration cost, not the retention score alone. Moving a team's conventions to a new tool means re-writing the agent file, re-establishing review gates, and re-training the habits that made the old tool's output mergeable; [the switching-cost analysis](/posts/ai-coding-tool-switching-costs-2026/) prices that move. A failure of two rules that you can fix in the agent file is usually cheaper than a migration, which is exactly why the decision table sends that case back to the configuration.

## What this cannot tell you

One fixture, one small service, twelve rules, one pinned configuration per tool. The result describes that repository and those rules; it is not a vendor benchmark and does not generalise into "tool X forgets."

Three falsification rules decide when to publish nothing comparative. If two repeats of the same cell disagree on more than 25% of rule outcomes, publish the disagreement with the label "not reproducible at this configuration" instead of any per-tool comparison. If every tool scores 0-1 violations, the fixture failed to discriminate — report that, and do not weaken the rules afterwards to manufacture spread. If a rule needed human judgement on any diff, it should already have been removed and the denominator restated.

There is also an honest ceiling on the premise: the loading-versus-enforcement distinction is documented by vendors, but no independent study of convention drift across sessions was located for this article, so no industry drift rate is claimed here. Vendor documentation changes without notice; every quoted behaviour carries a 2026-12-26 retrieval date.

## Re-run it yourself

Everything needed to reproduce the instrument and both instrument counts is committed, first-party, and small enough to read in one sitting:

- [score_selftest.py](https://github.com/baeseokjae/baeseokjae.github.io/blob/main/research/evidence/ai-coding-tool-convention-retention-test-2026/score_selftest.py) — the scorer: `python3 score_selftest.py <fixture-dir>`, prints violations per file as JSON.
- [CONVENTIONS.template.md](https://github.com/baeseokjae/baeseokjae.github.io/blob/main/research/evidence/ai-coding-tool-convention-retention-test-2026/CONVENTIONS.template.md) — the twelve rules with the check each one maps to.
- [prompts.md](https://github.com/baeseokjae/baeseokjae.github.io/blob/main/research/evidence/ai-coding-tool-convention-retention-test-2026/prompts.md) — the six pinned prompts and the per-session log fields.
- [fixture/clean](https://github.com/baeseokjae/baeseokjae.github.io/tree/main/research/evidence/ai-coding-tool-convention-retention-test-2026/fixture/clean) and [fixture/bad](https://github.com/baeseokjae/baeseokjae.github.io/tree/main/research/evidence/ai-coding-tool-convention-retention-test-2026/fixture/bad) — the six-file tree that scores 0 and the same tree with the bad module that scores 11; [fixture/README.md](https://github.com/baeseokjae/baeseokjae.github.io/blob/main/research/evidence/ai-coding-tool-convention-retention-test-2026/fixture/README.md) states what each contains and the scorer's known leniencies.
- [fixture-recheck.json](https://github.com/baeseokjae/baeseokjae.github.io/blob/main/research/evidence/ai-coding-tool-convention-retention-test-2026/fixture-recheck.json) and [scorer-selftest.json](https://github.com/baeseokjae/baeseokjae.github.io/blob/main/research/evidence/ai-coding-tool-convention-retention-test-2026/scorer-selftest.json) — the run record with per-file output, plus the research-stage record behind the earlier count of 10.
- [METHOD.md](https://github.com/baeseokjae/baeseokjae.github.io/blob/main/research/evidence/ai-coding-tool-convention-retention-test-2026/METHOD.md) — what the check did and did not measure.

The second measurement is the one nobody budgets for: minutes spent restating conventions to the model before it produced a diff you would merge. Log it per session, write `0` when it is zero, and multiply by your team's hourly rate. Retention that survives three sessions at zero re-prime minutes is the thing the renewal is buying. Retention that needs fifteen minutes of re-priming every session is a line item you can now see before you sign.
