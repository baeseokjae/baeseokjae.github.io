# Reproduction method — agent-conflict-resolution-lost-in-merge-2026

Machine: research host, Linux. Git: `git version 2.43.0`. Strategy: `ort`
(git's default for two-parent merges since 2.34). Offline; no network access needed.
Raw record: `measurements.json` (same directory). Builder: `fixture_builder.py`.

## What was built
Four conflict shapes, each a fresh repository under `$TMPDIR` (never inside the site
working tree, never hard-linked or cloned):

| shape | base | branch A (first parent) | branch B (merged in) |
|---|---|---|---|
| `same_function` | `compute.py` one-line function | adds guard clause `if not items: return 0` | adds `guard = strict  # TOKEN_MARKER` and `+ 1` on return |
| `two_files` | `alpha.py`, `beta.py` | edits `alpha.py` | edits `beta.py` (token on its added line) |
| `delete_modify` | `legacy.py` | deletes the file | adds `KEEP_MARKER = 1` |
| `rename_modify` | `worker.py` | renames to `worker_v2.py` + edits body | adds `RENAME_MARKER = 1` |

A unique marker token is planted on a line that **branch B adds**. That token is the
probe: if it is absent from the resolved tree, the resolution silently dropped B's line.

## Resolution arms
`take_a` (resolve to A's file exactly), `take_b` (resolve to B's file exactly),
`union` (keep both sides — what an agent that concatenates produces),
`hand_merge` (keep A, accept B's other edits, **drop B's added line** — the failure mode).

## Measurement
After committing the merge (`git commit --no-edit`), the builder records seven commands
per (shape, arm) cell:

    git diff HEAD^1                        # first-parent diff
    git diff --stat HEAD^1                 # first-parent stat (diagnostic)
    git diff HEAD^2                        # second-parent diff
    git diff HEAD^1...HEAD^2               # merge-base -> second parent
    git show --remerge-diff --format=%h    # resolution vs re-merged conflict tree
    git log -m --first-parent -p --format=%h   # first-parent history form
    git show --format=%h                   # plain show (diagnostic)

Five of the seven are classified and tabulated (`diff HEAD^1`, `diff HEAD^2`, the
three-dot diff, `--remerge-diff`, and `log -m --first-parent`); the two diagnostics
remain in the raw record only. The article's `--remerge-diff` command adds `-M`;
re-running every cell with `-M` produced identical marker classifications.

Each output is scanned for the marker token and the hit classified as `deletion`
(line begins with `-`), `addition` (`+`), `context`, or `absent`.

## Result (counts are cells, out of 4 shapes)
- dropping arm loses the token from the tree: 4/4
- first-parent diff shows the drop as a deletion: 0/4
- second-parent diff shows the drop as a deletion: 4/4
- `--remerge-diff` shows the drop as a deletion: 4/4
- three-dot diff shows the drop as a deletion: 0/4

## Bounds
Synthetic fixture, 1–2 files, ~4 lines each, UTF-8 no CRLF, no binary, single git
version, single strategy, two-parent merges only. Run time < 2 s; no bounded-crawl
sampling was required because the whole experiment is local and deterministic.
Nothing here measures how often real teams drop a line — only whether the commands
can reveal a drop that has happened.
