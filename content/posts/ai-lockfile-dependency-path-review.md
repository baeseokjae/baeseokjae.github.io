---
title: "npm lockfile review: What can you skip after an AI edit?"
description: "A one-line change added two production paths without changing a package version. Trace the paths and compare four lockfile diffs with an offline script."
date: 2026-12-31
draft: false
slug: "ai-lockfile-dependency-path-review"
tags: ["npm", "code review", "AI coding", "dependencies"]
schema: "schema-ai-lockfile-dependency-path-review"
cover:
  image: /images/ai-lockfile-dependency-path-review.png
  hidden: false
  hiddenInSingle: false
  alt: "The root already reaches leaf through service and branch. Adding branch directly gives the root a second path to leaf."
  caption: "Both paths exist after the edit. The production install contains the same packages as before."
---

An AI assistant bumps a dev tool and rewrites `package-lock.json`. You can skip the lines that only reorder JSON keys once you’ve compared the parsed records. Before you set aside the tool update, check whether any production dependency also uses the package that changed.

Then check the opposite case: **did a production dependency gain a path to a package that didn’t change?** In a small npm example, this single addition to the root’s `dependencies` in the lockfile put two unchanged records on the review list:

```diff
+ "lab-branch": "file:tarballs/lab-branch.tgz",
```

The same dependency appeared in `package.json`. If the request was only to update a dev tool, I’d ask the author to explain or split out that direct dependency before merging. A list of package versions would give me no reason to ask.

## Trace the new path past the first package

In [npm’s lockfile format](https://docs.npmjs.com/cli/v12/configuring-npm/package-lock-json/), `packages` maps installation locations to records. The root normally has the key `""`. A location such as `node_modules/lab-leaf` tells you where the package sits. To see who depends on it, follow the declarations in each parent. [npm’s Arborist documentation](https://raw.githubusercontent.com/npm/cli/v12.2.3/workspaces/arborist/README.md) distinguishes those logical connections from the directory tree.

Here’s the path key for the example, with `lab-` omitted. Each arrow means “declares a dependency on.” Only the last row starts with a development dependency.

```text
Before, retained after:
root → service → branch → leaf
root → service → shared

Added:
root → branch → leaf

Development, unchanged:
root → tool → shared
```

Stop at each package along a production path and write down how you got there. Before the edit you can stop at service, branch, leaf or shared. The new declaration adds `root → branch` and `root → branch → leaf`. Both packages were already present through service. Even a comparison of the two production installs would show the same four packages at the same versions.

For review, open the root to check intent, branch to see what the project now depends on directly, and leaf to check what comes with it. There’s no new route through service, so you don’t need to retrace its separate dependency on shared for this edit.

## Which records would each review flag?

The first method lists every changed `packages` record, ignoring object key order. The second follows production dependencies in both snapshots. It lists the last record on each added or removed path and any changed last record on a surviving path. It also includes the root if it changed. Each method counts a location once per pair.

| Lockfile edit | Changed records | Path review records | Paths missed (changed / path) |
|---|---:|---:|---:|
| Reorder keys | 0 | 0 | 0 / 0 |
| Bump tool | 1 | 0 | 0 / 0 |
| Bump shared | 1 | 1 | 0 / 0 |
| Add branch directly | 1 | 3 | 2 / 0 |

A “miss” means the list leaves out the last record on an affected production path. The root diff plainly shows the direct dependency. A person reading it could follow both paths by hand. The changed-record list alone supplies neither branch nor leaf. These counts describe what each method flags, not what a human or AI reviewer noticed.

The tool and shared updates each added two lines and removed two. Only the tool update can leave the production list. Shared still has a production parent in service, even if you first spotted it under the tool. As [npm explains for `npm ci --omit=dev`](https://docs.npmjs.com/cli/v12/commands/npm-ci/), omitted dependencies remain in the lockfile even when npm leaves them off disk. In the example, omitting dev dependencies removed tool but kept shared.

Keep the tool change in build and test review. Check the manifest, package sources, integrity changes and install settings separately. A declared path tells you nothing about whether the application imports the package or a bundler ships it.

## Reproduce the comparison offline

Save [compare.py](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ai-lockfile-dependency-path-review/compare.py) and one pair of lockfiles as `before.json` and `after.json` in the same directory. Start with the direct dependency. The script reads both files without installing packages.

```sh
python3 compare.py before.json after.json
```

| Download pair | Original | Edited |
|---|---|---|
| Key order | [before](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ai-lockfile-dependency-path-review/pairs/key-reorder/before/package-lock.json) | [after](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ai-lockfile-dependency-path-review/pairs/key-reorder/after/package-lock.json) |
| Dev tool | [before](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ai-lockfile-dependency-path-review/pairs/dev-bump/before/package-lock.json) | [after](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ai-lockfile-dependency-path-review/pairs/dev-bump/after/package-lock.json) |
| Shared package | [before](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ai-lockfile-dependency-path-review/pairs/shared-bump/before/package-lock.json) | [after](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ai-lockfile-dependency-path-review/pairs/shared-bump/after/package-lock.json) |
| Direct dependency | [before](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ai-lockfile-dependency-path-review/pairs/new-edge/before/package-lock.json) | [after](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ai-lockfile-dependency-path-review/pairs/new-edge/after/package-lock.json) |

Look for `added_paths` and compare the two `candidate_records` lists. The empty string stands for the root. The [full results with install checks](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ai-lockfile-dependency-path-review/fixture-results.json) include the actual dependency trees for all eight snapshots. The fixture used local packages containing only manifests. With Node 24.24.0 and npm 12.2.3, each snapshot passed offline clean installs with scripts disabled, once including dev dependencies and once omitting them. The installed manifests agreed with the hand trace.

Use this script only for flat, single-root npm lockfile v3 examples. For workspaces, peers, links, nested packages, optional, bundled or platform-specific dependencies, cycles or unresolved references, review the full change with npm and your deployment settings. If the script stops, don’t interpret the missing report as an empty list.

## Is the extra check worth the setup time?

Use the [review effort worksheet](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/ai-lockfile-dependency-path-review/worksheet.csv) to compare methods that cover the same paths. The [guide to review costs in AI-assisted development](/posts/mckinsey-ai-developer-productivity-2026/) explains why verification work belongs in a productivity estimate. Here that includes opening the report even when it lists nothing.

For each method, multiply records per diff by active minutes per record. Add recurring minutes per diff for running checks, reading results and handling exceptions. Multiply by the number of comparable diffs, then add one-time setup minutes. Include required build and test work on both sides.

Suppose setup takes 6 minutes and each dev-only diff removes one half-minute inspection, with all other work equal. After 12 such diffs both methods cost the same. If reading the report takes that half minute back each time, setup never pays for itself. These are assumptions, not timings.

For the direct dependency, the shorter list leaves two paths uncovered. Time the manual follow-up through branch and leaf before you call that list cheaper.
