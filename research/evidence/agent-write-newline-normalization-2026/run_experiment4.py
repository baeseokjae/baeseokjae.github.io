#!/usr/bin/env python3
"""Patch-applicability matrix, BYTES-SAFE.

Why bytes: capturing `git diff` through subprocess text mode decodes universal
newlines and strips the CR bytes, which makes a patch apply to a rewritten file
and produces a false negative. Everything here reads and writes bytes.

Run: python3 run_experiment4.py   (uses $TMPDIR, writes experiment4_patch_matrix.json)
"""
import json, os, shutil, subprocess, time

ROOT = os.environ["TMPDIR"]
BASE = os.path.join(ROOT, "exp4")
N = 300


def run(cmd, cwd, check=False):
    p = subprocess.run(cmd, cwd=cwd, shell=isinstance(cmd, str), capture_output=True)
    if check and p.returncode != 0:
        raise RuntimeError(f"{cmd!r} rc={p.returncode} {p.stderr[:300]}")
    return p


def body(i, tag="base"):
    return f"{i:04d}|{tag}|record-value-{i * 7 % 9973:04d}"


def build(path, term=b"\r\n"):
    shutil.rmtree(path, ignore_errors=True)
    os.makedirs(os.path.join(path, "src"))
    data = term.join(body(i).encode() for i in range(1, N + 1)) + term
    open(os.path.join(path, "src", "records.txt"), "wb").write(data)
    for cmd in (["git", "init", "-q", "-b", "main"],
                ["git", "config", "user.email", "t@example.invalid"],
                ["git", "config", "user.name", "fixture"],
                ["git", "add", "-A"], ["git", "commit", "-q", "-m", "base"]):
        run(cmd, path, True)


def text_rw(repo):
    """The destructive primitive: text-mode read, text-mode write."""
    p = os.path.join(repo, "src", "records.txt")
    lines = open(p, encoding="utf-8").read().split("\n")
    lines[199] = "0200|edit|record-value-EDITED"
    open(p, "w", encoding="utf-8").write("\n".join(lines))


def main():
    shutil.rmtree(BASE, ignore_errors=True)
    os.makedirs(BASE)
    tmpl = os.path.join(BASE, "t")
    build(tmpl)
    p = os.path.join(tmpl, "src", "records.txt")
    orig = open(p, "rb").read()

    # patch generated on the CLEAN CRLF tree, one line at 150
    open(p, "wb").write(orig.replace(body(150).encode() + b"\r\n",
                                     b"0150|patch|record-value-PATCHED\r\n", 1))
    p_orig = run(["git", "diff"], tmpl).stdout
    run(["git", "checkout", "-f", "--", "."], tmpl, True)

    # patch generated on the REWRITTEN LF tree
    text_rw(tmpl)
    b = open(p, "rb").read().replace(body(150).encode() + b"\n",
                                     b"0150|patch|record-value-PATCHED\n", 1)
    open(p, "wb").write(b)
    p_after = run(["git", "diff"], tmpl).stdout
    run(["git", "checkout", "-f", "--", "."], tmpl, True)

    out = {"p_orig_bytes": len(p_orig), "p_orig_has_crlf_ctx": b"\r\n" in p_orig,
           "p_after_bytes": len(p_after), "p_after_has_crlf_ctx": b"\r\n" in p_after}
    for label, patch in (("orig_patch", p_orig), ("after_patch", p_after)):
        pf = os.path.join(BASE, label + ".diff")
        open(pf, "wb").write(patch)
        for scen, prep in (("onto_clean_crlf", None), ("onto_rewritten_wt", text_rw)):
            repo = os.path.join(BASE, f"{scen}-{label}")
            shutil.rmtree(repo, ignore_errors=True)
            shutil.copytree(tmpl, repo)
            if prep:
                prep(repo)
            rc = run(["git", "apply", "--check", pf], repo)
            gp = run(["patch", "-p1", "--dry-run", "--force", "-i", pf], repo)
            out[f"{label}__{scen}"] = {
                "git_apply_rc": rc.returncode,
                "git_apply_err": rc.stderr.decode()[:400],
                "gnu_patch_rc": gp.returncode,
                "gnu_patch_out": (gp.stdout + gp.stderr).decode()[:300],
            }
            shutil.rmtree(repo, ignore_errors=True)

    out["measured_at_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    json.dump(out, open(os.path.join(ROOT, "experiment4.json"), "w"), indent=1)
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
