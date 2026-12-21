#!/usr/bin/env python3
"""Repair matrix, clean ordering:
1 build CRLF fixture -> commit (blob CRLF)
2 apply layer (config / .gitattributes)
3 destructive text-mode write -> damage
4 git add + commit the rewrite -> what the repo now stores
5 re-materialise from HEAD blob (proxy for a fresh clone) -> what a reader gets
"""
import json, os, shutil, subprocess, sys, time

ROOT = os.environ["TMPDIR"]; BASE = os.path.join(ROOT, "exp3"); N = 300


def run(cmd, cwd, check=False):
    p = subprocess.run(cmd, cwd=cwd, shell=isinstance(cmd, str), capture_output=True, text=True)
    if check and p.returncode != 0:
        raise RuntimeError(f"{cmd!r} rc={p.returncode} {p.stderr[:300]}")
    return p


def body(i, tag="base"):
    return f"{i:04d}|{tag}|record-value-{i * 7 % 9973:04d}"


def counts(b):
    lines = b.split(b"\n")
    return {"bytes": len(b), "crlf": b.count(b"\r\n"), "lf": b.count(b"\n"),
            "bare_lf_lines": sum(1 for ln in lines[:-1] if not ln.endswith(b"\r"))}


def wb(repo):
    return counts(open(os.path.join(repo, "src", "records.txt"), "rb").read())


def build(path, term=b"\r\n"):
    shutil.rmtree(path, ignore_errors=True)
    os.makedirs(os.path.join(path, "src"))
    open(os.path.join(path, "src", "records.txt"), "wb").write(
        term.join(body(i).encode() for i in range(1, N + 1)) + term)
    run(["git", "init", "-q", "-b", "main"], path, True)
    run(["git", "config", "user.email", "t@example.invalid"], path, True)
    run(["git", "config", "user.name", "fixture"], path, True)
    run(["git", "add", "-A"], path, True)
    run(["git", "commit", "-q", "-m", "base"], path, True)


def text_rw(repo):
    p = os.path.join(repo, "src", "records.txt")
    lines = open(p, encoding="utf-8").read().split("\n")
    lines[199] = "0200|edit|record-value-EDITED"
    open(p, "w", encoding="utf-8").write("\n".join(lines))


LAYERS = {
    "no_config": [],
    "autocrlf_true": [(["git", "config", "core.autocrlf", "true"], ".git/config")],
    "autocrlf_input": [(["git", "config", "core.autocrlf", "input"], ".git/config")],
}


def main():
    shutil.rmtree(BASE, ignore_errors=True); os.makedirs(BASE)
    tmpl = os.path.join(BASE, "tmpl"); build(tmpl)
    out = {"measured_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
           "versions": {"git": run(["git", "--version"], ROOT).stdout.strip(),
                        "cpython": sys.version.split()[0]},
           "fixture": {"lines": N, "template": wb(tmpl)}, "arms": {}}
    arms = dict(LAYERS)
    arms["gitattributes_text_auto"] = "*.txt text=auto\n"
    arms["gitattributes_text_eol_crlf"] = "*.txt text eol=crlf\n"
    arms["gitattributes_binary"] = "*.txt -text\n"
    for name, spec in arms.items():
        repo = os.path.join(BASE, name); shutil.copytree(tmpl, repo, symlinks=True)
        if isinstance(spec, str):
            open(os.path.join(repo, ".gitattributes"), "w", newline="").write(spec)
            run(["git", "add", ".gitattributes"], repo, True)
            run(["git", "commit", "-q", "-m", "attr"], repo, True)
        else:
            for cmd, _ in spec:
                run(cmd, repo, True)
        r = {"layer": spec if isinstance(spec, str) else "config", "blob_before": wb(repo)}
        r["ls_files_eol_before"] = run(["git", "ls-files", "--eol", "src/records.txt"], repo).stdout.strip()
        text_rw(repo)
        r["after_write"] = wb(repo)
        r["diff_after_write"] = run(["git", "diff", "--numstat"], repo).stdout.strip() or "(clean)"
        r["ignore_cr_after_write"] = run(["git", "diff", "--ignore-cr-at-eol", "--numstat"], repo).stdout.strip() or "(clean)"
        run(["git", "add", "-A"], repo)
        r["staged_numstat"] = run(["git", "diff", "--cached", "--numstat"], repo).stdout.strip() or "(clean)"
        c = run(["git", "commit", "-q", "-m", "agent edit"], repo)
        r["commit_rc"] = c.returncode
        r["commit_stderr"] = (c.stderr or "").strip()[:200]
        blob = run(["git", "cat-file", "-p", "HEAD:src/records.txt"], repo).stdout
        r["stored_blob"] = counts(blob.encode())
        # re-materialise from the stored blob == what a fresh clone gets
        run(["git", "rm", "-q", "-f", "--cached", "src/records.txt"], repo)
        os.remove(os.path.join(repo, "src", "records.txt"))
        co = run(["git", "checkout", "-f", "HEAD", "--", "src/records.txt"], repo)
        r["rematerialise_rc"] = co.returncode
        r["fresh_materialised"] = wb(repo)
        r["diff_after_materialise"] = run(["git", "diff", "--numstat"], repo).stdout.strip() or "(clean)"
        r["ignore_cr_after_materialise"] = run(["git", "diff", "--ignore-cr-at-eol", "--numstat"], repo).stdout.strip() or "(clean)"
        r["ls_files_eol"] = run(["git", "ls-files", "--eol", "src/records.txt"], repo).stdout.strip()
        r["rev_parse"] = run(["git", "rev-parse", "--short", "HEAD"], repo).stdout.strip()
        out["arms"][name] = r
        shutil.rmtree(repo, ignore_errors=True)
    json.dump(out, open(os.path.join(ROOT, "experiment3.json"), "w"), indent=2)
    for k, r in out["arms"].items():
        print(f"\n== {k}")
        for kk in ("after_write", "diff_after_write", "ignore_cr_after_write", "staged_numstat",
                   "stored_blob", "fresh_materialised", "diff_after_materialise",
                   "ignore_cr_after_materialise", "ls_files_eol"):
            print(f"   {kk}: {r[kk]}")
    print("\nelapsed", time.strftime("%H:%M:%SZ", time.gmtime()))


if __name__ == "__main__":
    main()
