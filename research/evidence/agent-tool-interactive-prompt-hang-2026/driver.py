#!/usr/bin/env python3
"""Driver for the interactive-prompt hang matrix. Stdlib only, no network.

Shapes (what a harness actually hands a spawned command):
  S1 inherited     stdin = the driver's own stdin (/dev/null in this runtime)
  S2 held_pipe     stdin = read end of a pipe the driver keeps open and never writes
  S3 devnull       stdin = /dev/null, no controlling terminal
  S4 tty_devnull   stdin = /dev/null, child gets a controlling terminal (setsid+TIOCSCTTY)
  S5 tty_terminal  stdin = the pty slave (terminal device), controlling terminal attached

Modes:
  stdin    child python reads stdin to EOF
  bashread /bin/bash -c 'read -r line; echo "READ_OK:$line"'
  devtty   child opens /dev/tty, writes 'Password: ', reads one line

Budget per trial: 2.0 s. Trials: 5.
"""
import csv
import errno
import fcntl
import json
import os
import select
import subprocess
import sys
import termios
import time

PY = sys.executable
HERE = os.path.dirname(os.path.abspath(__file__))
CHILD = os.path.join(HERE, "child.py")
OUT = os.path.join(HERE, "evidence")
BUDGET = 2.0
TRIALS = 5

os.makedirs(OUT, exist_ok=True)


def cmd_for(mode):
    if mode == "stdin":
        return [PY, CHILD, "stdin"]
    if mode == "bashread":
        return ["/bin/bash", "-c", 'read -r line; echo "READ_OK:$line"']
    if mode == "devtty":
        return [PY, CHILD, "devtty"]
    raise SystemExit("bad mode")


def preexec_ctty(slave_fd):
    def fn():
        os.setsid()
        try:
            fcntl.ioctl(slave_fd, termios.TIOCSCTTY, 0)
        except OSError:
            pass
    return fn


def proc_state(pid):
    st = wch = ""
    try:
        with open("/proc/%d/stat" % pid) as f:
            fields = f.read().split()
            st = fields[2] if len(fields) > 2 else ""
        with open("/proc/%d/wchan" % pid) as f:
            wch = f.read().strip()
    except OSError:
        st = "gone"
    return st, wch


def run_trial(shape, mode, trial):
    tag = "%s_%s_%d" % (shape, mode, trial)
    sout = os.path.join(OUT, "stdout_%s.txt" % tag)
    serr = os.path.join(OUT, "stderr_%s.txt" % tag)
    ctl = {}
    fout = open(sout, "wb")
    ferr = open(serr, "wb")
    master = slave = None
    pipe_r = pipe_w = None
    stdin_obj = None
    pass_fds = ()

    if shape == "S1_inherited":
        stdin_obj = sys.stdin
    elif shape == "S2_held_pipe":
        pipe_r, pipe_w = os.pipe()
        stdin_obj = pipe_r
    elif shape == "S3_devnull":
        stdin_obj = open(os.devnull, "rb")
    elif shape in ("S4_tty_devnull", "S5_tty_terminal"):
        master, slave = os.openpty()
        pass_fds = (slave,)
        stdin_obj = slave if shape == "S5_tty_terminal" else open(os.devnull, "rb")
        ctl = {"slave": slave, "master": master}

    kwargs = dict(stdin=stdin_obj, stdout=fout, stderr=ferr, close_fds=True)
    if pass_fds:
        kwargs["pass_fds"] = pass_fds
        kwargs["preexec_fn"] = preexec_ctty(slave)

    t0 = time.monotonic()
    proc = subprocess.Popen(cmd_for(mode), **kwargs)
    timed_out = False
    rc = None
    try:
        rc = proc.wait(timeout=BUDGET)
    except subprocess.TimeoutExpired:
        timed_out = True
        st, wch = proc_state(proc.pid)
        ctl.update({"state": st, "wchan": wch})
        proc.kill()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            pass
    elapsed = round(time.monotonic() - t0, 3)

    transcript = b""
    if master is not None:
        while True:
            r, _, _ = select.select([master], [], [], 0.05)
            if not r:
                break
            try:
                chunk = os.read(master, 4096)
            except OSError:
                break
            if not chunk:
                break
            transcript += chunk
        with open(os.path.join(OUT, "pty_%s.bin" % tag), "wb") as f:
            f.write(transcript)

    for obj in (fout, ferr, stdin_obj, pipe_w, pipe_r, master, slave):
        if obj is None:
            continue
        try:
            if obj is sys.stdin:
                continue
            obj.close()
        except Exception:
            pass

    rec = {
        "shape": shape,
        "mode": mode,
        "trial": trial,
        "elapsed_s": elapsed,
        "budget_s": BUDGET,
        "exit_code": None if timed_out else rc,
        "still_running_at_budget": timed_out,
        "stdout_bytes": os.path.getsize(sout),
        "stderr_bytes": os.path.getsize(serr),
        "pty_transcript_bytes": len(transcript),
        "pty_transcript_repr": transcript[:200].decode("utf-8", "backslashreplace"),
        "child_state": ctl.get("state"),
        "child_wchan": ctl.get("wchan"),
        "would_record_success": (not timed_out) and rc == 0,
        "stdout_head": open(sout, "rb").read(120).decode("utf-8", "backslashreplace"),
        "stderr_head": open(serr, "rb").read(120).decode("utf-8", "backslashreplace"),
    }
    return rec


def main():
    rows = []
    shapes = ["S1_inherited", "S2_held_pipe", "S3_devnull", "S4_tty_devnull", "S5_tty_terminal"]
    modes = ["stdin", "bashread", "devtty"]
    for shape in shapes:
        for mode in modes:
            for trial in range(TRIALS):
                rows.append(run_trial(shape, mode, trial))
    with open(os.path.join(OUT, "matrix.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    with open(os.path.join(OUT, "probe.json"), "w") as f:
        json.dump({"budget_s": BUDGET, "trials": TRIALS,
                   "python": sys.version.split()[0], "uname": os.uname(),
                   "driver_stdin": os.readlink("/proc/self/fd/0"),
                   "rows": rows}, f, indent=1)
    summary = {}
    for r in rows:
        k = (r["shape"], r["mode"])
        s = summary.setdefault("%s|%s" % k, {"n": 0, "blocked": 0, "success": 0,
                                            "nonzero": 0, "rcs": set(),
                                            "stdout_bytes": set(),
                                            "stderr_bytes": set()})
        s["n"] += 1
        if r["still_running_at_budget"]:
            s["blocked"] += 1
        elif r["exit_code"] == 0:
            s["success"] += 1
        else:
            s["nonzero"] += 1
        s["rcs"].add(r["exit_code"])
        s["stdout_bytes"].add(r["stdout_bytes"])
        s["stderr_bytes"].add(r["stderr_bytes"])
    print("shape,mode,n,blocked,success,nonzero,rcs,stdout_bytes,stderr_bytes")
    for k in sorted(summary):
        s = summary[k]
        print("%s,%d,%d,%d,%d,%s,%s,%s" % (k, s["n"], s["blocked"], s["success"],
                                           s["nonzero"], sorted(s["rcs"], key=str),
                                           sorted(s["stdout_bytes"]), sorted(s["stderr_bytes"])))
    print("\nwchan/state observed:", sorted({(r["child_wchan"], r["child_state"]) for r in rows if r["still_running_at_budget"]}))
    print("elapsed total:", sum(r["elapsed_s"] for r in rows))


if __name__ == "__main__":
    main()
