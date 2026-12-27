# Method: history-rewrite anchor fixture (agent-history-rewrite-stale-review-2026)

Measured 2026-12-25T21:16:10Z on the research host (Ubuntu, Linux 7.0.0-1020-oracle),
git 2.43.0, Python 3.12.3. Harness run took 0.45 s. At the reviewed commit the five
tracked fixture files total 1,384 bytes; the fixture directory including its `.git`
measured about 31 KB in that run. Raw per-cell record: `fixture-cells.json` (sha256
75dd73f9835b1cb065ae208588b36ab2cade877a40cde7252bcc2bc714951264). Harness source:
`run_fixture.py`. Fixture inputs: `fixture/`.

## What was built

One synthetic repository (`pricing.py` 40 lines with a guard clause, `test_pricing.py`,
`config.json`, `README.md`, `CHANGELOG.md`). Patch v1 is a single commit on branch `feat`
that adds a negative-price guard inside `total()`. Four review anchors were recorded
against patch v1 as (path, line, exact line text):

| id | file | line | content |
|---|---|---|---|
| in-hunk | pricing.py | 22 | `    if any(item["price"] < 0 for item in items):` |
| below-hunk | pricing.py | 24 | `    amount = 0` |
| test-file | test_pricing.py | 11 | `    assert order["amount"] == 20.0` |
| config-file | config.json | 3 | `  "max_items": 100,` |

## Rewrite arms

Each arm starts from an independent `git clone` of the fixture inside `$TMPDIR`:

1. `control` - patch v1 as reviewed, no rewrite.
2. `amend-unrelated` - `git commit --amend` with a typo fix in `README.md` staged in.
3. `amend-same-file` - `git commit --amend` with one comment line inserted at the top of
   `pricing.py`.
4. `rebase-other-file` - main advances with a `CHANGELOG.md` edit, then `git rebase main`.
5. `rebase-same-file` - main advances by adding a `_tax_rate` helper above `total()` in
   `pricing.py` (no textual conflict), then `git rebase main`.
6. `squash-4` - branch `feat4` with four commits (guard, comment above `total`, test for
   negative prices, config note); `git merge --squash feat4` then one commit on main.

## Resolution and states

For every cell the harness re-reads the anchor's file in the rewritten tree and records the
resolved line, line delta, number of exact-text occurrences, and the number of rewritten
patch hunks within ±5 lines of the anchor. State is assigned by a line-index resolver:

- `S` - same line number, byte-identical content.
- `R` - content still present but the recorded line number no longer holds it, and the
  recorded line is blank (reviewer must re-read to re-locate).
- `D` - reviewed text no longer present (anchor detaches / outdated).
- `X` - recorded line number now holds different code while the reviewed text still exists
  elsewhere in the same file (a line-index resolver binds the comment to unrelated code).

This models line-index anchoring, not GitHub's or GitLab's production re-anchoring, which
was not probed. No network access to any code host was made.

## Result summary

| arm | in-hunk | below-hunk | test-file | config-file |
|---|---|---|---|---|
| control | S (0) | S (0) | S (0) | S (0) |
| amend-unrelated | S (0) | S (0) | S (0) | S (0) |
| amend-same-file | X (+1) | X (+1) | S (0) | S (0) |
| rebase-other-file | S (0) | S (0) | S (0) | S (0) |
| rebase-same-file | X (+5) | X (+5) | S (0) | S (0) |
| squash-4 | X (+1) | X (+1) | X (+6) | S (0) |

Numbers in parentheses are line deltas. Counts: 17 S, 7 X, 0 R, 0 D out of 24 cells.
Every rewrite arm changed the commit SHA of the reviewed tip. No arm dropped the reviewed
line text, and no arm changed it: the measured failure is coordinate drift with byte-level
content preservation.

## Not measured

Reviewer time, platform re-anchoring behaviour, state `D` (requires a rewrite that deletes
the anchor's text), and the semantic-inversion case in the reader problem (identical hunk
text whose control flow reverses after a base change). The last is a hypothesis, not a
result, and is flagged as such in the research brief.

## Reproduce

```
TMPDIR=<scratch> python3 run_fixture.py
```

The script deletes and rebuilds `$TMPDIR/fixture` and writes `$TMPDIR/cells.json`. It uses
only the git binary and the Python standard library.
