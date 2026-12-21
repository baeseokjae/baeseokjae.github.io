#!/usr/bin/env python3
"""Shallow-workspace history matrix.

Builds a deterministic 12-commit fixture repo, clones it five ways, asks the
same 16 history questions in every arm, and records exit code / stdout /
stderr plus a verdict against the full clone. Runs each question 3 times.

stdlib only. git on PATH. No network, no model, no service.
"""
import json
import os
import shutil
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(ROOT, "fixture_src")
ARMS_DIR = os.path.join(ROOT, "arms")
REPEATS = 3

BASE_DATE = "2026-01-05T09:00:00+0000"


def run(cmd, cwd, env_extra=None):
    env = os.environ.copy()
    # Deterministic, isolated git behaviour.
    env.update({
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": os.path.join(ROOT, "gitconfig-none"),
        "GIT_TERMINAL_PROMPT": "0",
        "LC_ALL": "C",
        "TZ": "UTC",
    })
    if env_extra:
        env.update(env_extra)
    t0 = time.time()
    p = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True,
                       timeout=120)
    return {
        "cmd": cmd if isinstance(cmd, str) else " ".join(cmd),
        "exit": p.returncode,
        "stdout": p.stdout,
        "stderr": p.stderr,
        "elapsed_s": round(time.time() - t0, 4),
    }


def sh(cmd, cwd, env_extra=None):
    return run(["bash", "-lc", cmd], cwd, env_extra)


def build_fixture():
    if os.path.isdir(SRC):
        shutil.rmtree(SRC)
    os.makedirs(SRC)
    sh("git init -q -b main .", SRC)
    sh("git config user.name 'Fixture Author'", SRC)
    sh("git config user.email 'fixture@example.invalid'", SRC)
    sh("git config commit.gpgsign false", SRC)
    sh("git config tag.gpgsign false", SRC)

    shas = []
    for i in range(1, 13):
        # Each commit appends one uniquely greppable line to app.py.
        line = "line_%02d = 'MARKER%02d'\n" % (i, i)
        with open(os.path.join(SRC, "app.py"), "a") as fh:
            fh.write(line)
        day = "%02d" % i
        date = "2026-01-%02dT09:%02d:00+0000" % (i, i)
        msg = "commit %02d: add MARKER%02d" % (i, i)
        r = sh('git add -A && git commit -q -m %s' % json.dumps(msg), SRC,
               {"GIT_AUTHOR_DATE": date, "GIT_COMMITTER_DATE": date})
        if r["exit"] != 0:
            raise SystemExit("fixture commit failed: %s" % r["stderr"])
        sha = sh("git rev-parse HEAD", SRC)["stdout"].strip()
        shas.append(sha)

    # Annotated tag on commit 4.
    r = sh('git tag -a v1.0 -m "release 1.0" %s' % shas[3], SRC,
           {"GIT_COMMITTER_DATE": "2026-01-04T12:00:00+0000"})
    if r["exit"] != 0:
        raise SystemExit("tag failed: %s" % r["stderr"])

    # Feature branch cut 7 commits back (at commit 5), one commit on top.
    base_idx = 4  # commit 05
    sh("git checkout -q -b feature %s" % shas[base_idx], SRC)
    with open(os.path.join(SRC, "feature.txt"), "w") as fh:
        fh.write("feature work\nMARKER_FEATURE\n")
    r = sh('git add -A && git commit -q -m %s' % json.dumps(
        "feature commit: add MARKER_FEATURE"), SRC,
        {"GIT_AUTHOR_DATE": "2026-01-20T09:00:00+0000",
         "GIT_COMMITTER_DATE": "2026-01-20T09:00:00+0000"})
    feature_sha = sh("git rev-parse HEAD", SRC)["stdout"].strip()
    sh("git checkout -q main", SRC)

    return {
        "main_shas": shas,
        "tag": "v1.0",
        "tag_sha": shas[3],
        "feature_branch": "feature",
        "feature_base_sha": shas[base_idx],
        "feature_sha": feature_sha,
        "main_commit_count": 12,
        "app_py_lines": 12,
    }


