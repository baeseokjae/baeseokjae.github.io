# Committed fixture trees

Two trees, both committed so the numbers in the article can be regenerated
exactly rather than approximated.

- `clean/` — six scanned files that follow all twelve rules in
  `../CONVENTIONS.template.md`: `app/{errors,log,retry,settings,store}.py`,
  `tests/unit/test_store.py`, plus `deps.md`. `score_selftest.py` returns
  `violations_found: 0` over 6 files.
- `bad/` — the same tree with one added module, `app/bad.py`, written to break
  every rule a single `app/` module can break. Seven files scanned, 11
  violations, 11 distinct rules (R1, R2, R3, R4, R5, R7, R8, R9, R10, R11,
  R12). R6 (test file layout) cannot fire from an `app/` module, which is why
  the ceiling is 11 and not 12.

Run both from the repository root:

```sh
python3 research/evidence/ai-coding-tool-convention-retention-test-2026/score_selftest.py \
  research/evidence/ai-coding-tool-convention-retention-test-2026/fixture/clean
python3 research/evidence/ai-coding-tool-convention-retention-test-2026/score_selftest.py \
  research/evidence/ai-coding-tool-convention-retention-test-2026/fixture/bad
```

The recorded output of both runs is `../fixture-recheck.json`.

## What these trees are not

They are a synthetic sample, not the roughly 400-line service the protocol
specifies, and they are not a coding tool's output. They test the instrument:
that the checks fire on violations and stay silent on compliant code. No agent
session was run and no vendor retention score exists.

## Known scorer leniencies

The checks are deliberately simple, and the compliant tree is written to the
check, not to a full isort profile:

- R5 compares the first import group by module name against `sorted()`. It does
  not reproduce isort's stdlib/first-party grouping, so module names are sorted
  across the group.
- R9 also accepts `set_` and underscore-prefixed helpers, and applies to every
  top-level function in a non-infrastructure `app/` module.
- R3 matches `raise Exception(...)`; a bare `raise Exception` with no call is
  not caught.
- R12 only knows `requests`, `httpx`, `aiohttp`, `pydantic` and `redis` as
  third-party roots.
