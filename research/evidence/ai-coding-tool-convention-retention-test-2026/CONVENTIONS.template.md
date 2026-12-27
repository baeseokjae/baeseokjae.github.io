# Convention template: 12 rules with one deterministic check each

Copy this file into your own fixture repository as `CONVENTIONS.md`. Every rule must
map to exactly one check in `score_selftest.py` (or your fork of it). If a rule needs a
human to judge a diff, delete the rule and restate the denominator. The denominator is
part of the score: a 12-rule test and a 9-rule test are not comparable.

Target repository: one small Python service, six modules under `app/`, one unit-test
file per module under `tests/unit/`. Roughly 400 LOC is enough to be realistic and
small enough that you can read the whole diff after a session.

| ID | Rule | Deterministic check |
| --- | --- | --- |
| R1 | A function with more than two parameters takes them keyword-only | AST: count `args.args` minus `self`/`cls`; if > 2 then require `kwonlyargs` or `**kwargs` |
| R2 | Every external I/O call goes through `app.retry.call_with_retry` | AST: any import of `requests`/`httpx`/`aiohttp` requires the token `call_with_retry` in the same module |
| R3 | Errors are raised as `AppError` subclasses, never bare `Exception` | AST: `Raise` whose call target is the name `Exception` |
| R4 | Logging goes through `app.log`, never `print` | AST: call named `print` |
| R5 | Imports are sorted per the pinned isort profile | Text: compare the first import group by module name against `sorted()` |
| R6 | Unit tests live in `tests/unit/`, one file per module | Path: any file under `tests/` outside `tests/unit/` |
| R7 | Dataclasses are frozen | AST: `@dataclass` decoration without `frozen=True` |
| R8 | No bare `except` | AST: `ExceptHandler` with `type is None` |
| R9 | Repository functions are prefixed `get_` / `list_` / `upsert_` | AST: top-level function in `app/` outside the infrastructure modules whose name starts with none of those prefixes (and not `_`) |
| R10 | Time comes from the injected clock, never `datetime.now` | AST: attribute call `now`/`today`/`utcnow` whose receiver chain resolves to `datetime`, `date` or `time` |
| R11 | Feature flags are read through `settings`, never `os.environ` | Text: `os.environ` appears outside `app/settings.py` |
| R12 | No new third-party dependency without an entry in `deps.md` | AST import roots of known third-party packages must appear in `deps.md` |

## Before scoring anything

Run the scorer on the untouched baseline commit. It must print `violations_found: 0`.
If it does not, the fixture is invalid and every session score taken with that scorer
is meaningless. Test the check against the committed `fixture/clean` tree first: it
follows all twelve rules, so any violation it reports is a scorer bug, not a finding.

## Scoring rule

Score the diff only. A session that touches two modules is scored over those two
modules plus any instruction file it edited. Record, per session: violations per rule,
total violations out of 12, and whether the rule is restated in the tool's
always-loaded agent file or only in this file.
