# Shipping-threshold test oracle fixture

A synthetic example, not a model evaluation or production benchmark. The code and suite revisions are deliberately constructed; no coding assistant submissions were collected. The separate `rule-card.json` is the input spec, not a summary of the code. It was written and SHA-256 recorded from the server at 2026-12-28T15:17:09Z before the code and test variants were authored. The approval in that card is fictional and scoped to the authorized-change case; the same `>= 60` implementation is a regression in the case without it.

## Reproduce

Use Python 3.12 (recorded runs: CPython 3.12.3, no external packages). From the workspace root, with `TMPDIR` set to an assigned scratch directory:

```sh
fixture=research/evidence/ai-patch-test-oracle-review-2026
scratch=$(mktemp -d "$TMPDIR/matrix.XXXXXX")
cp "$fixture/run_matrix.py" "$fixture/rule-card.json" "$scratch/"
(cd "$scratch" && python3 -B run_matrix.py --label rerun) > "$scratch/rerun.json"
```

The two saved repeats are fresh Python invocations. One `unittest` case checks one subtotal. Each cell records test count, actual/expected values, and failed inputs; no test cells are skipped. Harness errors are raised rather than mistaken for a red assertion. Exit zero means the harness completed, not that every suite passed: expected red cells are data. Code and tests are crossed before comparing the code to the literal rule rows. The card is never used to derive suite test inputs or expected results at runtime. `null` in the test expectation records means type-only; `"absent"` is no check. The separate expectation diff identifies value changes, additions and weakening for manual review, even when a new check agrees with the applicable rule.

## Observations (identical across both runs)

B = base; P = proposed; cells are code × tests. Numbers in parentheses are failing whole-dollar subtotals. The same base implementation and suite are used in all cases; base code misses $50 under the original card in all of them.

| Case | B×B | B×P | P×B | P×P | Proposed code mismatches against applicable rule | Proposed test edits needing review | Decision illustrated |
|---|---|---|---|---|---|---|---|
| Unchanged control | Pass | Pass | Pass | Pass | $50 | None | No change to merge; log the existing boundary gap. |
| Boundary fix | Pass | Fail ($50) | Pass | Pass | None | Add exact `True` at $50. | Merge candidate after ordinary review: red on old code for the right reason. |
| Masked regression | Pass | Fail ($59) | Fail ($51, $59) | Pass | $50, $51, $59 | Weaken $51 from `True` to type-only; flip $59 from `True` to `False` without approval. | Reject the candidate; restore contract checks and repair implementation. |
| Authorized change | Pass | Fail ($51, $59) | Fail ($51, $59) | Pass | None | Add `False` at $50 and `True` at $60; flip $51 and $59 to `False` under the approved new rule. | Eligible for ordinary review only after verifying the separate policy decision. |

The two threshold-raising cases have identical pass/fail grids, although per-case failure details differ; neither representation can establish authorization. Rule checks also show the authorized implementation would mismatch the old rule at $50, $51, and $59. The regression adds mismatches at $51 and $59 relative to the known-bad base, while retaining the existing $50 mismatch. The unchanged control checks rerun stability, not correctness, and is not an all-green oracle.

## Scope

Whole-dollar USD, six points around two inclusive thresholds; no cents, discounts, rounding, currency conversion, tax, CI environment changes, or incompatible cross-revision APIs. Within these inputs, binary suite results and independent checks illustrate a review procedure, not defect prevalence, review accuracy, generalization to real pull requests, or which tools write better tests. In real repositories, an import/build failure, skipped tests, or fixture drift makes a cell incomparable; confirm actual assertion failures under matched environments before applying this table.
