#!/usr/bin/env python3
"""Follow-up: (a) patch direction matrix, (b) do autocrlf/gitattributes repair the
tree after a forced re-checkout, (c) does a plain `git checkout` restore CRLF."""
import json, os, shutil, subprocess, sys, time

ROOT = os.environ["TMPDIR"]
BASE = os.path.join(ROOT, "exp2")
N = 300


def run(cmd, cwd, check=False):
    p = subprocess.run(cmd, cwd=cwd, shell=isinstance(cmd, str),
                       capture_output=True, text=True)
    if check and p.returncode != 0:
        raise RuntimeError(f"{cmd!r} rc={p.returncode} {p.stderr[:300]}")
    return p


def body(i, tag="base"):
    return f"{i:04d}|{tag}|record-value-{i * 7 % 9973:04d}"


def counts(b):
    lines = b.split(b"\n")
    return {"bytes": len(b), "crlf": b.count(b"\r\n"), "lf": b.count(b"\n"),
            "bare_lf_lines": sum(1 for ln in lines[:-1] if not ln.endswith(b"\r"))}


def build(path, term):
    if os.path.exists(path):
        shutil.rmtree(path)
    os.makedirs(os.path.join(path, "src"))
    with open(os.path.join(path, "src", "records.txt"), "wb") as f:
        f.write(term.join(body(i).encode() for i in range(1, N + 1)) + term)
    run(["git", "init", "-q", "-b", "main"], path, True)
    run(["git", "config", "user.email", "t@example.invalid"], path, True)
    run(["git", "config", "user.name", "fixture"], path, True)
    run(["git", "add", "-A"], path, True)
    run(["git", "commit", "-q", "-m", "base"], path, True)


