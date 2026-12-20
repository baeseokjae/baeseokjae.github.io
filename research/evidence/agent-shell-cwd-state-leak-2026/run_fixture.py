#!/usr/bin/env python3
"""Deterministic cwd-state-leak fixture, stdlib only, no network.

Arms:
  A persistent bash child (stdin/stdout), cwd read from /proc/<pid>/cwd
  B per-call bash -c, cwd pinned to workspace root
  C per-call, harness-tracked cwd (documented Claude Code shape)
  D persistent bash child, each command in a subshell that cd's to root
"""
import json, os, shutil, subprocess, sys
from datetime import datetime, timezone

BASE = os.path.dirname(os.path.abspath(__file__))
WS = os.path.join(BASE, "ws")
ROOT = os.path.join(WS, "root")
OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(BASE, "out")
FIXED_DATE = "2026-01-02T03:04:05+0000"

TRANSCRIPT = [
    "mkdir -p pkg",
    "cd pkg",
    "pwd",
    "printf 'VALUE=1\\n' > mod.py",
    "python3 -E -B -c \"import mod; print(getattr(mod,'VALUE','missing'))\"",
    "git status --short",
    "git add -A",
    "git commit -m 'agent commit'",
    "cd ..",
    "pwd",
]

GIT_ENV = dict(os.environ, GIT_AUTHOR_DATE=FIXED_DATE, GIT_COMMITTER_DATE=FIXED_DATE,
               GIT_AUTHOR_NAME="fixture", GIT_AUTHOR_EMAIL="fixture@example.invalid",
               GIT_COMMITTER_NAME="fixture", GIT_COMMITTER_EMAIL="fixture@example.invalid")

def git(args, cwd):
    return subprocess.run(["git"] + args, cwd=cwd, capture_output=True, text=True, env=GIT_ENV)

def build_workspace():
    if os.path.isdir(WS):
        shutil.rmtree(WS)
    os.makedirs(ROOT)
    assert git(["init", "-q", "-b", "main"], ROOT).returncode == 0
    open(os.path.join(ROOT, "README.md"), "w").write("root repo\n")
    git(["add", "-A"], ROOT)
    assert git(["commit", "-q", "-m", "root base"], ROOT).returncode == 0
    pkg = os.path.join(ROOT, "pkg")
    os.makedirs(pkg)
    assert git(["init", "-q", "-b", "main"], pkg).returncode == 0
    open(os.path.join(pkg, "base.txt"), "w").write("nested repo\n")
    git(["add", "-A"], pkg)
    assert git(["commit", "-q", "-m", "nested base"], pkg).returncode == 0

def snapshot_state():
    heads = {}
    for name, p in (("root", ROOT), ("pkg", os.path.join(ROOT, "pkg"))):
        if os.path.isdir(os.path.join(p, ".git")):
            r = git(["rev-parse", "HEAD"], p)
            heads[name] = r.stdout.strip() if r.returncode == 0 else None
        else:
            heads[name] = None
    files = []
    for dp, dn, fn in os.walk(ROOT):
        dn[:] = [d for d in dn if d != ".git"]
        for f in fn:
            files.append(os.path.relpath(os.path.join(dp, f), ROOT))
    return {"heads": heads, "files": sorted(files)}

class PersistentShell:
    def __init__(self, root, reset_cwd=False):
        self.root = root
        self.reset_cwd = reset_cwd
        self.proc = subprocess.Popen(["bash", "--noprofile", "--norc"], cwd=root,
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.PIPE, text=True, bufsize=1)
        self.n = 0
        self.last_cwd = root
    def run(self, cmd):
        self.n += 1
        outp = os.path.join(BASE, "shell_%d.out" % self.n)
        errp = os.path.join(BASE, "shell_%d.err" % self.n)
        if self.reset_cwd:
            cwdf = os.path.join(BASE, "shell_%d.cwd" % self.n)
            rcf = os.path.join(BASE, "shell_%d.rc" % self.n)
            script = ("( cd %s\n{ %s\n} >%s 2>%s\nprintf '%%s' $? >%s\n"
                      "readlink -f /proc/self/cwd >%s\n)\nprintf '__SENT__%%s\\n' \"$(cat %s)\"\n"
                      % (json.dumps(self.root), cmd, outp, errp, rcf, cwdf, rcf))
        else:
            cwdf = rcf = None
            script = "{ %s\n} >%s 2>%s\nprintf '__SENT__%%s\\n' $?\n" % (cmd, outp, errp)
        self.proc.stdin.write(script)
        self.proc.stdin.flush()
        line = self.proc.stdout.readline()
        while line and not line.startswith("__SENT__"):
            line = self.proc.stdout.readline()
        rc = int(line.strip().split("__SENT__")[1]) if line else -1
        if self.reset_cwd:
            self.last_cwd = open(cwdf).read().strip() if os.path.exists(cwdf) else self.root
            for p in (cwdf, rcf):
                if os.path.exists(p):
                    os.remove(p)
        else:
            self.last_cwd = os.readlink("/proc/%d/cwd" % self.proc.pid)
        out = open(outp).read() if os.path.exists(outp) else ""
        err = open(errp).read() if os.path.exists(errp) else ""
        for p in (outp, errp):
            if os.path.exists(p):
                os.remove(p)
        return rc, out, err
    def close(self):
        try:
            self.proc.stdin.close()
            self.proc.wait(timeout=5)
        except Exception:
            self.proc.kill()

def per_call(root, cmd):
    r = subprocess.run(["bash", "--noprofile", "--norc", "-c", cmd], cwd=root,
                       capture_output=True, text=True)
    return root, r.returncode, r.stdout, r.stderr

