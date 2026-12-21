#!/usr/bin/env python3
"""Deterministic newline-translation fixture experiment.

One repo, one committed file, N unique lines, CRLF dominant terminator.
Each arm operates on a fresh independent copy (cp -a, no hardlinks, no git clone).
All observations measured, none assumed.
"""
import json, os, shutil, subprocess, sys, time, tempfile

ROOT = os.environ["TMPDIR"]
BASE = os.path.join(ROOT, "exp")
N = 300
SLUG = "agent-write-newline-normalization-2026"


def run_bytes(cmd, cwd, check=True):
    """Capture raw bytes. A patch must never be decoded with universal newlines."""
    p = subprocess.run(cmd, cwd=cwd, shell=isinstance(cmd, str), capture_output=True)
    if check and p.returncode != 0:
        raise RuntimeError(f"{cmd!r} failed rc={p.returncode}: {p.stderr[:500]!r}")
    return p


def run(cmd, cwd, check=True, input_text=None):
    p = subprocess.run(cmd, cwd=cwd, shell=isinstance(cmd, str),
                       capture_output=True, text=True, input=input_text)
    if check and p.returncode != 0:
        raise RuntimeError(f"{cmd!r} failed rc={p.returncode}: {p.stderr[:500]}")
    return p


def git_version():
    return run(["git", "--version"], ROOT).stdout.strip()


def counts(b: bytes):
    lines = b.split(b"\n")
    bare_lf = sum(1 for i, ln in enumerate(lines[:-1])
                  if not ln.endswith(b"\r"))
    dangling_cr = b.count(b"\r") - b.count(b"\r\n")
    return {
        "bytes": len(b),
        "crlf": b.count(b"\r\n"),
        "lf": b.count(b"\n"),
        "bare_lf_terminated_lines": bare_lf,
        "cr_not_followed_by_lf": dangling_cr,
    }


def body(line_no, tag="base"):
    return f"{line_no:04d}|{tag}|record-value-{line_no * 7 % 9973:04d}"


def build_template(term: bytes, path: str):
    """Commit a file of N lines with `term` terminators."""
    if os.path.exists(path):
        shutil.rmtree(path)
    os.makedirs(path)
    data = term.join(body(i).encode() for i in range(1, N + 1)) + term
    os.makedirs(os.path.join(path, "src"), exist_ok=True)
    with open(os.path.join(path, "src", "records.txt"), "wb") as f:
        f.write(data)
    run(["git", "init", "-q", "-b", "main"], path)
    run(["git", "config", "user.email", "t@example.invalid"], path)
    run(["git", "config", "user.name", "fixture"], path)
    run(["git", "add", "-A"], path)
    run(["git", "commit", "-q", "-m", "base"], path)
    return data


def snapshot(repo):
    target = os.path.join(repo, "src", "records.txt")
    with open(target, "rb") as f:
        b = f.read()
    c = counts(b)
    numstat = run(["git", "diff", "--numstat"], repo).stdout.strip()
    stat = run(["git", "diff", "--stat"], repo).stdout.strip()
    ign = run(["git", "diff", "--ignore-cr-at-eol", "--numstat"], repo).stdout.strip()
    ignstat = run(["git", "diff", "--ignore-cr-at-eol", "--stat"], repo).stdout.strip()
    eol = run(["git", "ls-files", "--eol"], repo).stdout.strip()
    c.update({"git_diff_numstat": numstat, "git_diff_stat": stat,
              "ignore_cr_numstat": ign or "(empty)",
              "ignore_cr_stat": ignstat or "(empty)",
              "ls_files_eol": eol})
    return c


# ---------- arm implementations (edit line 200 of the file) ----------
TARGET = 200
NEW = "0200|edit|record-value-EDITED"


def arm_text_rw(repo, newline_mode=None):
    p = os.path.join(repo, "src", "records.txt")
    kwargs = {} if newline_mode is None else {"newline": newline_mode}
    with open(p, "r", encoding="utf-8", **kwargs) as f:
        lines = f.read().split("\n")
    idx = TARGET - 1
    lines[idx] = NEW
    with open(p, "w", encoding="utf-8", **kwargs) as f:
        f.write("\n".join(lines))


def arm_text_rw_crlf_out(repo):
    """Text-mode read, but write with explicit CRLF newline (Windows-style)."""
    p = os.path.join(repo, "src", "records.txt")
    with open(p, "r", encoding="utf-8") as f:
        lines = f.read().split("\n")
    lines[TARGET - 1] = NEW
    with open(p, "w", encoding="utf-8", newline="\r\n") as f:
        f.write("\n".join(lines))


