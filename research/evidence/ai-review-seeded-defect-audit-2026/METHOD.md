# Evidence: ai-review-seeded-defect-audit-2026

What this directory contains, and what it does not.

## Sources (real, captured)

`sources/` holds the five primary pages cited in `research/ai-review-seeded-defect-audit-2026.json`,
fetched with `curl -sSL` (HTTP 200) at the timestamps recorded per source. `sources.json`
lists byte size and sha256 for every file, so a later reader can tell whether the text changed.

| id | url as requested | served as | bytes | checked_at (UTC) |
|---|---|---|---|---|
| S1 | https://cursor.com/docs/bugbot | https://docs.grok.com/build/agents-window/bugbot | 817,850 | 2026-12-25T06:14:29Z |
| S2 | https://docs.github.com/en/rest/pulls/comments | same | 466,933 | 2026-12-25T06:14:32Z |
| S3 | https://www.coderabbit.ai/pricing | same | 517,002 | 2026-12-25T06:14:32Z |
| S4 | https://www.greptile.com/benchmarks | same | 334,913 | 2026-12-25T06:14:32Z |
| S5 | https://docs.github.com/en/copilot/how-tos/use-copilot-agents/use-code-review | same | 792,148 | 2026-12-25T06:14:33Z |

S1's redirect is unexplained: the served page calls the client "Grok Build" while linking to
cursor.com. Statements attributed to S1 are from the served text, and the discrepancy is
flagged in the brief rather than resolved.

## Fixture (generated, verified and shipped)

`fixture/` is the twenty-defect fixture described in the article, and it is the generator's
output, not a specification. It was produced on 2026-12-25 in this workspace:

- `fixture/generate.py` writes the five-module `ordersvc` base tree, the twenty single-hunk
  patches and `fixture/manifest.json`. The seed is fixed (`rockb-seeded-review-2026-12-25`)
  and the generator's own sha256 is recorded in the manifest, so regeneration is checkable.
- `fixture/manifest.json` records all twenty defects: id, class, file, `line_span`,
  `expected_severity`, `diff_sha256` and patch path. Five classes, four defects each.
- `fixture/patches/*.diff` are the twenty patches. Each is one hunk in one file, and each
  file's sha256 matches the `diff_sha256` in the manifest.
- `fixture/verify.py` copies the base tree per defect, applies one patch and runs all twenty
  behaviour probes in a fresh interpreter. `fixture/verification.json` is its recorded
  output: base probes 20/20 passing, one hunk per patch, every patch flipping its own probe
  from passing to failing. It also records the collateral failures (B2 -> C4, D1;
  D3 -> E1, E3, E4; D4 -> E2) that the article describes as coupling.

Determinism was checked by running `generate.py` twice into separate scratch copies and
diffing the trees: byte-identical, and identical to the shipped files. No network, no
reviewer and no product was involved.

## Scoring prototype (real, run)

`scoring/score.py` implements the matching contract the article publishes: a comment matches
a manifest defect when the path is equal and [original_line, line] intersects the defect's
line_span; further matches are duplicates, matches on nothing are false alarms; comments from
authors outside `--authors` are ignored so a human reviewer cannot inflate a bot's score. It
also prices false alarms in reviewer minutes and money. It accepts the published manifest
shape (an object with a `defects` list) as well as a bare JSON list, and it counts `planted`
per class from the manifest it is given rather than assuming four.

`scoring/selftest.py` is the asserting test: 43 checks over the shipped sample inputs
(detection, duplicates, false alarms, author filtering in both directions, the derived
denominators on a subset manifest, the triage formula, the published fixture manifest loading
with 20 defects and 5 classes, bare-list acceptance and rejection of an object with no
`defects` key). It exits non-zero on any mismatch; a deliberate one-value change was run in
scratch and returned exit 1 with the failing assertion named.

`scoring/selftest.out` is the recorded output of the scorer against **synthetic** inputs:
`sample-manifest.json` (8 defects, 2 classes) and two hand-written comment exports
`sample-comments-bot-a.json` / `sample-comments-bot-b.json`. It proves the counting,
de-duplication, author filtering and triage arithmetic. **It is not a reviewer run and no
detection rate in it describes any product.** The names "bot-a"/"bot-b" are fixtures.

`scoring/fixture-transcript.txt` records the scorer running against the published
`fixture/manifest.json`: an empty export (`empty-export.json`) scores 0 detected / 20 missed
with 4 planted per class, and a hand-written synthetic probe export (`probe-comments.json`)
exercises detection, duplicate and false-alarm counting on the real fixture paths. Both
exports are synthetic; neither is a product result.

Reproduce:

```
cd research/evidence/ai-review-seeded-defect-audit-2026/scoring
python3 selftest.py
python3 score.py sample-manifest.json sample-comments-bot-a.json --authors bot-a \
  --minutes-per-triage 2 --rate-per-hour 90 --weights sample-weights.json
python3 score.py ../fixture/manifest.json empty-export.json
```

### Limitation the self-test encodes

bot-b's noise comments on `src/app/config.py` at lines 300, 312, 320, 330, 340, 350 are all
false alarms in intent, but the comment at 330-331 falls inside defect D08's span [327,331],
so the line rule scores it as a detection (config-default shows 2/4 instead of 1/4). Line
proximity is a proxy for "the reviewer found the defect", and a comment that merely touches
the same lines scores as a hit. `selftest.py` asserts this count, so the behaviour cannot
change silently. The article states the limitation and offers the mitigation: adjudicate
matched comments by reading them (or require a class keyword in the body) before trusting a
per-class number. This is also why the manifest records a line span rather than a single
line - the wider the span, the easier a coincidental hit.

## What was not done

- No AI reviewer was run. No repository, token, installation or paid plan was available in
  this window, and CodeRabbit's public pricing page offers free only during a trial (S3).
  Therefore no detection rate exists to publish, and none is asserted.
- No live call to the GitHub review-comments endpoint was made; only its documented shape
  was verified (S2). The comment exports in `scoring/` are hand-written fixtures.
- The article's provenance sentence about a 2026 second-hand benchmark is limited to what is
  checkable: the two figures match the vendor benchmark's, dated July 2025, whose five tools
  exclude Qodo, and the 2026 page named as the source is not linked, so it was not retrieved.