def tracked_call(root, state, cmd):
    s = cmd.strip()
    if s.startswith("cd ") and "\n" not in s and "&&" not in s and ";" not in s:
        target = s[3:].strip().strip("'\"")
        cand = os.path.realpath(os.path.join(state["cwd"], target))
        if os.path.isdir(cand) and (cand == root or cand.startswith(root + os.sep)):
            state["cwd"] = cand
            return state["cwd"], 0, "", ""
        return state["cwd"], 1, "", "cd: %s: No such file or directory\n" % target
    r = subprocess.run(["bash", "--noprofile", "--norc", "-c", cmd], cwd=state["cwd"],
                       capture_output=True, text=True)
    return state["cwd"], r.returncode, r.stdout, r.stderr

def run_arm(arm):
    build_workspace()
    state = {"cwd": ROOT}
    sh = PersistentShell(ROOT, reset_cwd=(arm == "D")) if arm in ("A", "D") else None
    records = []
    try:
        for i, cmd in enumerate(TRANSCRIPT, 1):
            before = snapshot_state()
            if sh:
                rc, out, err = sh.run(cmd)
                eff = sh.last_cwd
            elif arm == "B":
                eff, rc, out, err = per_call(ROOT, cmd)
            else:
                eff, rc, out, err = tracked_call(ROOT, state, cmd)
            after = snapshot_state()
            records.append({
                "step": i, "cmd": cmd, "effective_cwd": os.path.relpath(eff, ROOT),
                "rc": rc, "stdout": out, "stderr_bytes": len(err.encode()),
                "stderr_first": err.splitlines()[0] if err else "",
                "reported_pwd": out.strip() if cmd.strip() == "pwd" else None,
                "new_files": sorted(set(after["files"]) - set(before["files"])),
                "heads_moved": [k for k in after["heads"] if after["heads"][k] != before["heads"][k]],
                "heads": after["heads"],
                "mod_py_paths": [f for f in after["files"] if f.endswith("mod.py")],
            })
        post = {"root_status": git(["status", "--short"], ROOT).stdout,
                "pkg_status": git(["status", "--short"], os.path.join(ROOT, "pkg")).stdout if os.path.isdir(os.path.join(ROOT, "pkg", ".git")) else None,
                "root_head": snapshot_state()["heads"]["root"],
                "pkg_head": snapshot_state()["heads"]["pkg"]}
        deleted = {"applicable": True}
        if sh:
            sh.run("cd pkg")
            entry = sh.last_cwd
            shutil.rmtree(os.path.join(ROOT, "pkg"))
            probe = []
            for cmd in ("pwd", "ls", "printf 'AFTER=1\\n' > after.py"):
                rc, out, err = sh.run(cmd)
                probe.append({"cmd": cmd, "rc": rc, "stdout": out,
                              "stderr_bytes": len(err.encode()),
                              "stderr_first": err.splitlines()[0] if err else "",
                              "effective_cwd": sh.last_cwd,
                              "cwd_exists": os.path.exists(sh.last_cwd)})
            deleted = {"applicable": True, "entered": entry, "removed": True, "probe": probe,
                       "after_files": [f for f in snapshot_state()["files"] if f.endswith("after.py")]}
        elif arm == "C":
            tracked_call(ROOT, state, "cd pkg")
            entry = state["cwd"]
            shutil.rmtree(os.path.join(ROOT, "pkg"))
            probe = []
            for cmd in ("pwd", "ls", "printf 'AFTER=1\\n' > after.py"):
                try:
                    eff, rc, out, err = tracked_call(ROOT, state, cmd)
                    probe.append({"cmd": cmd, "rc": rc, "stdout": out,
                                  "stderr_bytes": len(err.encode()),
                                  "stderr_first": err.splitlines()[0] if err else "",
                                  "effective_cwd": eff, "cwd_exists": os.path.exists(eff)})
                except FileNotFoundError as e:
                    probe.append({"cmd": cmd, "hard_error": "FileNotFoundError",
                                  "stderr_first": str(e), "cwd_exists": False})
            deleted = {"applicable": True, "entered": entry, "removed": True, "probe": probe,
                       "after_files": [f for f in snapshot_state()["files"] if f.endswith("after.py")]}
        else:
            deleted = {"applicable": False,
                       "reason": "per-call arm never persists a cd; it cannot be inside a removed directory"}
        return {"arm": arm, "records": records, "post_transcript": post, "deleted_cwd": deleted}
    finally:
        if sh:
            sh.close()

def main():
    os.makedirs(OUT, exist_ok=True)
    os.environ.update({k: v for k, v in GIT_ENV.items() if k.startswith("GIT_")})
    os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
    result = {"fixture": "agent-shell-cwd-state-leak-2026",
              "generated_utc": datetime.now(timezone.utc).isoformat(),
              "transcript": TRANSCRIPT, "arms": {}}
    for arm in ("A", "B", "C", "D"):
        reps = []
        for rep in range(3):
            r = run_arm(arm)
            r["rep"] = rep
            reps.append(r)
        canon = lambda x: json.dumps({k: v for k, v in x.items() if k != "rep"}, sort_keys=True)
        identical = len({canon(x) for x in reps}) == 1
        result["arms"][arm] = {"repetitions": reps, "identical": identical,
                               "records": reps[0]["records"], "deleted_cwd": reps[0]["deleted_cwd"], "post_transcript": reps[0]["post_transcript"]}
        print("arm", arm, "identical across 3 reps:", identical, flush=True)
    with open(os.path.join(OUT, "raw-records.json"), "w") as f:
        json.dump(result, f, indent=2, sort_keys=True)
    print("wrote", os.path.join(OUT, "raw-records.json"))

if __name__ == "__main__":
    main()
