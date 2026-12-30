# Offline CODEOWNERS patch comparison

The fixture holds one bug fix and one regression suite constant. A catalog page-size limit should be 25, not 24. The two larger alternatives pretty-print the same JSON, once under `catalog/` and once under `mobile/`. The files parse to the same objects before and after. There is no AI model run, live PR, simulated approval, or observed human time.

## Reproduce

Requires Git and Python 3 (recorded: Git 2.43.0 and CPython 3.12.3). From the workspace root, use an assigned, writable `TMPDIR`:

```sh
fixture=research/evidence/ai-patch-codeowners-review-cost-2026
python3 -B "$fixture/run_fixture.py" > "$TMPDIR/owners-a.json"
python3 -B "$fixture/run_fixture.py" > "$TMPDIR/owners-b.json"
cmp "$TMPDIR/owners-a.json" "$TMPDIR/owners-b.json"
python3 -B "$fixture/worksheet.py" "$TMPDIR/owners-a.json" > "$TMPDIR/cost-a.csv"
python3 -B "$fixture/worksheet.py" "$TMPDIR/owners-b.json" > "$TMPDIR/cost-b.csv"
cmp "$TMPDIR/cost-a.csv" "$TMPDIR/cost-b.csv"
cmp "$fixture/fixture-results.json" "$TMPDIR/owners-a.json"
cmp "$fixture/scenarios.csv" "$TMPDIR/cost-a.csv"
```

The script initializes a fresh, remote-free Git repository inside `TMPDIR`, not a copy or clone of the site. The three heads share the same base commit, with two non-overlapping, root-anchored directory rules in its `.github/CODEOWNERS`. The script reads those rules from `main`, enumerates each patch using `git diff --name-only -z BASE HEAD --`, and counts additions and deletions using `git diff --numstat`.[3] On a real GitHub PR, the patch comparison is three-dot (merge base to head), while the ownership file comes from the PR's base branch, not the merge base or proposed head.[4][1] Those two base revisions coincide in this fixture.

## Fixture observations

| Patch | Incidental change | Files | Added / deleted | Deduplicated owner teams | Fixed suite |
|---|---|---:|---:|---|---:|
| Minimal | None | 2 | 18 / 1 | Catalog | 3/3 |
| Same owner | `catalog/labels.json` | 3 | 22 / 2 | Catalog | 3/3 |
| Cross owner | `mobile/labels.json` | 3 | 22 / 2 | Catalog, Mobile | 3/3 |

The hand-labeled `manifest.json` specifies both paths and expected teams independently of the matcher. All rows matched. The scoped implementation-and-test diffs were identical byte for byte. Running the same test bytes against the old code failed the at-cap and over-cap checks with `24 != 25`; no imports or setup failed. All three candidate heads passed every check. Two independent runs yielded byte-identical JSON and CSV; unittest’s runtime field is stripped because elapsed time is not a result. `fixture-results.json` preserves the paths, per-file counts, team matches and sanitized test output.

In the same-owner case, cleanup drops a file but does not remove a team. If the edit actually asks that team to make a separate decision, see the [AI pull request guide on giving reviewers a distinct decision](/posts/ai-pr-review-time-optimization-2026/). This example keeps one functional change in one PR, not a second PR for accidental reformatting.

## Cost scenarios (hypothetical USD per PR)

Assume Catalog reviews the fix either way. Under the illustrative team policy, Mobile assigns one person to check its touched paths, even for incidental changes. A requested team with no substantive work contributes zero labor. GitHub documents automatic requests and optional required approval as separate concepts.[1] Rulesets can also require specific teams for matching paths or add them for visibility with no required approval.[2] Don't assume you can drop a required review; check the candidate against the actual policy and all affected behavior first. Leave any necessary cross-team edit and review in place.

- Avoided review labor = sum over teams that would no longer do work of `(active review minutes / 60) × loaded hourly rate`. Count a person’s same review only once.
- Cost to narrow = `(author cleanup minutes + active retest minutes) × author loaded hourly rate / 60 + incremental retry fee`. Exclude unattended CI time and sunk generation or testing charges. Only enter a retry fee that the narrowing would add.
- Net if narrowed = avoided review labor minus narrowing cost. A positive result favors narrowing on this labor-and-fee model; zero is a tie. A negative result does not justify keeping risky or unwanted edits.

With 12 minutes of Mobile review at $150/h, the avoided labor is $30. At $120/h for the author, 3 minutes of active retest and a $2 incremental retry fee, narrowing costs $18 at 5 cleanup minutes, $30 at 11, and $42 at 17. The net is +$12, $0, and −$12. The visibility-only cross-team control and the same-owner control both avoid $0. If retest plus fees already cost more than the avoided labor, there is no nonnegative cleanup break-even.

The matcher is deliberately limited to the two fixture paths: no wildcard precedence, multiple owners on a pattern, renames, permissions, team delegation, stale approvals, or other branch rules are implemented. The full forge configuration and team policy decide who must review in practice. No queue delay, defect risk, within-team reading effort, review throughput, or time measurements are priced here. A line count is used only to match the two larger variants, not as a cost driver.

## Sources

[1] https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/about-code-owners — GitHub Docs: About code owners
[2] https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/available-rules-for-rulesets — GitHub Docs: Available rules for rulesets
[3] https://git-scm.com/docs/git-diff — Git documentation: git-diff
[4] https://docs.github.com/en/pull-requests/collaborating-with-pull-requests/proposing-changes-to-your-work-with-pull-requests/about-comparing-branches-in-pull-requests — GitHub Docs: Branches
