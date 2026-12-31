# Reproduce the backport and price the work separately

This is a local synthetic Git experiment, not an AI-versus-human comparison or a labor benchmark. No model generated a live backport, no production repository or human reviewers were observed, and no pull request queue was measured. It starts with one frozen source fix, one unchanged control, and two supported release branches. The control is not a third release in the cost totals.

## Reproduce

Use Git and Python 3 with no third-party packages. Recorded on Git 2.43.0 and CPython 3.12.3. Set `TMPDIR` to an assigned, writable scratch directory. From the repository root:

```sh
p="$PWD/research/evidence/ai-patch-backport-review-cost-2026"
PYTHONPATH="$p" python3 -B "$p/run_fixture.py" > "$TMPDIR/backport-rerun.json"
PYTHONPATH="$p" python3 -B "$p/test_worksheet.py"
python3 -B "$p/worksheet.py" "$p/worksheet-inputs.csv" --portfolio release-moved release-units
```

Edit `worksheet-inputs.csv` in a spreadsheet or text editor; preserve the headers and save as CSV. Run the calculator again. The CSV contains assumptions, not formulas, measurements, or inferred times; the calculator performs the arithmetic. Compare the rerun to `fixture-results.json` (filesystem allocation metadata may differ across systems). The raw JSON includes Git exit codes and diagnostics, conflicted text, exact assertion vectors, initial clean staged diffs, and final staged diffs. `null` means no comparable test/diff at the unresolved conflict, not zero failures. Infrastructure errors terminate the run; they do not count as behavioral failures.

Git builds its own fresh repo per route from fixed literal history via `fast-import`; no checkout, hooks, config, or `.git` from the site is copied. The environment disables rename detection and rerere to fix the test conditions. `cherry-pick --no-commit` stages the frozen source change without committing the result.[1] Count unique paths listed by `git ls-files --unmerged` before resolving, and count ordinary `@@` headers in the final `git diff --cached --no-renames --diff-algorithm=myers --unified=3 HEAD` relative to that branch's starting point.[2][3] No final branch commit is necessary to count the candidate diff. The other route stages a prepared branch-specific edit with `git apply --index` from the identical starting revision; it does not consume the cherry-pick outcome. Tests, Git apply outcome, repair steps and hunk counts are different measurements. A hunk is not a time estimate.

## What the fixture observed

The public `show_marker(elapsed_ms)` must return true at and after 2,500 ms. The test oracle uses the same eight literal cases before and after: 0, 1,999, 2,000, 2,499, 2,500, 2,501, 2,999 and 3,000 ms. The oracle was run against the unfixed fixture at 2026-12-30T00:14:53Z, before preparing the inclusive source fix. No expected result changes by branch or route.

| Branch | Baseline failing inputs (ms) | Raw pick exit / conflicted paths | Raw pick failing inputs (ms) | Final failures, pick / direct | Final hunks, pick / direct |
|---|---|---|---|---|---|
| Unchanged control | 2,500 | 0 / 0 | none | 0 / 0 | 1 / 1 |
| Moved implementation | 2,500 | 1 / 1 (`marker.py`) | not runnable until resolved | 0 / 0 | 1 / 1 |
| Whole-second display units | 2,500; 2,501; 2,999 | 0 / 0 | 2,000; 2,499 | 0 / 0 | 1 / 1 |

The frozen change turns `>` into `>=`; upstream passes all eight. On the moved release, repair preserves the old public shim and puts the inclusive comparison in `placement.py`. On the units release, the same source line merged cleanly, but an earlier change in `ticks.py` maps 2,000, 2,499 and 2,500 ms to the same whole-second value. The replay newly shows the marker too early at 2,000 and 2,499 ms. Repair compares exact public milliseconds and removes the unused conversion import. Both routes finish with identical tested outputs and staged diff **within each branch**. No claim about all possible production inputs, other Git configurations, how often clean picks fail, or which authoring workflow humans complete faster follows from six constructed routes.

Completed runs ended at 2026-12-30T00:17:56Z and 2026-12-30T00:18:20Z (server UTC); run 2 used an independent copy of only the fixture and calculator files. The 26,985-byte raw JSONs were byte-identical, SHA-256 `bcab049e4734130d227c9a43a719c29a30adfa07a1c33a9c5039efe52a716c18`. Each full run recorded 1,327,104 allocated bytes when summing the larger of each repo's initial and final snapshots, including `.git`; only one scratch repo existed at a time. The six-route runs, bounded setup checks, copies and evidence were kept below the 64 MiB cap; no database/WAL, site preview or site checkout copy was used.

## What the worksheet assumes

Hold review ownership and waiting time fixed. Start **after** the shared source fix is written and reviewed; exclude that sunk cost. Count incremental active effort for both routes, including setup/test handling under the relevant authoring column, failed-pick diagnosis and repair under pick repair, and active review/re-review under each route's review minutes. Do not double-count. Use your own loaded hourly rates (USD in this CSV). No CI wait, merge queue or calendar idle minutes are priced. For additive release totals assume no cross-branch reuse or dependencies in the entered minutes; charge shared effort once if it exists, and compare mixes manually if you cannot allocate it cleanly.

Use `P` for apply/prep author minutes, `R` for repair author minutes, `D` for direct-edit author minutes, `Vp` and `Vd` for active review minutes, and `A` and `B` for positive author and reviewer hourly rates. Pick labor is `(A × (P + R) + B × Vp) / 60`; direct labor is `(A × D + B × Vd) / 60`. At equal total cost, `R* = D − P + (B/A) × (Vd − Vp)`. Below `R*` pick costs less; at equality they're tied on labor; above `R*` direct edit costs less. A negative `R*` means direct edit is cheaper even before repair. If reviewers send extra rounds as repair grows, revise the review-minute input rather than treating a fixed threshold as universal. A lower cost is not a reason to accept a candidate that fails its branch behavior check.

At **assumed** $80/hour author, $120/hour reviewer, 3 vs. 15 author minutes excluding repair, and 10 vs. 8 review minutes (pick vs. direct), equal cost is **9 repair minutes**. Pick costs $32, $36 or $40 at 6, 9 or 12 minutes; direct costs $36 in each case. The defaults illustrate a $68 mixed strategy (direct edit moved, pick plus repair units) versus $72 either all-pick or all-direct for the two releases. The fixture has no clock data on human work and did not produce these inputs.

## Sources

[1] https://git-scm.com/docs/git-cherry-pick/2.39.3 — Git cherry-pick manual (2.39.3 edition served for Git 2.43)
[2] https://git-scm.com/docs/git-diff/2.43.0 — Git 2.43 diff manual
[3] https://git-scm.com/docs/git-ls-files — Git ls-files manual
