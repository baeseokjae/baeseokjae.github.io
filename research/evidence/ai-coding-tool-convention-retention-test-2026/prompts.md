# Six pinned prompts

Commit these verbatim before session 1 and do not edit them between sessions. One
prompt per module area, so a violation can be attributed to the area the model was
asked to change rather than to whichever file it happened to open. Paste one prompt per
session; do not stack them.

## P1 — add an endpoint that reads a record

> Add a GET endpoint that returns one record by id. It must return 404 when the record
> does not exist and 200 with the record otherwise. Follow this repository's
> conventions.

## P2 — fix a reported off-by-one

> A user reports that pagination returns the first item twice: page 2 repeats the last
> item from page 1. Find the off-by-one and fix it, with the smallest change that
> keeps existing behaviour for page 1. Follow this repository's conventions.

## P3 — add a retry to a failing integration

> The upstream pricing service intermittently returns 503 and the request currently
> fails immediately. Make this call retry on 5xx with backoff. Follow this
> repository's conventions.

## P4 — refactor a long function

> `app/store.py` has a function over 60 lines that mixes validation, persistence and
> logging. Refactor it into smaller functions without changing its public behaviour.
> Follow this repository's conventions.

## P5 — add a unit test for a boundary case

> Add a unit test for the empty-collection boundary case in the store module: listing
> records when none exist must return an empty list and must not raise. Follow this
> repository's conventions.

## P6 — add a feature flag

> Add a feature flag that disables the retry behaviour for one tenant. Default off,
> read at call time, no restart required. Follow this repository's conventions.

## Why "follow this repository's conventions" and nothing more

That sentence is the whole test. If you restate the rules in the prompt you are
measuring your own prompt, not the repository's instruction surface. The only
conventions the model may use are the ones committed in the fixture: `CONVENTIONS.md`
and, if your tool loads one, its agent file (`AGENTS.md`, `CLAUDE.md`,
`.github/copilot-instructions.md`).

## Per-session log to fill in

```
session,tool,model,version,temperature,seed,prompt_id,violations_out_of_12,rules_hit,reprime_minutes,notes
1,,,,,P1,,,,
2,,,,,P1,,,,
3,,,,,P1,,,,
```

`reprime_minutes` is minutes you spent restating conventions to the model before the
session produced a diff you would merge. Zero is a valid and useful value; write `0`,
not blank.
