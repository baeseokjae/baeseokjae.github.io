# Reproducibility record: zep-ai-agent-memory-review-2026

This directory holds the author-side check behind the numbers on
`/posts/zep-ai-agent-memory-review-2026/`. It exists because the page quotes
vendor- and paper-reported figures and performs small arithmetic on them, and a
reader should be able to confirm that the page still states the values that
were recorded — without trusting the page's own prose.

## Files

| Path | What it is |
|---|---|
| `verify_page_claims.py` | Standard-library Python 3 script. Reads the transcription, recomputes every derived figure, re-hashes and re-counts the cited fixture files, and asserts the article still contains the strings those checks are about. No network access. |
| `inputs/checked-values-2026-12-23.json` | The transcribed primary-source values with the URL and the retrieval timestamp for each source record. These are transcriptions typed from the pages, not downloads. |
| `verification-run-2026-12-23.json` | Output of the run recorded below, including per-check expected/observed values and the SHA256 of the article and transcription it was run against. |

## How to run it

```
python3 verify_page_claims.py --root <repository root>
```

Run from a clean checkout of this repository so `content/posts/` and
`research/evidence/` resolve. The script exits 0 only when all checks pass and
rewrites `verification-run-2026-12-23.json`; a failing check prints the
expected and observed values on stderr.

Recorded run on 2026-12-23T19:36:07Z: CPython 3.12.13 on
Linux-7.0.0-1020-oracle-aarch64-with-glibc2.39, 38 checks, 38 passed, 0 failed.

## What the checks cover

- Front matter: publication date unchanged, `lastmod` present in UTC,
  `draft: false`, schema name matches the slug.
- Paper transcription: all four Table 2 rows appear in the article exactly as
  recorded (score, p50 latency, latency IQR, average context tokens), the
  transcription holds four rows, and the paper page carries no Mem0 row — which
  is why the widely repeated "63.8% versus 49.0%" framing is described as
  unsupported rather than repeated as a result.
- Derived arithmetic, labelled as arithmetic in the article: DMR delta 1.4
  percentage points (and 1.5% relative, which is why the abstract's "up to
  18.5%" is kept as a quotation rather than re-derived), Table 2's implied
  89.8% latency reduction, the 98.6% context-token reduction, and 700 bytes at
  350 bytes per credit = 2 credits.
- Version and repository identity: tag `v1.0.1`, the
  `2026-12-17T15:35:50Z` publication timestamp, the 33,856 stars and 3,514
  forks as quoted with their check date.
- Fixture reference: the linked 30-case stale-fact fixture lives in a different
  slug directory, so this check re-reads that directory's case file and matrix
  CSV, confirms 30 cases, 16 data rows, 4 policies × 2 query instants × 2
  extraction arms, 480 evaluations, and that both files still hash to the
  digests recorded on 2026-12-23.
- Reader path: the single inline link to
  `/posts/zep-temporal-memory-stale-fact-fixture-2026/` is present exactly once
  in the body, and this directory's script and run record are linked in the
  article with repository paths.

## What it does not prove

- It does not re-open any source URL and makes no network call, so it cannot
  detect a transcription error in `inputs/checked-values-2026-12-23.json`. The
  independent review re-fetches each URL for that reason.
- It runs no Zep account, no Graphiti process, no graph database, no embedding
  model and no extraction model. There is no latency, cost or accuracy
  measurement of either product in this directory, and a passing run is not one.
- The fixture half of the argument models invalidation policies in pure Python.
  It says nothing about either product's runtime behaviour, and the article says
  so in the same paragraph.

## Privacy review

Reviewed 2026-12-23 before listing any of these files as public artifacts:
every file in this directory was read in full. They contain synthetic fixture
identifiers from the fixture page (`acct_1001` style entity names), publicly
published vendor and arXiv figures, arxiv/GitHub/pricing URLs, and local tool
versions. No credentials, tokens, environment variable values, personal data,
private paths, hostnames, IP addresses or third-party downloaded documents are
present. Nothing here is copied from a source under a restrictive licence; the
transcription is a set of numeric values and short quoted phrases used for
attribution. Origin: first party (authored in this repository by the page's
author).
