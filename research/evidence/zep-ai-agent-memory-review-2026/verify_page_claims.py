#!/usr/bin/env python3
"""Re-derive the numbers quoted on the Zep/Graphiti review page.

The page quotes vendor- and paper-reported figures and performs a little
arithmetic on them. This script makes that arithmetic and the article's
internal consistency re-runnable without a network call: it reads the
transcribed source values in inputs/checked-values-2026-12-23.json, recomputes
every derived figure, re-counts and re-hashes the fixture files the page cites
by reference, and asserts that the article still states the strings those
checks are about.

It runs no Zep or Graphiti process, no model and no graph database. A pass
means the page is internally consistent with the recorded transcription; it is
not a measurement of either product and it cannot detect a transcription error,
which is why the independent review re-opens every source URL.

Usage:
    python3 verify_page_claims.py [--root <repo>] [--out <json path>]

Standard library only; no network access.
"""
import argparse
import hashlib
import json
import math
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

SLUG = "zep-ai-agent-memory-review-2026"
HERE = Path(__file__).resolve().parent


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class Checker:
    def __init__(self):
        self.checks = []

    def record(self, ident, kind, description, expected, observed, ok):
        self.checks.append({
            "id": ident,
            "kind": kind,
            "description": description,
            "expected": expected,
            "observed": observed,
            "status": "pass" if ok else "fail",
        })
        return ok

    def contains(self, ident, text, needle, description, kind="consistency"):
        return self.record(ident, kind, description, f"article contains {needle!r}",
                           "present" if needle in text else "absent", needle in text)

    def equals(self, ident, expected, observed, description, kind="arithmetic"):
        return self.record(ident, kind, description, expected, observed, expected == observed)


def front_matter(text):
    if not text.startswith("---\n"):
        raise SystemExit("article is missing YAML front matter")
    _, front, body = text.split("---\n", 2)
    return front, body


