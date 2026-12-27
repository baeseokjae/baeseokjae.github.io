#!/usr/bin/env python3
"""Build a small deterministic git fixture and measure what a history rewrite
does to review anchors recorded against patch v1.

Anchors are (file, line, line-text) triples. For every rewrite arm the harness
re-resolves each anchor in the rewritten tree and classifies the outcome:
  S  same line, same content           (nothing to re-read)
  R  content found elsewhere            (re-read to re-approve)
  D  content no longer present          (anchor detaches / outdated)
  X  old line index now holds unrelated code while the reviewed text still
     exists elsewhere in the file       (line-index rebinding, no warning)
"""
import json
import os
import re
import shutil
import subprocess
import time

ROOT = os.environ["TMPDIR"]
BASE = os.path.join(ROOT, "fixture")
OUT = os.path.join(ROOT, "cells.json")

MODULE = '''"""Order pricing module."""
from __future__ import annotations

DEFAULT_CURRENCY = "USD"
MAX_ITEMS = 100


def _clamp(value, low, high):
    if value < low:
        return low
    if value > high:
        return high
    return value


def total(items, currency=DEFAULT_CURRENCY):
    """Return the order total in the given currency."""
    if not items:
        return 0
    if len(items) > MAX_ITEMS:
        raise ValueError("too many items")
    amount = 0
    for item in items:
        amount += item["price"] * item.get("qty", 1)
    return {
        "currency": currency,
        "amount": round(amount, 2),
    }


def receipt(order, buyer):
    lines = [
        "RECEIPT",
        f"buyer: {buyer}",
        f"currency: {order['currency']}",
        f"amount: {order['amount']}",
    ]
    return "\\n".join(lines)
'''

TEST = '''"""Tests for pricing."""
from pricing import receipt, total


def test_total_empty():
    assert total([]) == 0


def test_total_simple():
    order = total([{"price": 10.0, "qty": 2}])
    assert order["amount"] == 20.0
    assert order["currency"] == "USD"


def test_receipt_lines():
    text = receipt({"currency": "USD", "amount": 20.0}, "ada")
    assert text.splitlines()[0] == "RECEIPT"
'''

CONFIG = '''{
  "currency": "USD",
  "max_items": 100,
  "rounding": 2
}
'''


def git(*args, cwd):
    return subprocess.run(["git", *args], cwd=cwd, check=True,
                          capture_output=True, text=True).stdout


def write(path, text):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def commit(repo, msg, files):
    for rel, text in files.items():
        write(os.path.join(repo, rel), text)
    git("add", "-A", cwd=repo)
    git("commit", "-q", "-m", msg, cwd=repo)
    return git("rev-parse", "HEAD", cwd=repo).strip()


def lines(text):
    return text.split("\n")


def resolve(new_text, old_line, old_content):
    ls = lines(new_text)
    same_line = old_line <= len(ls) and ls[old_line - 1] == old_content
    found = [i + 1 for i, l in enumerate(ls) if l == old_content]
    new_line = found[0] if len(found) == 1 else (found if found else None)
    if same_line:
        state = "S"
    elif found:
        occupies = old_line <= len(ls) and ls[old_line - 1].strip() != ""
        state = "X" if occupies else "R"
    else:
        state = "D"
    return state, new_line, len(found)


HUNK_RE = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")


def hunks(patch):
    """Return list of (file, new_start, new_len, body) for a unified patch."""
    out, cur, fname = [], None, None
    for line in patch.split("\n"):
        if line.startswith("+++ b/"):
            fname = line[6:]
            continue
        m = HUNK_RE.match(line)
        if m:
            if cur:
                out.append(cur)
            cur = [fname, int(m.group(1)), int(m.group(2) or 1), []]
            continue
        if cur is not None:
            cur[3].append(line)
    if cur:
        out.append(cur)
    return [(f, s, n, "\n".join(b)) for f, s, n, b in out]


def patch_of(repo, base, head, path=None):
    if path is None:
        return git("diff", "-U3", base, head, cwd=repo)
    return git("diff", "-U3", base, head, "--", path, cwd=repo)


def fresh(name):
    dst = os.path.join(ROOT, name)
    if os.path.exists(dst):
        shutil.rmtree(dst)
    subprocess.run(["git", "clone", "-q", BASE, dst], check=True,
                   capture_output=True)
    git("config", "user.email", "harness@example.invalid", cwd=dst)
    git("config", "user.name", "harness", cwd=dst)
    return dst


