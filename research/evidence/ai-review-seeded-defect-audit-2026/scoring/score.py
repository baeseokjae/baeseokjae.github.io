#!/usr/bin/env python3
"""Score an AI reviewer's inline PR comments against a planted-defect manifest.

Prototype shipped with research for ai-review-seeded-defect-audit-2026.
It is deliberately small: two input files, one matching rule, one table out.

Inputs
  manifest.json  either a bare list of defects, or an object with a
                 "defects" key (the published fixture/manifest.json shape):
                 {id, class, file, line_span:[start,end], expected_severity}
  comments.json  list of {path, line, original_line, body, author, pr}

Matching rule (the whole contract, so a reader can audit it):
  A comment matches a defect when path == defect.file and the comment's line
  interval [original_line, line] intersects the defect's line_span.
  - first match on a defect  -> detected
  - further match on it      -> duplicate
  - match on no defect       -> false alarm
  Comments from authors not in --authors (default: all) are ignored, so a
  human reviewer's comments do not inflate a bot's score.

Output: per-class detected/missed/duplicates/false_alarms with `planted`
counted from the manifest you pass in, plus the false alarms priced in
reviewer minutes and money at rates the caller supplies.

Self-test: ./selftest.py asserts these counts on the shipped sample inputs and
exits non-zero on any mismatch.
"""
import argparse
import json
import sys
from collections import defaultdict


def load_manifest(path):
    """Return (defects, meta) from either accepted manifest shape.

    Accepts the published fixture shape {"defects": [...]} as well as a bare
    JSON list, so the scorer runs against the answer key this article ships.
    """
    with open(path) as fh:
        data = json.load(fh)
    if isinstance(data, dict):
        if "defects" not in data:
            raise SystemExit(f"{path}: object manifest has no 'defects' key")
        defects = data["defects"]
        meta = {k: v for k, v in data.items() if k != "defects"}
    elif isinstance(data, list):
        defects, meta = data, {}
    else:
        raise SystemExit(f"{path}: manifest must be a list or an object with "
                         f"a 'defects' key, got {type(data).__name__}")
    for i, d in enumerate(defects):
        for key in ("id", "class", "file", "line_span"):
            if key not in d:
                raise SystemExit(f"{path}: defect #{i} is missing '{key}'")
        if len(d["line_span"]) != 2:
            raise SystemExit(f"{path}: defect {d['id']} line_span must be "
                             f"[start, end]")
    return defects, meta


def interval(c):
    line = c.get("line")
    orig = c.get("original_line")
    if line is None and orig is None:
        return None
    if line is None:
        return (orig, orig)
    if orig is None:
        return (line, line)
    return (min(line, orig), max(line, orig))


def overlaps(a, b):
    return a is not None and not (a[1] < b[0] or a[0] > b[1])


def score(manifest, comments, authors=None):
    defects = {d["id"]: d for d in manifest}
    per_class = defaultdict(lambda: {"detected": 0, "missed": 0,
                                     "duplicates": 0, "false_alarms": 0})
    # Denominate from the manifest actually supplied, never from a constant:
    # a reader's fixture will not hold four defects per class.
    planted = defaultdict(int)
    for d in manifest:
        planted[d["class"]] += 1
    matched = set()
    detail = []
    for c in comments:
        if authors and c.get("author") not in authors:
            continue
        iv = interval(c)
        hits = [d for d in manifest
                if d["file"] == c.get("path") and overlaps(iv, d["line_span"])]
        if not hits:
            detail.append({"comment": c.get("body", "")[:80], "path": c.get("path"),
                           "line": iv, "result": "false_alarm", "defect": None})
            per_class["unmatched"]["false_alarms"] += 1
        else:
            d = hits[0]
            if d["id"] in matched:
                per_class[d["class"]]["duplicates"] += 1
                detail.append({"comment": c.get("body", "")[:80], "path": c.get("path"),
                               "line": iv, "result": "duplicate", "defect": d["id"]})
            else:
                matched.add(d["id"])
                per_class[d["class"]]["detected"] += 1
                detail.append({"comment": c.get("body", "")[:80], "path": c.get("path"),
                               "line": iv, "result": "detected", "defect": d["id"]})
    for d in manifest:
        if d["id"] not in matched:
            per_class[d["class"]]["missed"] += 1
    for cls, n in planted.items():
        per_class[cls]["planted"] = n

    return {"per_class": dict(per_class),
            "false_alarms": per_class["unmatched"]["false_alarms"],
            "planted_total": sum(planted.values()),
            "classes": len(planted),
            "comments_scored": sum(1 for c in comments
                                   if not authors or c.get("author") in authors),
            "detail": detail}


def decision_table(manifest, scores, weights, minutes, rate_per_hour):
    """Weighted detection and triage cost. weights: class -> 1..5."""
    rows = []
    for cls in sorted(set(d["class"] for d in manifest)):
        s = scores["per_class"].get(cls, {})
        planted = sum(1 for d in manifest if d["class"] == cls)
        det = s.get("detected", 0)
        rows.append({"class": cls, "planted": planted, "detected": det,
                     "weighted_detection": round(det * weights.get(cls, 1), 3)})
    minutes_total = scores["false_alarms"] * minutes
    return {"rows": rows,
            "weighted_total": round(sum(r["weighted_detection"] for r in rows), 3),
            "false_alarm_minutes": round(minutes_total, 2),
            "false_alarm_cost": round(minutes_total * rate_per_hour / 60.0, 2)}


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("manifest")
    p.add_argument("comments")
    p.add_argument("--authors", nargs="*", default=None)
    p.add_argument("--minutes-per-triage", type=float, default=None)
    p.add_argument("--rate-per-hour", type=float, default=None)
    p.add_argument("--weights", default=None, help="JSON file: class -> weight")
    p.add_argument("--json", action="store_true")
    a = p.parse_args(argv)

    manifest, meta = load_manifest(a.manifest)
    comments = json.load(open(a.comments))
    s = score(manifest, comments, set(a.authors) if a.authors else None)
    out = {"scores": s}
    if meta:
        out["manifest_meta"] = meta
    if a.minutes_per_triage is not None and a.rate_per_hour is not None:
        weights = json.load(open(a.weights)) if a.weights else {}
        out["decision"] = decision_table(manifest, s, weights,
                                         a.minutes_per_triage, a.rate_per_hour)
    if a.json:
        print(json.dumps(out, indent=2, sort_keys=True))
        return 0

    if meta.get("fixture"):
        print(f"manifest: {meta.get('fixture')} "
              f"({s['planted_total']} defects, {s['classes']} classes, "
              f"seed {meta.get('seed')})")
    print(f"{'class':38s} planted detected missed dup false_alarm")
    for cls in sorted(s["per_class"]):
        v = s["per_class"][cls]
        print(f"{cls:38s} {v.get('planted', '-'):>7} {v['detected']:>8} "
              f"{v['missed']:>6} {v['duplicates']:>3} {v['false_alarms']:>11}")
    print(f"\ncomments scored: {s['comments_scored']}")
    if "decision" in out:
        d = out["decision"]
        print(f"weighted detection total: {d['weighted_total']}")
        print(f"false alarms: {s['false_alarms']} -> "
              f"{d['false_alarm_minutes']} reviewer minutes -> {d['false_alarm_cost']} currency units")
    return 0


if __name__ == "__main__":
    sys.exit(main())
