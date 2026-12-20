#!/usr/bin/env python3
"""Prompt watchdog: turn a silent input block into a named failure.

Stdlib only, no network. Runs one command on a pseudo-terminal (or with
/dev/null as fd 0) and fails it by name instead of waiting for a run timeout:

  exit 0  OK                  the command finished inside the budget
  exit 3  SILENT_INPUT_BLOCK  no bytes on the terminal at all, process blocked
  exit 4  PROMPT_UNANSWERED   the last output looks like a prompt, then silence

Usage: python3 prompt_watchdog.py --shape tty|devnull [--budget 2.0] -- CMD...
"""
import argparse
import errno
import fcntl
import json
import os
import re
import select
import signal
import subprocess
import sys
import termios
import time

PROMPT = re.compile(r"(password|passphrase|continue|overwrite|username|"
                    r"\[y/n\]|\(yes/no\)|:\s*$|\?\s*$)", re.I)


def preexec_ctty(slave_fd):
    def fn():
        os.setsid()
        try:
            fcntl.ioctl(slave_fd, termios.TIOCSCTTY, 0)
        except OSError:
            pass
    return fn


def blocked_where(pid):
    try:
        with open("/proc/%d/stat" % pid) as f:
            state = f.read().split()[2]
        with open("/proc/%d/wchan" % pid) as f:
            wchan = f.read().strip()
        return state, wchan
    except OSError:
        return "gone", ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--shape", choices=["tty", "devnull"], default="tty")
    ap.add_argument("--budget", type=float, default=2.0)
    ap.add_argument("--out")
    ap.add_argument("cmd", nargs=argparse.REMAINDER)
    a = ap.parse_args()
    cmd = [c for c in a.cmd if c != "--"]
    if not cmd:
        raise SystemExit("no command")

    master = slave = None
    stdin_obj = None
    if a.shape == "tty":
        master, slave = os.openpty()
        stdin_obj = slave
        kwargs = dict(stdin=slave, stdout=slave, stderr=slave,
                      close_fds=True, pass_fds=(slave,),
                      preexec_fn=preexec_ctty(slave))
    else:
        stdin_obj = open(os.devnull, "rb")
        kwargs = dict(stdin=stdin_obj, stdout=subprocess.PIPE,
                      stderr=subprocess.STDOUT)

    t0 = time.monotonic()
    proc = subprocess.Popen(cmd, **kwargs)
    seen = b""
    last_byte_at = t0
    verdict, detail, exit_code = None, "", None

    while True:
        now = time.monotonic()
        rc = proc.poll()
        if rc is not None:
            verdict, exit_code = "OK", rc
            break
        if now - last_byte_at >= a.budget:
            state, wchan = blocked_where(proc.pid)
            last_line = seen.decode("utf-8", "replace").strip().splitlines()[-1:] or [""]
            last_line = last_line[0]
            if seen and PROMPT.search(last_line):
                verdict = "PROMPT_UNANSWERED"
                detail = "prompt=%r wchan=%s state=%s" % (last_line[-60:], wchan, state)
            else:
                verdict = "SILENT_INPUT_BLOCK"
                detail = "bytes_on_terminal=%d wchan=%s state=%s" % (len(seen), wchan, state)
            break
        if master is not None:
            r, _, _ = select.select([master], [], [], 0.05)
            if r:
                try:
                    chunk = os.read(master, 4096)
                except OSError as exc:
                    if exc.errno == errno.EIO:
                        chunk = b""
                    else:
                        raise
                if chunk:
                    seen += chunk
                    last_byte_at = time.monotonic()
        else:
            time.sleep(0.02)

    elapsed = round(time.monotonic() - t0, 3)
    if verdict != "OK":
        proc.kill()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        pass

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
            seen += chunk

    record = {"cmd": cmd, "shape": a.shape, "budget_s": a.budget,
              "verdict": verdict, "detail": detail, "exit_code": exit_code,
              "elapsed_s": elapsed,
              "output_repr": seen.decode("utf-8", "backslashreplace")[:200]}
    if a.out:
        os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
        old = []
        if os.path.exists(a.out):
            with open(a.out) as f:
                old = json.load(f)
        old.append(record)
        with open(a.out, "w") as f:
            json.dump(old, f, indent=1)
    print(json.dumps(record))
    sys.exit({"OK": 0, "SILENT_INPUT_BLOCK": 3, "PROMPT_UNANSWERED": 4}[verdict])


if __name__ == "__main__":
    main()
