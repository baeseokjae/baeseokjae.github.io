---
title: "Are Your AI-Written Tests Real Tests? Measure Them With Mutation Score"
description: "Line coverage only proves your tests ran. A 24-mutant harness on one 274-line module shows how to measure whether an AI-written suite would actually fail when behaviour breaks, and what to do with the number."
date: 2026-12-27
draft: false
slug: "ai-written-tests-mutation-score-2026"
tags: ["testing", "mutation-testing", "ai-coding", "code-quality", "engineering-metrics"]
schema: "schema-ai-written-tests-mutation-score-2026"
cover:
  image: /images/ai-written-tests-mutation-score-2026.png
  alt: 'Bar chart from the fixture run: line coverage 88.7% for the human baseline, 76.5% for the AI-generated suite and 81.0% after one human edit, against mutation scores of 91.7%, 58.3% and 75.0% on 24 mutants, so the coverage gap is 12.2 points while the mutation gap is 33.4 points.'
  caption: 'One module, 24 behaviour-changing mutants, 12 equivalent controls, two repeats per cell · first-party fixture run, not a vendor benchmark'
---

Your suite is green and your coverage report looks healthy, and neither of those facts tells you whether a broken line would have failed a test.

That sentence is the whole article. Everything below is an instrument for turning it into a number you can act on, plus the results of running that instrument on one real module and three test suites: a human-authored baseline, a suite generated in a single pass by a coding model from the module source and docstrings, and that same generated suite after one human editing pass. The module, the 24 behaviour-changing mutant patches, the 12 equivalent-mutant controls, all three suites, the harness and the raw exit-status matrix are committed and linked at the end so you can rerun any of these numbers instead of trusting mine.

## Coverage measures execution, not detection

Line coverage answers one question: which statements did the test process enter. It says nothing about whether any assertion depended on what those statements computed. A test that calls a function and asserts nothing, or asserts only that the result is not `None`, executes every line it touches and protects against almost nothing.