def text_rw(repo):
    """The destructive primitive: text-mode read, text-mode write."""
    p = os.path.join(repo, "src", "records.txt")
    with open(p, "r", encoding="utf-8") as f:
        lines = f.read().split("\n")
    lines[199] = "0200|edit|record-value-EDITED"
    with open(p, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


def wb(repo):
    with open(os.path.join(repo, "src", "records.txt"), "rb") as f:
        return counts(f.read())


def patch_test():
    """Build a one-line patch against the CRLF original; test both directions."""
    tmpl = os.path.join(BASE, "tmpl-patch")
    build(tmpl, b"\r\n")
    p = os.path.join(tmpl, "src", "records.txt")
    orig = open(p, "rb").read()
    # patch A: CRLF patch (context has CRLF), touches line 150
    open(p, "wb").write(orig.replace(body(150).encode() + b"\r\n",
                                     b"0150|patch|record-value-PATCHED\r\n", 1))
    patch_crlf = run(["git", "diff"], tmpl).stdout
    run(["git", "checkout", "--", "."], tmpl, True)
    # patch B: LF patch generated AFTER the rewrite (the team scenario)
    text_rw(tmpl)
    open(p, "wb").write(open(p, "rb").read().replace(
        body(150).encode() + b"\n", b"0150|patch|record-value-PATCHED\n", 1))
    patch_lf = run(["git", "diff"], tmpl).stdout
    run(["git", "checkout", "-f", "--", "."], tmpl, True)
    out = {}
    for label, patch in (("crlf_patch", patch_crlf), ("lf_patch", patch_lf)):
        pf = os.path.join(BASE, label + ".diff")
        open(pf, "w", newline="").write(patch)
        out[label] = {"patch_bytes": len(patch),
                      "patch_crlf_context": "\r\n" in patch}
        # scenario 1: apply to untouched CRLF tree
        out[label]["onto_crlf_clean"] = run(["git", "apply", "--check", pf], tmpl).returncode
        # scenario 2: apply to CRLF tree already rewritten to LF
        repo2 = os.path.join(BASE, "p-" + label + "-rewritten")
        shutil.rmtree(repo2, ignore_errors=True)
        shutil.copytree(tmpl, repo2, symlinks=True)
        text_rw(repo2)
        rc = run(["git", "apply", "--check", "-v", pf], repo2)
        out[label]["onto_lf_rewritten_gitapply_rc"] = rc.returncode
        out[label]["onto_lf_rewritten_gitapply_stderr"] = rc.stderr.strip()[:300]
        out[label]["onto_lf_rewritten_gitapply_stdout"] = rc.stdout.strip()[:300]
        # GNU patch in strict mode
        rc2 = run(["patch", "-p1", "--dry-run", "--force", "-i", pf], repo2)
        out[label]["onto_lf_rewritten_gnupatch_rc"] = rc2.returncode
        out[label]["onto_lf_rewritten_gnupatch_out"] = (rc2.stdout + rc2.stderr).strip()[:300]
        out[label]["pre_patch_worktree"] = wb(repo2)
        shutil.rmtree(repo2, ignore_errors=True)
    shutil.rmtree(tmpl, ignore_errors=True)
    return out


def repair_test():
    """After the destructive write, does each layer restore CRLF on re-checkout?"""
    tmpl = os.path.join(BASE, "tmpl-repair")
    build(tmpl, b"\r\n")
    out = {}
    for name in ("no_config", "autocrlf_true", "autocrlf_input", "gitattributes_text_auto",
                 "gitattributes_eol_crlf"):
        repo = os.path.join(BASE, "r-" + name)
        shutil.rmtree(repo, ignore_errors=True)
        shutil.copytree(tmpl, repo, symlinks=True)
        if name == "autocrlf_true":
            run(["git", "config", "core.autocrlf", "true"], repo, True)
        if name == "autocrlf_input":
            run(["git", "config", "core.autocrlf", "input"], repo, True)
        if name.startswith("gitattributes"):
            rule = "*.txt text=auto\n" if name.endswith("auto") else "*.txt text eol=crlf\n"
            open(os.path.join(repo, ".gitattributes"), "w", newline="").write(rule)
            run(["git", "add", ".gitattributes"], repo, True)
            run(["git", "commit", "-q", "-m", "attr"], repo, True)
        before = wb(repo)
        text_rw(repo)
        after_write = wb(repo)
        diff_after_write = run(["git", "diff", "--numstat"], repo).stdout.strip()
        # layer 1: does re-checkout restore the original bytes?
        rc_co = run(["git", "checkout", "-f", "--", "src/records.txt"], repo).returncode
        after_checkout = wb(repo)
        diff_after_checkout = run(["git", "diff", "--numstat"], repo).stdout.strip() or "(clean)"
        # layer 2: commit the rewrite, then re-checkout from the new HEAD
        run(["git", "add", "-A"], repo)
        run(["git", "commit", "-q", "-m", "rewrite"], repo)
        run(["git", "rm", "-q", "--cached", "src/records.txt"], repo)
        run(["git", "checkout", "-f", "HEAD", "--", "src/records.txt"], repo)
        after_reclone = wb(repo)
        ls_files = run(["git", "ls-files", "--eol", "src/records.txt"], repo).stdout.strip()
        blob = run(["git", "cat-file", "-p", "HEAD:src/records.txt"], repo).stdout
        out[name] = {
            "bytes_before": before["bytes"], "crlf_before": before["crlf"],
            "bytes_after_write": after_write["bytes"], "crlf_after_write": after_write["crlf"],
            "diff_after_write": diff_after_write,
            "checkout_rc": rc_co,
            "bytes_after_git_checkout_force": after_checkout["bytes"],
            "crlf_after_git_checkout_force": after_checkout["crlf"],
            "diff_after_checkout": diff_after_checkout,
            "bytes_after_commit_then_recheckout": after_reclone["bytes"],
            "crlf_after_commit_then_recheckout": after_reclone["crlf"],
            "ls_files_eol": ls_files,
            "stored_blob_crlf": counts(blob.encode())["crlf"],
        }
        shutil.rmtree(repo, ignore_errors=True)
    shutil.rmtree(tmpl, ignore_errors=True)
    return out


def main():
    if os.path.exists(BASE):
        shutil.rmtree(BASE)
    os.makedirs(BASE)
    t0 = time.time()
    out = {
        "measured_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "versions": {"git": run(["git", "--version"], ROOT).stdout.strip(),
                     "cpython": sys.version.split()[0]},
        "patch_matrix": patch_test(),
        "repair_matrix": repair_test(),
        "elapsed_sec": round(time.time() - t0, 2),
    }
    json.dump(out, open(os.path.join(ROOT, "experiment2.json"), "w"), indent=2)
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