def arm_newline_empty(repo):
    p = os.path.join(repo, "src", "records.txt")
    with open(p, "r", encoding="utf-8", newline="") as f:
        text = f.read()
    lines = text.split("\r\n")
    lines[TARGET - 1] = NEW
    with open(p, "w", encoding="utf-8", newline="") as f:
        f.write("\r\n".join(lines))


def arm_binary(repo):
    p = os.path.join(repo, "src", "records.txt")
    with open(p, "rb") as f:
        b = f.read()
    old = body(TARGET).encode() + b"\r\n"
    b = b.replace(old, NEW.encode() + b"\r\n", 1)
    with open(p, "wb") as f:
        f.write(b)


def arm_tempfile_replace(repo):
    p = os.path.join(repo, "src", "records.txt")
    with open(p, "rb") as f:
        b = f.read()
    old = body(TARGET).encode() + b"\r\n"
    b = b.replace(old, NEW.encode() + b"\r\n", 1)
    tmp = p + ".rockb-tmp"
    with open(tmp, "wb") as f:
        f.write(b)
    os.replace(tmp, p)


def arm_sed(repo):
    p = os.path.join(repo, "src", "records.txt")
    old = body(TARGET)
    run(["sed", "-i", f"s/{old}/{NEW}/", p], repo)


def arm_append(repo):
    p = os.path.join(repo, "src", "records.txt")
    with open(p, "a", encoding="utf-8") as f:
        f.write("appended|record\n")


ARMS = [
    ("text_rw_default", arm_text_rw),
    ("binary_replace", arm_binary),
    ("tempfile_os_replace", arm_tempfile_replace),
    ("gnu_sed_i", arm_sed),
    ("text_append", arm_append),
    ("newline_empty_rw", arm_newline_empty),
]


def make_patch(template_repo, dest, term=b"\r\n"):
    """A one-line patch against the ORIGINAL committed bytes (touches line 150)."""
    p = os.path.join(template_repo, "src", "records.txt")
    with open(p, "rb") as f:
        orig = f.read()
    patched = orig.replace(body(150).encode() + term,
                           b"0150|patch|record-value-PATCHED" + term, 1)
    with open(p, "wb") as f:
        f.write(patched)
    d = run_bytes(["git", "diff"], template_repo).stdout
    with open(dest, "wb") as f:
        f.write(d)
    # restore
    with open(p, "wb") as f:
        f.write(orig)
    run(["git", "checkout", "--", "src/records.txt"], template_repo)
    return dest


def run_arm_set(term: bytes, tag: str, arms, patch_path):
    tmpl = os.path.join(BASE, f"tmpl-{tag}")
    base_bytes = build_template(term, tmpl)
    results = {}
    for name, fn in arms:
        repo = os.path.join(BASE, f"arm-{tag}-{name}")
        if os.path.exists(repo):
            shutil.rmtree(repo)
        shutil.copytree(tmpl, repo, symlinks=True)
        run(["git", "checkout", "-q", "--", "."], repo)
        pre = snapshot(repo)
        fn(repo)
        post = snapshot(repo)
        ap = run_bytes(["git", "apply", "--check", patch_path], repo, check=False)
        results[name] = {
            "before": pre, "after": post,
            "patch_bytes": os.path.getsize(patch_path),
            "patch_applies": ap.returncode == 0,
            "patch_apply_rc": ap.returncode,
            "patch_apply_stderr": (ap.stderr.decode("utf-8", "replace").strip().splitlines() or [""])[0][:200],
            "delta_bytes": post["bytes"] - pre["bytes"],
        }
        shutil.rmtree(repo, ignore_errors=True)
    return {"template": os.path.join("tmpl-" + tag, "src/records.txt"),
            "template_counts": counts(base_bytes), "arms": results}


