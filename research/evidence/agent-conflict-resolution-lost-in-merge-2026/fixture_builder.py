#!/usr/bin/env python3
"""v2: fresh repo per (shape, arm). Deterministic. Writes measurements.json."""
import json, os, shutil, subprocess, tempfile, datetime

OUT = os.environ["FIXTURE_OUT"]
TMP = os.environ["TMPDIR"]
TOK = "TOKEN_MARKER"

def run(root, *args, check=True):
    p = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True)
    if check and p.returncode != 0:
        raise RuntimeError(f"git {args} -> {p.returncode}: {p.stderr}")
    return p

def newrepo(root):
    os.makedirs(root, exist_ok=True)
    run(root, "init", "-q", "-b", "main")
    run(root, "config", "user.email", "r@example.invalid")
    run(root, "config", "user.name", "Researcher")
    run(root, "config", "commit.gpgsign", "false")
    run(root, "config", "merge.conflictStyle", "merge")

def wr(root, rel, text):
    p = os.path.join(root, rel)
    if os.path.dirname(rel):
        os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w") as f:
        f.write(text)

def commit_all(root, msg):
    run(root, "add", "-A")
    run(root, "commit", "-q", "-m", msg)

# ---------------- shape definitions: base files, A files, B files, arms
BASE_C = "def compute(items, strict=False):\n    return sum(items)\n"
A_C    = "def compute(items, strict=False):\n    if not items:\n        return 0\n    return sum(items)\n"
B_C    = "def compute(items, strict=False):\n    guard = strict        # " + TOK + "\n    return sum(items) + 1\n"
UNION_C = ("def compute(items, strict=False):\n    if not items:\n        return 0\n"
           "    guard = strict        # " + TOK + "\n    return sum(items) + 1\n")
DROP_C  = "def compute(items, strict=False):\n    if not items:\n        return 0\n    return sum(items) + 1\n"

SHAPES = {}

SHAPES["same_function"] = {
    "base": {"compute.py": BASE_C},
    "a": {"compute.py": A_C},
    "b": {"compute.py": B_C},
    "arms": {"take_a": {"compute.py": A_C}, "take_b": {"compute.py": B_C},
             "union": {"compute.py": UNION_C}, "hand_merge": {"compute.py": DROP_C}},
    "token": TOK,
}

ALPHA_A = "def alpha():\n    guard = True\n    return 10\n"
BETA_A  = "def beta():\n    return 20\n"
ALPHA_B = "def alpha():\n    return 10\n"
BETA_B  = "def beta():\n    return 20\n    extra = 1     # " + TOK + "\n"
SHAPES["two_files"] = {
    "base": {"alpha.py": "def alpha():\n    return 1\n", "beta.py": "def beta():\n    return 2\n"},
    "a": {"alpha.py": ALPHA_A, "beta.py": BETA_A},
    "b": {"alpha.py": ALPHA_B, "beta.py": BETA_B},
    "arms": {
        "take_a":    {"alpha.py": ALPHA_A, "beta.py": BETA_A},
        "take_b":    {"alpha.py": ALPHA_B, "beta.py": BETA_B},
        "union":     {"alpha.py": ALPHA_A, "beta.py": BETA_B},
        "hand_merge": {"alpha.py": ALPHA_A, "beta.py": BETA_A},   # drops B's beta line
    },
    "token": TOK,
}

SHAPES["delete_modify"] = {
    "base": {"legacy.py": "def legacy():\n    return 0\n"},
    "a": {},                                              # A deletes the file
    "b": {"legacy.py": "def legacy():\n    return 0\n\nKEEP_MARKER = 1\n"},
    "arms": {
        "take_a":     {},
        "take_b":     {"legacy.py": "def legacy():\n    return 0\n\nKEEP_MARKER = 1\n"},
        "union":      {"legacy.py": "def legacy():\n    return 0\n\nKEEP_MARKER = 1\n"},
        "hand_merge": {"legacy.py": "def legacy():\n    return 0\n"},
    },
    "token": "KEEP_MARKER",
}

SHAPES["rename_modify"] = {
    "base": {"worker.py": "def work():\n    return 0\n"},
    "a": {"worker_v2.py": "def work():\n    return 1\n"},   # rename + modify
    "b": {"worker.py": "def work():\n    return 0\n\nRENAME_MARKER = 1\n"},
    "arms": {
        "take_a":     {"worker_v2.py": "def work():\n    return 1\n"},
        "take_b":     {"worker.py": "def work():\n    return 0\n\nRENAME_MARKER = 1\n"},
        "union":      {"worker_v2.py": "def work():\n    return 1\n\nRENAME_MARKER = 1\n"},
        "hand_merge": {"worker_v2.py": "def work():\n    return 1\n"},
    },
    "token": "RENAME_MARKER",
}