def cell(arm, repo, base, head, anchor, patch):
    state, new_line, hits = resolve(anchor_text(repo, head, anchor["file"]),
                                    anchor["line"], anchor["content"])
    delta = None
    if isinstance(new_line, int):
        delta = new_line - anchor["line"]
    overlap = [h for h in hunks(patch)
               if h[0] == anchor["file"]
               and h[1] <= anchor["line"] + 5 and h[1] + h[2] >= anchor["line"] - 5]
    return {
        "arm": arm,
        "anchor": anchor["id"],
        "file": anchor["file"],
        "old_line": anchor["line"],
        "old_content": anchor["content"],
        "new_line": new_line,
        "hits": hits,
        "line_delta": delta,
        "state": state,
        "reread_hunks": len(overlap),
    }


def anchor_text(repo, head, path):
    return git("show", f"{head}:{path}", cwd=repo)


def main():
    t0 = time.time()
    if os.path.exists(BASE):
        shutil.rmtree(BASE)
    os.makedirs(BASE)
    git("init", "-q", "-b", "main", cwd=BASE)
    git("config", "user.email", "harness@example.invalid", cwd=BASE)
    git("config", "user.name", "harness", cwd=BASE)

    commit(BASE, "base", {"pricing.py": MODULE, "test_pricing.py": TEST,
                          "config.json": CONFIG, "README.md": "demo\n",
                          "CHANGELOG.md": "0.1.0\n"})
    base_sha = git("rev-parse", "HEAD", cwd=BASE).strip()

    # --- branch feat: one commit, the change under review -------------------
    git("checkout", "-q", "-b", "feat", cwd=BASE)
    mod_v1 = MODULE.replace(
        '    amount = 0\n',
        '    if any(item["price"] < 0 for item in items):\n'
        '        raise ValueError("negative price")\n'
        '    amount = 0\n', 1)
    v1 = commit(BASE, "reject negative prices", {"pricing.py": mod_v1})
    patch1 = patch_of(BASE, base_sha, v1)
    v1_lines = lines(mod_v1)
    test_v1 = TEST
    anchors = [
        {"id": "in-hunk", "file": "pricing.py",
         "line": next(i + 1 for i, l in enumerate(v1_lines)
                      if 'any(item["price"] < 0' in l),
         "content": next(l for l in v1_lines if 'any(item["price"] < 0' in l)},
        {"id": "below-hunk", "file": "pricing.py",
         "line": next(i + 1 for i, l in enumerate(v1_lines) if l == "    amount = 0"),
         "content": "    amount = 0"},
        {"id": "test-file", "file": "test_pricing.py",
         "line": lines(test_v1).index("    assert order[\"amount\"] == 20.0") + 1,
         "content": "    assert order[\"amount\"] == 20.0"},
        {"id": "config-file", "file": "config.json",
         "line": lines(CONFIG).index('  "max_items": 100,') + 1,
         "content": '  "max_items": 100,'},
    ]
    base_patch = patch1

    results = {"git_version": git("--version", cwd=BASE).strip(),
               "anchors": anchors, "cells": [], "arms": {}}
    for a in anchors:
        results["cells"].append({"arm": "control", "anchor": a["id"],
                                 "file": a["file"], "old_line": a["line"],
                                 "old_content": a["content"],
                                 "new_line": a["line"], "hits": 1,
                                 "line_delta": 0, "state": "S",
                                 "reread_hunks": 0})
    results["arms"]["control"] = {"commit": v1, "files": 1, "note":
                                  "patch v1 as reviewed"}

    def stats(patch):
        files = len({h[0] for h in hunks(patch)})
        ins = len([l for l in patch.split("\n") if l.startswith("+")
                   and not l.startswith("+++")])
        dele = len([l for l in patch.split("\n") if l.startswith("-")
                    and not l.startswith("---")])
        return files, ins, dele

    # --- arm 1: amend, unrelated file ---------------------------------------
    r = fresh("a_amend_unrelated")
    git("checkout", "-q", "feat", cwd=r)
    write(os.path.join(r, "README.md"), "demo\n\nfixed typo\n")
    git("add", "README.md", cwd=r)
    git("commit", "-q", "--amend", "--no-edit", cwd=r)
    h = git("rev-parse", "HEAD", cwd=r).strip()
    p = patch_of(r, base_sha, h)
    for a in anchors:
        results["cells"].append(cell("amend-unrelated", r, base_sha, h, a, p))
    results["arms"]["amend-unrelated"] = {
        "commit_before": v1, "commit_after": h, "files": stats(p)[0],
        "insertions": stats(p)[1], "deletions": stats(p)[2]}

    # --- arm 2: amend, same file, line inserted above -----------------------
    r = fresh("b_amend_same_file")
    git("checkout", "-q", "feat", cwd=r)
    mod = mod_v1.replace('"""Order pricing module."""\n',
                         '"""Order pricing module."""\n# reviewed 2026-12\n')
    write(os.path.join(r, "pricing.py"), mod)
    git("add", "pricing.py", cwd=r)
    git("commit", "-q", "--amend", "--no-edit", cwd=r)
    h = git("rev-parse", "HEAD", cwd=r).strip()
    p = patch_of(r, base_sha, h)
    for a in anchors:
        results["cells"].append(cell("amend-same-file", r, base_sha, h, a, p))
    results["arms"]["amend-same-file"] = {
        "commit_before": v1, "commit_after": h, "files": stats(p)[0],
        "insertions": stats(p)[1], "deletions": stats(p)[2]}

    # --- arm 3: rebase onto base that changed a different file --------------
    r = fresh("c_rebase_other_file")
    git("checkout", "-q", "main", cwd=r)
    write(os.path.join(r, "CHANGELOG.md"), "0.1.0\n0.1.1 docs\n")
    git("add", "CHANGELOG.md", cwd=r)
    git("commit", "-q", "-m", "docs: changelog", cwd=r)
    m1 = git("rev-parse", "HEAD", cwd=r).strip()
    git("checkout", "-q", "feat", cwd=r)
    git("rebase", "-q", "main", cwd=r)
    h = git("rev-parse", "HEAD", cwd=r).strip()
    p = patch_of(r, m1, h)
    for a in anchors:
        results["cells"].append(cell("rebase-other-file", r, m1, h, a, p))
    results["arms"]["rebase-other-file"] = {
        "commit_before": v1, "commit_after": h, "files": stats(p)[0],
        "insertions": stats(p)[1], "deletions": stats(p)[2]}

    # --- arm 4: rebase onto base that edited the same file above anchor -----
    r = fresh("d_rebase_same_file")
    git("checkout", "-q", "main", cwd=r)
    helper = ('def _tax_rate(region):\n'
              '    """Return the tax rate for a region."""\n'
              '    return {"US": 0.0, "DE": 0.19}.get(region, 0.0)\n'
              '\n\n')
    mod_base2 = MODULE.replace("def total(", helper + "def total(", 1)
    write(os.path.join(r, "pricing.py"), mod_base2)
    git("add", "pricing.py", cwd=r)
    git("commit", "-q", "-m", "pricing: add tax helper", cwd=r)
    m2 = git("rev-parse", "HEAD", cwd=r).strip()
    git("checkout", "-q", "feat", cwd=r)
    git("rebase", "-q", "main", cwd=r)
    h = git("rev-parse", "HEAD", cwd=r).strip()
    p = patch_of(r, m2, h)
    for a in anchors:
        results["cells"].append(cell("rebase-same-file", r, m2, h, a, p))
    results["arms"]["rebase-same-file"] = {
        "commit_before": v1, "commit_after": h, "files": stats(p)[0],
        "insertions": stats(p)[1], "deletions": stats(p)[2]}

    # --- arm 5: merge --squash of four commits ------------------------------
    r = fresh("e_squash")
    git("checkout", "-q", "-b", "feat4", "feat", cwd=r)
    mod_c2 = mod_v1.replace("def total(", "# totals are rounded to cents\n"
                            "def total(", 1)
    commit(r, "note rounding", {"pricing.py": mod_c2})
    test_c3 = TEST.replace("def test_total_empty():",
                           "def test_total_negative():\n"
                           "    import pytest\n"
                           "    with pytest.raises(ValueError):\n"
                           "        total([{\"price\": -1.0}])\n\n\n"
                           "def test_total_empty():")
    commit(r, "test negative prices", {"test_pricing.py": test_c3})
    commit(r, "config note", {"config.json": CONFIG.replace(
        '"rounding": 2', '"rounding": 2,\n  "note": "cents"')})
    head4 = git("rev-parse", "HEAD", cwd=r).strip()
    git("checkout", "-q", "main", cwd=r)
    git("merge", "-q", "--squash", "feat4", cwd=r)
    git("commit", "-q", "-m", "squash: pricing guard and tests", cwd=r)
    sq = git("rev-parse", "HEAD", cwd=r).strip()
    p = patch_of(r, base_sha, sq)
    for a in anchors:
        results["cells"].append(cell("squash-4", r, base_sha, sq, a, p))
    results["arms"]["squash-4"] = {
        "commit_before": head4, "commit_after": sq, "files": stats(p)[0],
        "insertions": stats(p)[1], "deletions": stats(p)[2]}

    counts = {}
    for c in results["cells"]:
        counts[c["state"]] = counts.get(c["state"], 0) + 1
    results["state_counts"] = counts
    results["elapsed_sec"] = round(time.time() - t0, 2)
    results["measured_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    results["patch_v1_stats"] = {"files": stats(base_patch)[0],
                                 "insertions": stats(base_patch)[1],
                                 "deletions": stats(base_patch)[2]}
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(results, fh, indent=1)
    print(json.dumps({"state_counts": counts, "elapsed": results["elapsed_sec"],
                      "cells": len(results["cells"]),
                      "arms": results["arms"]}, indent=1))


if __name__ == "__main__":
    main()