def repo_level(term: bytes):
    """Three configurations measured against an already-rewritten tree."""
    tmpl = os.path.join(BASE, "tmpl-repolevel")
    build_template(term, tmpl)
    out = {}
    for name in ("no_config", "autocrlf_true", "gitattributes_text_auto"):
        repo = os.path.join(BASE, f"rl-{name}")
        if os.path.exists(repo):
            shutil.rmtree(repo)
        shutil.copytree(tmpl, repo, symlinks=True)
        arm_text_rw(repo)  # the destructive write
        status_after_write = run(["git", "status", "--porcelain"], repo).stdout.strip() or "(clean)"
        if name == "autocrlf_true":
            run(["git", "config", "core.autocrlf", "true"], repo)
        if name == "gitattributes_text_auto":
            with open(os.path.join(repo, ".gitattributes"), "w", newline="") as f:
                f.write("*.txt text=auto\n")
            run(["git", "add", ".gitattributes"], repo)
            run(["git", "commit", "-q", "-m", "attr"], repo)
        snap = snapshot(repo)
        # does staging normalise? measure index vs worktree
        run(["git", "add", "-A"], repo)
        staged = snapshot(repo)
        staged["staged_numstat"] = run(["git", "diff", "--cached", "--numstat"], repo).stdout.strip()
        staged["staged_ls_files_eol"] = run(["git", "ls-files", "--eol"], repo).stdout.strip()
        commit = run(["git", "commit", "-q", "-m", f"rl-{name}"], repo, check=False)
        after_commit = snapshot(repo)
        with open(os.path.join(repo, "src", "records.txt"), "rb") as f:
            wb = f.read()
        stored = run(["git", "cat-file", "-p", "HEAD:src/records.txt"], repo).stdout
        out[name] = {
            "worktree_after_write": snap,
            "after_git_add": {k: staged[k] for k in (
                "git_diff_numstat", "ignore_cr_numstat", "ls_files_eol", "staged_numstat", "staged_ls_files_eol")},
            "commit_rc": commit.returncode,
            "commit_stderr": commit.stderr.strip()[:300],
            "status_after_write": status_after_write,
            "status_after_commit": run(["git", "status", "--porcelain"], repo).stdout.strip() or "(clean)",
            "after_commit_diff": after_commit["git_diff_numstat"] or "(clean)",
            "commit_diff_numstat": run(["git", "diff", "--numstat", "HEAD^", "HEAD"], repo).stdout.strip() or "(clean)",
            "commit_diff_ignore_cr_numstat": run(
                ["git", "diff", "--ignore-cr-at-eol", "--numstat", "HEAD^", "HEAD"], repo).stdout.strip() or "(clean)",
            "worktree_bytes_after_commit": counts(wb),
            "stored_blob_bytes": counts(stored.encode()),
        }
        shutil.rmtree(repo, ignore_errors=True)
    shutil.rmtree(tmpl, ignore_errors=True)
    return out


def main():
    if os.path.exists(BASE):
        shutil.rmtree(BASE)
    os.makedirs(BASE)
    t0 = time.time()

    patch_crlf = make_patch(os.path.join("tmpl-crlf-base"), os.path.join(BASE, "one-line.patch")) \
        if False else None

    # ---- Fixture 1: CRLF dominant ----
    tmpl_crlf = os.path.join(BASE, "tmpl-crlf-base")
    build_template(b"\r\n", tmpl_crlf)
    patch_crlf = make_patch(tmpl_crlf, os.path.join(BASE, "one-line-crlf.patch"))
    crlf = run_arm_set(b"\r\n", "crlf", ARMS, patch_crlf)
    crlf["repo_level"] = repo_level(b"\r\n")
    shutil.rmtree(tmpl_crlf, ignore_errors=True)

    # ---- Fixture 2: LF dominant, write path coerced to CRLF ----
    tmpl_lf = os.path.join(BASE, "tmpl-lf-base")
    build_template(b"\n", tmpl_lf)
    patch_lf = make_patch(tmpl_lf, os.path.join(BASE, "one-line-lf.patch"), term=b"\n")
    lf = run_arm_set(b"\n", "lf", [
        ("text_rw_default", arm_text_rw),
        ("text_rw_forced_crlf_out", arm_text_rw_crlf_out),
    ], patch_lf)
    shutil.rmtree(tmpl_lf, ignore_errors=True)

    out = {
        "slug": SLUG,
        "measured_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "line_count": N,
        "versions": {
            "git": git_version(),
            "cpython": sys.version.split()[0],
            "sed": run(["sed", "--version"], ROOT).stdout.splitlines()[0],
            "platform": sys.platform,
            "os_release": open("/etc/os-release").read().splitlines()[0],
        },
        "fixture_crlf_dominant": crlf,
        "fixture_lf_dominant": lf,
        "elapsed_sec": round(time.time() - t0, 2),
    }
    dest = os.path.join(ROOT, "experiment.json")
    with open(dest, "w") as f:
        json.dump(out, f, indent=2)
    print(json.dumps({
        "written": dest,
        "versions": out["versions"],
        "elapsed_sec": out["elapsed_sec"],
    }, indent=2))


if __name__ == "__main__":
    main()
