#!/usr/bin/env python3
"""Asserting self-test for score.py. Exit 0 = all checks pass, 1 = mismatch.

Run from this directory:  python3 selftest.py

Every number asserted here is derived from the shipped sample inputs; none of
them is a product result. sample-comments-*.json are hand-written exports for
two fictional reviewers, so this proves the counting, de-duplication, author
filtering, denominator and triage arithmetic - not any tool's detection rate.
"""
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import score as S

FIXTURE_MANIFEST = os.path.join(HERE, os.pardir, "fixture", "manifest.json")

failures = []
checks = 0


def eq(label, got, want):
    global checks
    checks += 1
    if got != want:
        failures.append(f"{label}: got {got!r}, want {want!r}")


def load(name):
    with open(os.path.join(HERE, name)) as fh:
        return json.load(fh)


def main():
    manifest = load("sample-manifest.json")
    bot_a = load("sample-comments-bot-a.json")
    bot_b = load("sample-comments-bot-b.json")
    weights = load("sample-weights.json")

    # 1. detection, duplicate and false-alarm counting for bot-a.
    a = S.score(manifest, bot_a, {"bot-a"})
    eq("bot-a comments_scored", a["comments_scored"], 6)
    eq("bot-a unguarded detected", a["per_class"]["unguarded-none-path"]["detected"], 2)
    eq("bot-a unguarded duplicates", a["per_class"]["unguarded-none-path"]["duplicates"], 1)
    eq("bot-a unguarded missed", a["per_class"]["unguarded-none-path"]["missed"], 2)
    eq("bot-a config detected", a["per_class"]["config-default-behaviour-change"]["detected"], 0)
    eq("bot-a false alarms", a["false_alarms"], 3)
    eq("bot-a planted total", a["planted_total"], 8)

    # 2. author filter excludes the human comment in both directions.
    nobody = S.score(manifest, bot_a, {"someone-else"})
    eq("author filter: comments_scored", nobody["comments_scored"], 0)
    eq("author filter: detected", sum(v["detected"] for v in nobody["per_class"].values()), 0)
    eq("author filter: all defects missed",
       sum(v["missed"] for v in nobody["per_class"].values()), 8)
    with_human = S.score(manifest, bot_a, {"bot-a", "human"})
    eq("author filter admits human: comments_scored", with_human["comments_scored"], 7)
    eq("author filter admits human: false alarms", with_human["false_alarms"], 4)

    # 3. the documented line-proximity weakness, asserted so a change is visible.
    b = S.score(manifest, bot_b, {"bot-b"})
    eq("bot-b comments_scored", b["comments_scored"], 10)
    eq("bot-b unguarded detected", b["per_class"]["unguarded-none-path"]["detected"], 3)
    # 2, not 1: the docstring comment at 330-331 falls inside D08's span [327,331].
    eq("bot-b config detected (proximity hit counted)",
       b["per_class"]["config-default-behaviour-change"]["detected"], 2)
    eq("bot-b false alarms", b["false_alarms"], 5)

    # 4. planted is counted from the manifest, not assumed to be four per class.
    a_planted = a["per_class"]["unguarded-none-path"]["planted"]
    eq("planted per class, sample manifest", a_planted, 4)
    subset = [d for d in manifest if d["id"] not in ("D03", "D08")]
    s2 = S.score(subset, [], None)
    eq("planted derived: unguarded", s2["per_class"]["unguarded-none-path"]["planted"], 3)
    eq("planted derived: config", s2["per_class"]["config-default-behaviour-change"]["planted"], 3)
    eq("planted derived: total", s2["planted_total"], 6)
    eq("planted derived: empty export detects nothing",
       s2["per_class"]["unguarded-none-path"]["detected"], 0)

    # 5. triage arithmetic: false_alarms x minutes x rate / 60.
    d_a = S.decision_table(manifest, a, weights, 2, 90)
    eq("triage minutes, bot-a", d_a["false_alarm_minutes"], 6.0)
    eq("triage cost, bot-a", d_a["false_alarm_cost"], 9.0)
    d_b = S.decision_table(manifest, b, weights, 2, 90)
    eq("triage cost, bot-b", d_b["false_alarm_cost"], 15.0)
    # The worked example in the article: 14 findings, 2 minutes, $90/hour.
    eq("worked example: 42.00",
       round(14 * 2 * 90 / 60.0, 2), 42.0)

    # 6. the published fixture manifest loads and denominates correctly (F1/F2).
    defects, meta = S.load_manifest(FIXTURE_MANIFEST)
    eq("fixture manifest entries", len(defects), 20)
    eq("fixture seed", meta.get("seed"), "rockb-seeded-review-2026-12-25")
    fx = S.score(defects, [], None)
    eq("fixture classes", fx["classes"], 5)
    eq("fixture planted total", fx["planted_total"], 20)
    for cls in sorted({d["class"] for d in defects}):
        eq(f"fixture planted {cls}", fx["per_class"][cls]["planted"], 4)
        eq(f"fixture missed {cls} (empty export)", fx["per_class"][cls]["missed"], 4)
    eq("fixture false alarms (empty export)", fx["false_alarms"], 0)

    # 7. a bare list manifest is still accepted.
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as fh:
        json.dump(manifest, fh)
        bare = fh.name
    try:
        d2, m2 = S.load_manifest(bare)
        eq("bare list manifest entries", len(d2), 8)
        eq("bare list manifest meta", m2, {})
    finally:
        os.unlink(bare)

    # 8. a manifest with no defects key is rejected rather than silently empty.
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as fh:
        json.dump({"fixture": "x"}, fh)
        bad = fh.name
    try:
        try:
            S.load_manifest(bad)
            eq("missing defects key rejected", "no error", "SystemExit")
        except SystemExit:
            eq("missing defects key rejected", "SystemExit", "SystemExit")
    finally:
        os.unlink(bad)

    print(f"self-test: {checks - len(failures)}/{checks} checks passed")
    if failures:
        for f in failures:
            print("FAIL " + f)
        return 1
    print("all assertions hold")
    return 0


if __name__ == "__main__":
    sys.exit(main())