def csv_rows(path):
    lines = [ln for ln in path.read_text().strip().splitlines() if ln.strip()]
    header = lines[0].split(",")
    return [dict(zip(header, ln.split(","))) for ln in lines[1:]]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=HERE.parents[2])
    ap.add_argument("--out", default=str(HERE / "verification-run-2026-12-23.json"))
    args = ap.parse_args()

    root = Path(args.root).resolve()
    article_path = root / "content/posts" / f"{SLUG}.md"
    article = article_path.read_text()
    front, body = front_matter(article)
    values = json.loads((HERE / "inputs/checked-values-2026-12-23.json").read_text())
    src = values["sources"]
    s1, s2, s5 = src["S1"]["fields"], src["S2"], src["S5"]["fields"]
    s3, s4 = src["S3"]["fields"], src["S4"]["fields"]
    chk = Checker()

    # --- front matter identity -------------------------------------------
    chk.contains("frontmatter-date-preserved", front, "date: 2026-05-07 18:04:24+00:00",
                 "A refresh keeps the original publication date.", "consistency")
    chk.contains("frontmatter-draft-false", front, "draft: false",
                 "draft must be explicitly false.", "consistency")
    chk.contains("frontmatter-schema", front, f"schema: schema-{SLUG}",
                 "Article schema partial is named after the slug.", "consistency")
    lastmod = re.search(r"^lastmod: (.+)$", front, re.M)
    ok_lastmod = bool(lastmod) and lastmod.group(1).endswith("+00:00")
    chk.record("frontmatter-lastmod-utc", "consistency",
               "lastmod records the refresh instant in UTC.",
               "ISO timestamp ending +00:00",
               lastmod.group(1) if lastmod else "absent", ok_lastmod)

    # --- paper table transcription ---------------------------------------
    expected_rows = [
        "| Full context | gpt-4o-mini | 55.4% | 31.3 s | 8.76 s | 115k |",
        "| Zep | gpt-4o-mini | 63.8% | 3.20 s | 1.31 s | 1.6k |",
        "| Full context | gpt-4o | 60.2% | 28.9 s | 6.01 s | 115k |",
        "| Zep | gpt-4o | 71.2% | 2.58 s | 0.684 s | 1.6k |",
    ]
    for i, row in enumerate(expected_rows, 1):
        chk.contains(f"table2-row-{i}", body, row,
                     f"Table 2 row {i} is transcribed with the same score, latency and context figure.")
    chk.equals("table2-row-count", s2["table2_row_count"], len(s2["table2_rows"]),
               "The transcribed Table 2 has four rows and the records agree.")
    chk.equals("table2-no-mem0-row", 0, s2["occurrences_of_string_mem0_on_page"],
               "The paper page carries no Mem0 comparison row, so the 63.8-vs-49.0 claim cannot come from it.")

    # --- abstract figures and the derived arithmetic ----------------------
    chk.contains("abstract-dmr", body, "94.8% against 93.4%",
                 "The abstract's Deep Memory Retrieval pair is quoted in the article.")
    chk.contains("abstract-up-to-18-5", body, "up to 18.5%",
                 "The abstract's 'up to 18.5%' wording is quoted, not re-derived.")
    chk.contains("abstract-90-latency", body, "90% latency reduction",
                 "The abstract's 90% latency reduction is quoted with its own hedge.")
    delta = round(s1["dmr_zep_pct"] - s1["dmr_baseline_pct"], 2)
    chk.equals("arithmetic-dmr-delta", 1.4, delta,
               "94.8 - 93.4 = 1.4 percentage points; the article publishes the two scores, not a margin.")
    relative = round((s1["dmr_zep_pct"] / s1["dmr_baseline_pct"] - 1) * 100, 2)
    chk.equals("arithmetic-dmr-relative", 1.5, relative,
               "The DMR relative gain is 1.5%, which is not the 'up to 18.5%' figure; the article keeps the quote.")
    zep = next(r for r in s2["table2_rows"] if r["method"] == "Zep" and r["answer_model"] == "gpt-4o-mini")
    full = next(r for r in s2["table2_rows"] if r["method"] == "Full context" and r["answer_model"] == "gpt-4o-mini")
    latency_drop = round((full["avg_latency_s"] - zep["avg_latency_s"]) / full["avg_latency_s"] * 100, 1)
    chk.record("arithmetic-latency-drop", "arithmetic",
               "Table 2's own p50 latencies imply an 89.8% reduction, consistent with the abstract's '90%' but on a different benchmark.",
               "89.8", latency_drop, abs(latency_drop - 89.8) < 0.05)
    token_drop = round((full["avg_context_tokens_k"] - zep["avg_context_tokens_k"]) / full["avg_context_tokens_k"] * 100, 1)
    chk.record("arithmetic-context-drop", "arithmetic",
               "115k to 1.6k average context tokens is a 98.6% reduction.",
               "98.6", token_drop, abs(token_drop - 98.6) < 0.05)

    # --- the rejected Mem0 framing ---------------------------------------
    chk.contains("mem0-rejection-phrasing", body, "does not come from this table",
                 "The page states the 15-point Mem0 framing is unsupported rather than repeating it.")
    prose = " ".join(ln for ln in body.splitlines() if not ln.lstrip().startswith("#"))
    asserted = bool(re.search(r"\b(?:beats|beat)\s+Mem0\b", prose, re.I))
    chk.record("mem0-not-asserted", "consistency",
               "Outside question headings, the page must not assert a Mem0 win.",
               "no 'beats Mem0' assertion in prose",
               "assertion found" if asserted else "none found",
               not asserted)

    # --- pricing ----------------------------------------------------------
    chk.contains("pricing-flex-row", body, "| Flex | $125 | 50,000 | $25 per 10,000 |",
                 "The Flex row matches the transcribed monthly price and overage.")
    chk.contains("pricing-flex-plus-row", body, "| Flex Plus | $375 | 200,000 | $75 per 40,000 |",
                 "The Flex Plus row matches the transcribed monthly price and overage.")
    chk.equals("pricing-annual-discount", s5["annual_discount_pct"], 17,
               "The annual discount quoted as 17% matches the transcription.")
    unit_credits = math.ceil(700 / s5["credit_bytes_per_unit"])
    chk.equals("arithmetic-credit-unit", 2, unit_credits,
               "700 bytes at 350 bytes per credit is 2 credits, which the page labels as arithmetic rather than a bill.")

    # --- version and repository identity ---------------------------------
    chk.contains("version-tag", body, s4["tag_name"],
                 "The release tag quoted in the page matches the release record.")
    chk.contains("python-floor", body, f"Python {s4['python_floor']} or later",
                 "The Python version floor quoted in the page matches the release record.")
    chk.contains("release-timestamp", body, s4["published_at"],
                 "The release timestamp is quoted verbatim from the release record.")
    chk.contains("repo-stars", body, f"{s3['stars']:,} stars",
                 "The star count is quoted with a check date and as a popularity proxy.")
    chk.contains("repo-forks", body, f"{s3['forks']:,} forks",
                 "The fork count is quoted with the same check date.")

    # --- fixture reference: re-hash and re-count existing files ----------
    fx = values["fixture_reference"]
    base = root / fx["base"]
    cases_path = base / "fixtures/stale_fact_cases.json"
    csv_path = base / "results/stale_fact_matrix.csv"
    if cases_path.is_file() and csv_path.is_file():
        cases = json.loads(cases_path.read_text())["cases"]
        rows = csv_rows(csv_path)
        evaluations = sum(int(r["evaluations"]) for r in rows)
        policies = {r["policy"] for r in rows}
        modes = {r["query_mode"] for r in rows}
        arms = {r["extraction_arm"] for r in rows}
        exp = fx["expected"]
        chk.equals("fixture-case-count", exp["cases"], len(cases),
                   "The cited fixture still holds 30 synthetic cases.")
        chk.equals("fixture-matrix-rows", exp["matrix_data_rows"], len(rows),
                   "The matrix still holds 16 data rows, one per policy x instant x arm.")
        chk.equals("fixture-evaluations", exp["evaluations"], evaluations,
                   "Evaluations sum to 480 = 16 cells x 30 cases.")
        chk.equals("fixture-cell-shape", [exp["policies"], exp["query_instants"], exp["extraction_arms"]],
                   [len(policies), len(modes), len(arms)],
                   "4 policies x 2 query instants x 2 extraction arms reproduce the 16 cells.")
        for rel, want in fx["files"].items():
            got = sha256(base / rel)
            chk.equals(f"fixture-hash-{Path(rel).name}", want, got,
                       f"{rel} is byte-identical to the file the fixture page publishes.", "integrity")
    else:
        chk.record("fixture-files-present", "integrity",
                   "The cited fixture files are readable from this repository.",
                   "both files present", "missing", False)

    chk.contains("fixture-link", body, "/posts/zep-temporal-memory-stale-fact-fixture-2026/",
                 "The page links the fixture article it is citing.")
    chk.record("fixture-link-count", "consistency",
               "The fixture is linked once, inline in the body.",
               "1", str(body.count("/posts/zep-temporal-memory-stale-fact-fixture-2026/")),
               body.count("/posts/zep-temporal-memory-stale-fact-fixture-2026/") == 1)

    # --- this evidence directory is reachable by readers ----------------
    raw_base = "https://github.com/baeseokjae/baeseokjae.github.io/blob/main/research/evidence/" + SLUG
    chk.contains("evidence-script-linked", body, raw_base + "/verify_page_claims.py",
                 "The article links the script a reader can run.")
    chk.contains("evidence-record-linked", body, raw_base + "/verification-run-2026-12-23.json",
                 "The article links the recorded output of that run.")

    failed = [c for c in chk.checks if c["status"] != "pass"]
    run = {
        "schema_version": 1,
        "run_id": "zep-review-page-claim-check-20261223",
        "slug": SLUG,
        "generated_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        "script": "verify_page_claims.py",
        "invocation": "python3 verify_page_claims.py --root <repo tree>",
        "environment": {
            "python": sys.version.split()[0],
            "platform": __import__("platform").platform(),
            "network": "none",
        },
        "inputs": {
            "article": {"path": f"content/posts/{SLUG}.md", "sha256": sha256(article_path)},
            "transcription": {
                "path": "research/evidence/%s/inputs/checked-values-2026-12-23.json" % SLUG,
                "sha256": sha256(HERE / "inputs/checked-values-2026-12-23.json"),
                "transcribed_at": values["transcribed_at"],
            },
            "fixture": {
                "base": fx["base"],
                "files": {rel: sha256(base / rel) for rel in fx["files"] if (base / rel).is_file()},
                "article_url": fx["article_url"],
            },
        },
        "checks": chk.checks,
        "summary": {
            "total": len(chk.checks),
            "passed": len(chk.checks) - len(failed),
            "failed": len(failed),
            "status": "pass" if not failed else "fail",
        },
        "boundaries": values["boundaries"] + [
            "A pass here means the article states values consistent with the recorded transcription and that the cited fixture files still hash to the recorded digests. It is not a product measurement and it does not re-open the vendor URLs.",
        ],
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(run, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps(run["summary"], indent=2))
    for c in failed:
        print(f"FAIL {c['id']}: expected {c['expected']!r}, observed {c['observed']!r}", file=sys.stderr)
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