This is not a hunch. Inozemtseva and Holmes generated 31,000 test suites for five systems of up to 724,000 lines, measured statement, decision and modified-condition coverage, and evaluated those suites with mutation testing; with suite size controlled they found a low to moderate correlation between coverage and fault-detection effectiveness, and no improvement from the stronger coverage criteria ([ICSE 2014](https://www.cs.ubc.ca/~rtholmes/papers/icse_2014_inozemtseva.pdf)). The practical reading is narrow and important: coverage is not useless, it is simply not evidence of detection. If you are paying an agent to raise coverage, you are paying for the weaker of the two signals.

The neighbouring decision — which tool to use to generate the tests in the first place — is a different question with its own trade-offs, and it is covered in [the comparison of AI test-generation tools for 2026](/posts/ai-test-generation-tools-2026/). This article starts after that choice, at the point where you already have a suite and need to know what it is worth.

## A mutant is a one-line lie the tests should catch

A mutant is a copy of your module with one deliberate, behaviour-changing edit: `>` becomes `>=`, a `return low` becomes `return high`, a null check disappears. You run the suite against the mutant. If a test fails, the mutant is **killed**; if the suite still passes, the mutant **survived**, which means nothing in your suite depended on the code you just broke.

Mutation score is killed divided by applicable mutants. It is an operational definition of detection: the process exits non-zero or it does not, with no model and no judgement involved. Just, Jalali, Inozemtseva, Ernst, Holmes and Fraser showed that mutation score tracks real-fault detection on their subjects, and warned in the same paper that the correlation between mutation score and fault detection is itself conflated with the influence of statement coverage ([FSE 2014](https://homes.cs.washington.edu/~rjust/publ/mutants_real_faults_fse_2014.pdf)) — which is why every number in this article is reported next to coverage, test count and runtime rather than alone.

The edits used here come from the operator set that PIT documents — conditionals boundary, negated conditionals, return-value swaps, empty/null returns — mapped by hand onto Python ([PIT mutators](https://pitest.org/quickstart/mutators/)). The seven classes in my set are boundary off-by-one, inverted boolean, dropped null check, swapped return branch, narrowed comparison, removed side effect, and changed arithmetic or default argument.

## Why 100% is the wrong target

Some mutants cannot be killed because they do not change behaviour. `x < 0` becoming `x <= 0` inside a branch that returns the same value either way is equivalent: no test can distinguish the two programs. Stryker's own documentation says there is no definitive way to detect these automatically and that the only options are hand inspection or accepting that you will never reach 100% ([Stryker, equivalent mutants](https://stryker-mutator.io/docs/mutation-testing-elements/equivalent-mutants/)). The share is not a rounding error; the ICSE study above reports equivalent mutants at 0.4% to 35% of the sets across its five subjects.

So the rule I used, and the rule I recommend: build a small set of **equivalent controls** that you have inspected and believe cannot be killed, exclude them from the denominator, and report them separately. If a suite kills one of your controls, that suite is asserting on something other than behaviour, which is worth knowing. In this run all 12 controls survived all three suites, so the scores below are computed on 24 applicable mutants with nothing hidden in a denominator.

## The procedure, on one module

The fixture is a 274-line module of pure billing functions — money parsing and formatting, half-up rounding, tiered pricing, proration, duration parsing, interval merging, invoice lines — with 60 decision points and no I/O, no clock, no globals. Small on purpose: the measurement is meant to fit between two meetings.

Three suites, same module, same 36 patch files:

- **Human baseline** — written with the implementation open, run repeatedly, 83 tests and 88 assertion calls.
- **AI-generated** — one pass from the module source and its docstrings only, no access to the existing tests, code not executed during generation, 42 tests and 42 assertion calls. It was produced by the writing model itself (`deepseek-v4.1-flash`, ollama-cloud); the exact prompt and this limitation are in the evidence directory, because the harness did not pin a temperature or seed for that generation.
- **AI then human-edited** — the same file after one editing pass adding boundary cases, recorded as a diff, 54 tests and 54 assertion calls.

The harness is short enough to read in one sitting, and the parts that matter are the ones that remove judgement:

```bash
# one fresh directory per (suite, mutant); the module is never mutated in place
python -m unittest suite_human   # inside a copy containing one mutant pricing.py
echo $?                          # 0 survived, non-zero killed; nothing else counts
```

Every cell is run twice. Any mutant killed in one run and survived in the other is reported as flaky and the score becomes a range. Any mutant that fails to apply or does not compile is dropped and the denominator restated. Mutants are static unified diffs committed to the repository, not generated at run time, so the patch set cannot drift between suites.

Scope the run to the module or the diff you just changed, not the repository. Google's production system is diff-based and coverage-filtered for exactly this reason: traditional whole-program mutation analysis is computationally prohibitive, while the diff-scoped version runs on every change for 6,000 engineers ([State of Mutation Testing at Google](https://research.google/pubs/state-of-mutation-testing-at-google/)).

## What the three suites scored

All numbers below come from the committed harness on CPython 3.12.3, two repeats per cell, 216 runs in total.

| Suite | Mutants killed | Mutation score | Line coverage | Tests | Assertion calls | Runtime, first run |
|---|---|---|---|---|---|---|
| Human baseline | 22 / 24 | 91.7% | 88.7% | 83 | 88 | 0.063 s |
| AI-generated | 14 / 24 | 58.3% | 76.5% | 42 | 42 | 0.061 s |
| AI, then one human edit | 18 / 24 | 75.0% | 81.0% | 54 | 54 | 0.062 s |

Read the coverage and mutation-score columns next to each other, because that pairing is the trap. The AI suite is 12.2 coverage points behind the baseline and 33.4 mutation points behind it. If you were tracking coverage alone, you would have concluded the generated suite was nearly as good as the hand-written one. It was not: it left ten of the 24 seeded faults undetected, and it did so with fewer than half the assertions (42 against 88).

Ignore the runtime column for anything except order of magnitude. Those are the first of the two baseline repeats for each suite, on one machine, and three reruns of this identical harness on the same host spread one suite from 0.063 s to 0.140 s, with the AI suite both faster and slower than the baseline depending on which run you look at ([rerun_variance.json](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ai-written-tests-mutation-score-2026/rerun_variance.json)). Read the column as "well under a second", not as a ranking, and do not buy a suite's speed advantage from a millisecond gap. The scores, coverage figures and counts, by contrast, were identical in every rerun.

The survivors are where the useful information is. In the AI suite they cluster in four classes: boundary (3), narrowed comparison (3), dropped null check (3), changed arithmetic (1). Concretely, it never tested `clamp` at exactly its own limits, never tested the exact boundary of a pricing band, never checked that `parse_cents("1.234")` is rejected, and never tested the clamp on over-use in proration. Those are not exotic cases; they are the cases a person writes after the third production incident.

One editing pass — twelve added boundary tests, 54 assertions total — recovered four mutants and 4.5 coverage points. That is the cheapest result in the table: the fix is local, mechanical, and it moved the score by 16.7 points. It also did not reach the baseline, because the six remaining survivors include the dropped null checks and the exact-boundary cases a careful author finds by reading the code, not by adding a test per function.

Two mutants survived **every** suite, including the human baseline: a negative-rounding mutant that only shows up on inputs the baseline did not use, and an argument-validation mutant that is only reachable with a negative weight whose sibling weights still sum to zero. I hand-inspected both, confirmed they are reachable and not equivalent, and counted them as survivors in all three scores. They are why the baseline is 91.7% and not 100%, and they are a useful reminder that a perfect score is a property of the mutant set, not of the suite.

## What this does and does not show

One module, one mutation set, one prompt, three suites, one interpreter. This is not a benchmark of test-generation vendors — no vendor was compared and none is ranked. It is not evidence that "AI-written tests are weak"; it is a demonstration that a generated suite can look healthy on coverage while leaving a third of seeded faults undetected, and that the gap is measurable in about half an hour for one module.

The generating model here is the same class of model most readers use through an assistant, but only one prompt was run. A different prompt, a different module, or a codebase where the model can read the existing tests would produce different numbers. The two suites that matter to the reader are the ones on their own module, which is the point: the harness is the artifact to take away, not the score.

If you are separating this from agent evaluation, note that the object is different. Work on [how to evaluate coding agents as systems](/posts/ai-agent-testing-guide-2026/) measures trajectories and outcomes for an agent; this measures a test suite's sensitivity to defects. The same distinction applies to [test-first generation with an agent](/posts/superpowers-claude-code-tdd-guide-2026/): that decides how tests get written, this decides whether what got written would fail. And if you already audit generated code for debt, the untested-branch item in this [technical-debt guide for AI-generated code](/posts/ai-generated-code-technical-debt-guide-2026/) is the line item this procedure replaces with a measurement.

## What to do with your number

Compare your generated suite to your human baseline. The gap, not the absolute score, decides what the suite is for:

| Gap vs human baseline | What the suite is |
|---|---|
| 0–5 points inclusive, runtime no worse than the baseline | Regression protection. Keep it in CI and treat failures as real. |
| More than 5 points, up to 15 inclusive | Regression protection plus boundary tests for the surviving classes your harness lists. Fix the named gaps, then re-measure. |
| More than 15 points | Smoke tests only. Say so in the PR template so nobody merges on it. |
| Kills fewer than half the mutants | Documentation, not protection. Do not gate merges on it. |

Two suites in the table above land in the "more than 15 points" band, including the edited one at 16.7. That is the honest verdict for this fixture, and it is not a verdict about AI-written tests in general: it is what the instrument said about these three files, and the instrument took 216 short runs and one committed patch set to say it.

Run it on Monday on the module you changed most recently: write 20 to 25 static patches by hand against the functions you touched, add a handful of controls you believe are equivalent, run each patch against your suite twice, and count non-zero exits. Then write one line into your PR template — "mutation score N/24, gap X vs baseline" — so the next generated suite has to answer the same question. The harness, the 36 committed patches and their index, the three suites, the prompt and the raw per-mutant matrix are in the evidence directory linked below.

## Files

Everything is first-party output of this run, committed under `research/evidence/ai-written-tests-mutation-score-2026/` in the site repository:

- [pricing.py](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ai-written-tests-mutation-score-2026/pricing.py) — the 274-line module under test
- [suite_human.py](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ai-written-tests-mutation-score-2026/suite_human.py), [suite_ai.py](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ai-written-tests-mutation-score-2026/suite_ai.py), [suite_ai_edited.py](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ai-written-tests-mutation-score-2026/suite_ai_edited.py) — the three suites; [suite_ai_edited.diff](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ai-written-tests-mutation-score-2026/suite_ai_edited.diff) is the editing pass recorded as a unified diff, generated suite to edited suite
- [mutants_def.py](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ai-written-tests-mutation-score-2026/mutants_def.py), [make_mutants.py](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ai-written-tests-mutation-score-2026/make_mutants.py) and [mutants/index.json](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ai-written-tests-mutation-score-2026/mutants/index.json) — the 36 mutant definitions (24 behaviour-changing, 12 equivalent controls), the generator that turns them into patch files, and the index of every committed patch
- [run_matrix.py](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ai-written-tests-mutation-score-2026/run_matrix.py) — the harness; kill is the test process exit status only
- [results.json](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ai-written-tests-mutation-score-2026/results.json) and [summary.json](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ai-written-tests-mutation-score-2026/summary.json) — the raw per-mutant exit-status matrix and the per-suite aggregates
- [rerun_variance.json](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ai-written-tests-mutation-score-2026/rerun_variance.json) — the three reruns behind the runtime warning above
- [PROMPT.md](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ai-written-tests-mutation-score-2026/PROMPT.md) — the generation prompt and the sampling limits stated above
- [README.md](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ai-written-tests-mutation-score-2026/README.md) — how the fixture was built, the equivalent-mutant inspection notes, and the two mutants that survived every suite
- [MANIFEST.sha256](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ai-written-tests-mutation-score-2026/MANIFEST.sha256) — sha256 for all 51 files in the directory, including the 36 generated patch files

Reproduce with `python3 make_mutants.py && python3 run_matrix.py` on CPython 3.12; no third-party packages are required.