def clone_arms(fx):
    if os.path.isdir(ARMS_DIR):
        shutil.rmtree(ARMS_DIR)
    os.makedirs(ARMS_DIR)
    url = "file://" + SRC
    specs = [
        ("full", "git clone -q %s full" % url),
        ("depth1", "git clone -q --depth 1 %s depth1" % url),
        ("ci", "git clone -q --depth 1 --single-branch --no-tags %s ci" % url),
        ("pr_initial", "git clone -q --depth 1 --single-branch --branch feature %s pr" % url),
        ("pr_all", "git clone -q --depth 1 --no-single-branch %s pr_all" % url),
    ]
    created = {}
    for name, cmd in specs:
        t0 = time.time()
        r = sh(cmd, ARMS_DIR)
        created[name] = {"cmd": cmd, "exit": r["exit"],
                         "stderr": r["stderr"], "elapsed_s": round(time.time() - t0, 4)}
        if r["exit"] != 0:
            raise SystemExit("clone %s failed: %s" % (name, r["stderr"]))

    # PR arm: bring main in at depth 1, the way a review harness does.
    pr_dir = os.path.join(ARMS_DIR, "pr")
    r = sh("git fetch -q --depth 1 origin main:refs/remotes/origin/main", pr_dir)
    created["pr_main_fetch"] = {"cmd": "git fetch --depth 1 origin main:refs/remotes/origin/main",
                                "exit": r["exit"], "stderr": r["stderr"]}
    return created


# The 16 questions, asked identically in every arm.
def questions(fx):
    old_sha = fx["main_shas"][2]          # commit 03, outside depth 1
    return [
        ("q01_revlist_count", "count commits reachable from HEAD",
         "git rev-list --count HEAD"),
        ("q02_log_count_pipe", "count commits via log|wc -l (pipeline)",
         "git log --oneline | wc -l"),
        ("q03_log_all_count_pipe", "count all refs via log --all|wc -l (pipeline)",
         "git log --all --oneline | wc -l"),
        ("q04_follow_apppy", "history of app.py with --follow",
         "git log --follow --oneline -- app.py | head -20"),
        ("q05_grep_marker06", "find the commit that added MARKER06",
         "git log --oneline --grep=MARKER06"),
        ("q06_pickaxe_marker03", "find the commit that introduced MARKER03 (-S)",
         "git log --oneline -S MARKER03"),
        ("q07_blame_line1", "who last touched app.py line 1",
         "git blame -L 1,1 --date=short -- app.py"),
        ("q08_blame_line9", "who last touched app.py line 9",
         "git blame -L 9,9 --date=short -- app.py"),
        ("q09_tag_list", "list tags", "git tag"),
        ("q10_describe", "describe HEAD", "git describe --tags --always"),
        ("q11_catfile_old", "is old commit %s present" % old_sha[:8],
         "git cat-file -t %s" % old_sha),
        ("q12_diff_head1_stat", "diff against previous commit",
         "git diff HEAD~1 --stat"),
        ("q13_diff_head1_pipe", "diff vs previous commit, piped to wc -l",
         "git diff HEAD~1 --stat | wc -l"),
        ("q14_diff_3dot_pr", "three-dot diff against origin/main",
         "git diff origin/main...HEAD --stat"),
        ("q15_merge_base", "merge-base origin/main HEAD",
         "git merge-base origin/main HEAD"),
        ("q16_is_shallow", "is this repo shallow",
         "git rev-parse --is-shallow-repository"),
    ]


def collect(fx, arm_names):
    out = {}
    qs = questions(fx)
    for arm in arm_names:
        d = os.path.join(ARMS_DIR, arm)
        out[arm] = {}
        for qid, desc, cmd in qs:
            reps = []
            for _ in range(REPEATS):
                r = sh(cmd, d)
                reps.append(r)
            out[arm][qid] = {
                "id": qid, "description": desc, "cmd": cmd,
                "repeats": reps,
                "stable": all((x["exit"], x["stdout"], x["stderr"]) ==
                              (reps[0]["exit"], reps[0]["stdout"], reps[0]["stderr"])
                              for x in reps),
                "exit": reps[0]["exit"],
                "stdout": reps[0]["stdout"],
                "stderr": reps[0]["stderr"],
            }
    return out


def classify(matrix, arms, fx):
    """Verdict per (arm, question) against the full arm."""
    table = []
    for qid in matrix["full"]:
        base = matrix["full"][qid]
        for arm in arms:
            row = matrix[arm][qid]
            same = (row["exit"] == base["exit"] and
                    row["stdout"] == base["stdout"])
            if same:
                verdict = "match"
            elif row["exit"] != 0 and base["exit"] == 0:
                verdict = "loud_error"       # fails visibly
            elif row["exit"] == 0 and base["exit"] == 0:
                verdict = "silent_wrong"     # exit 0, different answer
            else:
                verdict = "other"
            table.append({
                "arm": arm, "qid": qid, "description": row["description"],
                "full_exit": base["exit"], "arm_exit": row["exit"],
                "full_stdout": base["stdout"], "arm_stdout": row["stdout"],
                "arm_stderr": row["stderr"], "verdict": verdict,
                "stable": row["stable"],
            })
    return table


