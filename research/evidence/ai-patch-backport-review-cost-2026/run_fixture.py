#!/usr/bin/env python3
"""Replay the same synthetic change in fresh local Git repositories, offline."""
import difflib
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import tempfile

from fixes import DIRECT, INCLUSIVE_TICKS, OLD, UPSTREAM
from scenario import BASE, BRANCHES

HERE = Path(__file__).resolve().parent
UPSTREAM_REF = "refs/heads/source-fix"
BASE_REF = "refs/heads/source-base"


def git(cwd, *args, data=None, check=True):
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    env.update(LC_ALL="C", GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
    return subprocess.run(
        ["git", "-c", f"core.hooksPath={os.devnull}", "-c", "rerere.enabled=false",
         "-c", "merge.renames=false", "-c", "merge.conflictStyle=merge", *args],
        cwd=cwd, env=env, input=data, check=check, capture_output=True, text=True,
        encoding="utf-8", timeout=15,
    )


def local_history():
    # Build refs from literals, with fixed metadata; never import the site repo.
    stream = []
    for ref, parent, files in [(BASE_REF, None, BASE), (UPSTREAM_REF, BASE_REF, UPSTREAM),
                               *((f"refs/heads/{b}", BASE_REF, f) for b, f in BRANCHES.items()
                                 if b != "unchanged-control")]:
        message = ref.removeprefix("refs/heads/") + "\n\nCo-Authored-By: Paperclip <noreply@paperclip.ing>\n"
        stream.append(f"commit {ref}\n")
        if ref == BASE_REF:
            stream.append("mark :1\n")
        stream += ["committer Fixture <fixture@example.invalid> 1700000000 +0000\n",
                   f"data {len(message.encode())}\n{message}\n"]
        if parent:
            stream.append("from :1\n")
        stream.append("deleteall\n")
        for path, contents in sorted(files.items()):
            stream.append(f"M 100644 inline {path}\ndata {len(contents.encode())}\n{contents}\n")
        stream.append("\n")
    return "".join(stream) + "done\n"


def check_behavior(cwd):
    code = (
        "import json,sys; sys.path[:0]=sys.argv[1:]; "
        "from marker import show_marker; from oracle import check; "
        "print(json.dumps(check(show_marker)))"
    )
    result = subprocess.run([sys.executable, "-I", "-B", "-c", code, str(cwd), str(HERE)],
                            cwd=cwd, check=True, capture_output=True, text=True, timeout=15)
    rows = json.loads(result.stdout)
    return {"assertions": len(rows), "failed_inputs_ms": [r["elapsed_ms"] for r in rows if not r["passed"]],
            "cases": rows}


def staged(cwd):
    diff = git(cwd, "diff", "--cached", "--no-renames", "--no-ext-diff", "--no-color",
               "--diff-algorithm=myers", "--unified=3", "HEAD", "--").stdout
    return {"changed_hunks": sum(line.startswith("@@ ") for line in diff.splitlines()), "diff": diff}


def unresolved(cwd):
    return sorted({line.split("\t", 1)[1] for line in git(cwd, "ls-files", "--unmerged").stdout.splitlines()})


def replace_once(text, old, new):
    assert text.count(old) == 1, old
    return text.replace(old, new)


def prepared_diff(branch):
    orig = BRANCHES[branch]
    direct = DIRECT[branch]
    assert orig.keys() == direct.keys()
    return "".join(line for path in sorted(orig) for line in difflib.unified_diff(
        orig[path].splitlines(keepends=True), direct[path].splitlines(keepends=True),
        f"a/{path}", f"b/{path}", n=3))


def change_file(cwd, path, old, new):
    target = cwd / path
    target.write_text(replace_once(target.read_text(encoding="utf-8"), old, new), encoding="utf-8")


def replay(cwd):
    proc = git(cwd, "cherry-pick", "--no-commit", UPSTREAM_REF, check=False)
    conflicts = unresolved(cwd)
    assert (proc.returncode == 0) == (not conflicts), (proc.returncode, proc.stderr, conflicts)
    assert not conflicts or conflicts == ["marker.py"], conflicts
    initial_check = None if conflicts else check_behavior(cwd)
    initial_diff = None if conflicts else staged(cwd)
    conflicted_text = (cwd / "marker.py").read_text(encoding="utf-8") if conflicts else None
    repairs = []
    if conflicts:
        # Keep the target's public shim; transfer just the predicate to its new location.
        (cwd / "marker.py").write_text(git(cwd, "show", "HEAD:marker.py").stdout, encoding="utf-8")
        change_file(cwd, "placement.py", OLD, INCLUSIVE_TICKS)
        git(cwd, "add", "--", "marker.py", "placement.py")
        repairs.append("Resolve marker.py to the target shim; apply the inclusive comparison in placement.py.")
    elif initial_check["failed_inputs_ms"]:
        # A whole-second display conversion cannot distinguish 2499 ms from 2500 ms.
        change_file(cwd, "marker.py", INCLUSIVE_TICKS, "return elapsed_ms >= MARKER_AT_MS")
        change_file(cwd, "marker.py", "from ticks import display_ticks\n\n", "")
        git(cwd, "add", "--", "marker.py")
        repairs.append("Compare in exact public milliseconds; remove the now-unused display conversion import.")
    return {"exit_code": proc.returncode, "stdout": proc.stdout, "stderr": proc.stderr,
            "conflict_paths": conflicts, "marker_conflict_text": conflicted_text,
            "post_pick_behavior": initial_check, "post_pick_diff": initial_diff, "repair_steps": repairs}


def bytes_allocated(path):
    # Use actual allocated blocks, including scratch .git files/directories.
    return 512 * sum(p.lstat().st_blocks for p in (path, *path.rglob("*")))


def run():
    scratch = Path(os.environ["TMPDIR"]).resolve(strict=True)
    assert scratch.is_dir()
    data = local_history()
    # Freeze all direct edits before either path is executed.
    direct_edits = {branch: prepared_diff(branch) for branch in BRANCHES}
    upper_bound_bytes = 0
    upstream = None
    result = []
    for branch in BRANCHES:
        for route in ("cherry-pick", "direct-edit"):
            with tempfile.TemporaryDirectory(prefix="marker-git-", dir=scratch) as tmp:
                cwd = Path(tmp)
                git(cwd, "init", "-q", "--template=", "--object-format=sha1", "-b", "scratch")
                git(cwd, "fast-import", "--quiet", data=data)
                if upstream is None:
                    git(cwd, "switch", "--detach", UPSTREAM_REF)
                    upstream = {"oid": git(cwd, "rev-parse", "HEAD").stdout.strip(),
                                "behavior": check_behavior(cwd),
                                "source_diff": git(cwd, "diff", "--no-color", BASE_REF, UPSTREAM_REF).stdout}
                    assert not upstream["behavior"]["failed_inputs_ms"]
                baseline_ref = BASE_REF if branch == "unchanged-control" else f"refs/heads/{branch}"
                git(cwd, "switch", "--detach", baseline_ref)
                baseline_behavior = check_behavior(cwd)
                assert 2500 in baseline_behavior["failed_inputs_ms"], (branch, baseline_behavior)
                row = {"branch": branch, "route": route, "base_oid": git(cwd, "rev-parse", "HEAD").stdout.strip(),
                       "baseline_behavior": baseline_behavior}
                allocated = bytes_allocated(cwd)
                if route == "cherry-pick":
                    row["pick"] = replay(cwd)
                else:
                    git(cwd, "apply", "--index", "-", data=direct_edits[branch])
                    row["prepared_direct_patch"] = direct_edits[branch]
                assert not unresolved(cwd)
                assert not git(cwd, "diff", "--name-only").stdout
                row["final_behavior"] = check_behavior(cwd)
                assert not row["final_behavior"]["failed_inputs_ms"], row
                row["final_diff"] = staged(cwd)
                assert row["final_diff"]["changed_hunks"] > 0, row
                result.append(row)
                upper_bound_bytes += max(allocated, bytes_allocated(cwd))
    for pick, direct in zip(result[::2], result[1::2]):
        assert pick["branch"] == direct["branch"] and pick["base_oid"] == direct["base_oid"]
        assert pick["baseline_behavior"] == direct["baseline_behavior"]
        assert pick["final_behavior"] == direct["final_behavior"]
        assert pick["final_diff"] == direct["final_diff"]
    assert upper_bound_bytes < 64 * 1024**2
    return {"git": git(scratch, "--version").stdout.strip(), "python": platform.python_version(),
            "upstream": upstream, "routes": result,
            "sum_larger_of_initial_and_final_repo_allocated_bytes": upper_bound_bytes}


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