def build(root, shape):
    newrepo(root)
    for rel, txt in shape["base"].items():
        wr(root, rel, txt)
    commit_all(root, "base")
    run(root, "checkout", "-q", "-b", "feature-a")
    for rel, txt in shape["base"].items():
        p = os.path.join(root, rel)
        if rel not in shape["a"] and os.path.exists(p):
            os.remove(p)
    for rel, txt in shape["a"].items():
        wr(root, rel, txt)
    commit_all(root, "A")
    run(root, "checkout", "-q", "main")
    run(root, "checkout", "-q", "-b", "feature-b")
    for rel, txt in shape["base"].items():
        p = os.path.join(root, rel)
        if rel not in shape["b"] and os.path.exists(p):
            os.remove(p)
    for rel, txt in shape["b"].items():
        wr(root, rel, txt)
    commit_all(root, "B")
    run(root, "checkout", "-q", "feature-a")

def classify(text, token):
    hits = []
    for ln in text.splitlines():
        if token in ln:
            hits.append("deletion" if ln.startswith("-") else
                        "addition" if ln.startswith("+") else "context")
    if not hits:
        return {"present": False, "as": "absent", "n": 0}
    return {"present": True, "as": "deletion" if "deletion" in hits else hits[0],
            "n": len(hits), "kinds": hits}

def measure(root):
    par = run(root, "rev-list", "--parents", "-n1", "HEAD").stdout.split()
    out = {"commit": par[0][:12], "parents": [p[:12] for p in par[1:]],
           "parent_count": len(par) - 1, "methods": {}}
    cmds = {
        "diff_first_parent":  ["diff", "HEAD^1"],
        "diff_first_parent_stat": ["diff", "--stat", "HEAD^1"],
        "diff_second_parent": ["diff", "HEAD^2"],
        "diff_three_dot":     ["diff", "HEAD^1...HEAD^2"],
        "show_remerge_diff":  ["show", "--remerge-diff", "--format=%h"],
        "log_m_first_parent": ["log", "-m", "--first-parent", "-p", "--format=%h"],
        "show_default":       ["show", "--format=%h"],
    }
    for name, args in cmds.items():
        p = run(root, *args, check=False)
        out["methods"][name] = {"rc": p.returncode, "text": p.stdout}
    return out

def main():
    if os.path.isdir(OUT):
        shutil.rmtree(OUT)
    os.makedirs(OUT, exist_ok=True)
    base_dir = tempfile.mkdtemp(prefix="fx2-", dir=TMP)
    res = {"git_version": subprocess.run(["git", "--version"], capture_output=True,
                                         text=True).stdout.strip(),
           "started_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
           "shapes": {}}
    for sname, shape in SHAPES.items():
        srec = {"arms": {}}
        for arm, files in shape["arms"].items():
            root = os.path.join(base_dir, f"{sname}__{arm}")
            build(root, shape)
            m = run(root, "merge", "--no-ff", "feature-b", check=False)
            conflicted = [l[3:] for l in run(root, "status", "--porcelain").stdout.splitlines()
                          if l[:2].strip() in ("UU", "AA", "DU", "UD", "AU", "UA", "DD")]
            rec = {"merge_conflict": m.returncode != 0,
                   "merge_out": (m.stdout + m.stderr)[:500],
                   "conflicted": conflicted}
            if m.returncode == 0:
                rec["note"] = "merge auto-resolved; arm not exercised"
                srec["arms"][arm] = rec
                continue
            # apply resolution: dict of files to write; everything else in tree stays
            for rel, txt in files.items():
                wr(root, rel, txt)
            for rel in conflicted + [r for r in shape["base"] if r not in files]:
                p = os.path.join(root, rel)
                if rel not in files and os.path.exists(p):
                    os.remove(p)
            run(root, "add", "-A")
            c = run(root, "commit", "-q", "--no-edit", check=False)
            if c.returncode != 0:
                rec["error"] = "commit failed: " + c.stderr[:300]
                srec["arms"][arm] = rec
                continue
            rec.update(measure(root))
            rec["resolved_tree"] = sorted(
                run(root, "ls-tree", "-r", "--name-only", "HEAD").stdout.split())
            rec["token_in_resolution"] = any(
                shape["token"] in open(os.path.join(root, f)).read()
                for f in rec["resolved_tree"] if os.path.isfile(os.path.join(root, f)))
            for k, v in rec["methods"].items():
                v["token_hit"] = classify(v.pop("text"), shape["token"])
            srec["arms"][arm] = rec
        res["shapes"][sname] = srec
    res["finished_utc"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
    res["base_dir"] = base_dir
    with open(os.path.join(OUT, "measurements.json"), "w") as f:
        json.dump(res, f, indent=1)
    # compact matrix
    print("shape | arm | conflict | " + " | ".join(["HEAD^1", "HEAD^2", "3dot", "remerge", "log-m"]))
    for s, sr in res["shapes"].items():
        for a, ar in sr["arms"].items():
            if "methods" not in ar:
                print(f"{s} | {a} | {ar.get('merge_conflict')} | SKIP {ar.get('note','')}")
                continue
            row = []
            for m in ("diff_first_parent", "diff_second_parent", "diff_three_dot", "show_remerge_diff", "log_m_first_parent"):
                t = ar["methods"][m]["token_hit"]
                row.append(f"{t['as']}({t['n']})")
            print(f"{s} | {a} | {ar['merge_conflict']} | " + " | ".join(row)
                  + f" | token_in_tree={ar['token_in_resolution']}")
    print("\nGIT:", res["git_version"])
    print("base_dir:", base_dir)

main()
