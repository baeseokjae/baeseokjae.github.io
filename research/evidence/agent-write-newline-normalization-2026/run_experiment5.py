#!/usr/bin/env python3
"""Check the reader-facing terminator assertion against real byte states.

Builds the CRLF fixture, produces the states the article measures (a preserving
bytes edit, the text-mode rewrite, and a synthetic partial rewrite), and reports
what `assert after["crlf"] == before["crlf"]` does on each.
"""
import json, os, shutil, subprocess, sys, time

ROOT = os.environ["TMPDIR"]
BASE = os.path.join(ROOT, "exp5")
N = 300


def body(i, tag="base"):
    return f"{i:04d}|{tag}|record-value-{i * 7 % 9973:04d}"


def termini(b):
    crlf = b.count(b"\r\n")
    return {"bytes": len(b), "crlf": crlf, "bare_lf": b.count(b"\n") - crlf}


def build():
    path = os.path.join(BASE, "repo")
    shutil.rmtree(BASE, ignore_errors=True)
    os.makedirs(os.path.join(path, "src"))
    data = b"\r\n".join(body(i).encode() for i in range(1, N + 1)) + b"\r\n"
    with open(os.path.join(path, "src", "records.txt"), "wb") as f:
        f.write(data)
    return path


def cases(path):
    target = os.path.join(path, "src", "records.txt")
    before_bytes = open(target, "rb").read()
    before = termini(before_bytes)
    out = {}

    # 1. bytes-preserving one-line replacement (the binary_replace arm)
    old = body(200).encode() + b"\r\n"
    new = b"0200|edit|record-value-EDITED\r\n"
    preserving = before_bytes.replace(old, new, 1)
    # 2. text-mode read/write on Linux (the destructive arm)
    text_rw = "\n".join(before_bytes.decode().split("\r\n")).encode()
    text_rw = text_rw.replace(body(200).encode(), b"0200|edit|record-value-EDITED", 1)
    # 3. synthetic partial rewrite: half the terminators flipped
    parts = before_bytes.split(b"\r\n")
    partial = b"".join(
        (p + (b"\n" if i % 2 else b"\r\n")) for i, p in enumerate(parts[:-1])) + parts[-1]
    for name, data in (("bytes_replace", preserving), ("text_rw_default", text_rw),
                       ("partial_half_rewrite", partial)):
        after = termini(data)
        try:
            assert after["crlf"] == before["crlf"]
            verdict, err = "pass", ""
        except AssertionError as exc:
            verdict, err = "fail", str(exc)
        weak = (before["crlf"] > 0) == (after["crlf"] > 0)
        out[name] = {"before": before, "after": after,
                     "equality_assertion": verdict,
                     "presence_only_assertion": "pass" if weak else "fail"}
    return out


def main():
    path = build()
    out = {
        "slug": "agent-write-newline-normalization-2026",
        "measured_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "versions": {"git": subprocess.run(["git", "--version"], capture_output=True,
                                           text=True).stdout.strip().split()[-1],
                     "cpython": sys.version.split()[0]},
        "assertion": 'after["crlf"] == before["crlf"]',
        "weak_assertion": '(before["crlf"] > 0) == (after["crlf"] > 0)',
        "cases": cases(path),
    }
    dest = os.path.join(ROOT, "experiment5_assertion.json")
    with open(dest, "w") as f:
        json.dump(out, f, indent=2)
    print(json.dumps(out["cases"], indent=1))


if __name__ == "__main__":
    main()