def measure_repair(fx):
    """What unshallow / explicit tag fetch / explicit refspec restore."""
    d = os.path.join(ARMS_DIR, "ci")
    steps = []

    def du(path):
        total = 0
        for base, _dirs, files in os.walk(path):
            for f in files:
                try:
                    total += os.path.getsize(os.path.join(base, f))
                except OSError:
                    pass
        return total

    def snap(label, cmd, extra=None):
        before = du(os.path.join(d, ".git"))
        r = sh(cmd, d)
        after = du(os.path.join(d, ".git"))
        steps.append({
            "step": label, "cmd": cmd, "exit": r["exit"],
            "stdout": r["stdout"], "stderr": r["stderr"],
            "git_dir_bytes_before": before, "git_dir_bytes_after": after,
            "delta_bytes": after - before,
        })

    snap("baseline_state", "git rev-parse --is-shallow-repository && git rev-list --count HEAD && git log --oneline | wc -l")
    snap("baseline_blame9", "git blame -L 9,9 --date=short -- app.py")
    snap("baseline_tags", "git tag")
    snap("baseline_describe", "git describe --tags --always")

    snap("step1_unshallow", "git fetch --unshallow")
    snap("after_unshallow_counts", "git rev-parse --is-shallow-repository && git rev-list --count HEAD && git log --oneline | wc -l")
    snap("after_unshallow_blame9", "git blame -L 9,9 --date=short -- app.py")
    snap("after_unshallow_tags", "git tag")
    snap("after_unshallow_describe", "git describe --tags --always")
    snap("after_unshallow_feature_ref",
         "git rev-parse --verify --quiet origin/feature || echo ABSENT")

    snap("step2_tag_fetch", "git fetch --tags --depth 1 origin 2>&1 || true")
    snap("after_tag_fetch_tags", "git tag")
    snap("after_tag_fetch_describe", "git describe --tags --always")

    snap("step3_refspec", "git fetch origin '+refs/heads/*:refs/remotes/origin/*' 2>&1 || true")
    snap("after_refspec_feature", "git rev-parse --verify --quiet origin/feature || echo ABSENT")
    return steps


def main():
    t_start = time.time()
    gv = sh("git --version", ROOT)
    fx = build_fixture()
    created = clone_arms(fx)

    arms = ["full", "depth1", "ci", "pr", "pr_all"]
    shallow_flags = {}
    for a in arms:
        r = sh("git rev-parse --is-shallow-repository", os.path.join(ARMS_DIR, a))
        shallow_flags[a] = r["stdout"].strip()

    # Invalidation guard: shallow arms must actually read shallow.
    for a in arms[1:]:
        if shallow_flags[a] != "true":
            raise SystemExit("VOID: arm %s reports shallow=%r" %
                             (a, shallow_flags[a]))

    matrix = collect(fx, arms)
    table = classify(matrix, arms, fx)
    repair = measure_repair(fx)

    result = {
        "script": "shallow_workspace_matrix.py",
        "git_version": gv["stdout"].strip(),
        "started_utc": os.environ.get("RUN_STARTED_UTC"),
        "finished_utc": None,
        "repeats": REPEATS,
        "fixture": fx,
        "clones": created,
        "shallow_flags": shallow_flags,
        "matrix": matrix,
        "table": table,
        "repair": repair,
        "elapsed_s": round(time.time() - t_start, 2),
        "scratch_root": ROOT,
    }
    result["finished_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

    out = os.path.join(ROOT, "matrix_raw.json")
    with open(out, "w") as fh:
        json.dump(result, fh, indent=1)

    # Human-readable summary for quick inspection.
    print("git:", result["git_version"])
    print("shallow flags:", shallow_flags)
    print("elapsed_s:", result["elapsed_s"])
    print()
    print("VERDICT TABLE")
    for row in table:
        print("%-8s %-24s %-14s exit=%s/%s stable=%s" % (
            row["arm"], row["qid"], row["verdict"],
            row["full_exit"], row["arm_exit"], row["stable"]))
    print()
    print("SILENT WRONG rows:", sum(1 for r in table if r["verdict"] == "silent_wrong"))
    print("LOUD ERROR rows:", sum(1 for r in table if r["verdict"] == "loud_error"))
    print()
    print("REPAIR")
    for s in repair:
        print("%-28s exit=%s delta_bytes=%s" % (s["step"], s["exit"], s["delta_bytes"]))
    print()
    print("raw ->", out)


if __name__ == "__main__":
    main()
