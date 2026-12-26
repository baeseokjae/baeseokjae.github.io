"""Separate probe: does a forked child still log when its own lock is held?

Two sides, both starting from a parent thread that holds a module-global
``threading.Lock`` at fork time:

  logging_then_own_lock : the child writes one logging line, flushes the
                          handler, then blocks in ``LOCK.acquire()``.
  logging_only          : the child writes one logging line, flushes the
                          handler and exits 0.

The first side isolates "the child can log but cannot acquire": if the log
line reaches the file and the child is still parked in acquire at the
deadline, both facts come from the same child. The second side is the
control: if a logging call after fork returned quickly, then a hang in the
first side cannot be attributed to the logging module.

Each trial runs as its own process under an external timeout so a deadlock
is recorded as an outcome instead of blocking the runner. No slow handler is
installed here; that defect belongs to the main fixture's logging arm and is
disclosed in METHOD.md.

Usage:
    python probe_logging_vs_own_lock.py <outdir> <rows.jsonl>
    python probe_logging_vs_own_lock.py --cell <side> <trial> <outdir>
"""
import faulthandler
import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone

LOCK = threading.Lock()          # module-global; inherited held under fork
HOLD = threading.Event()         # holder thread has the lock
RELEASE = threading.Event()      # keep the holder alive until the child is gone

SIDES = ("logging_then_own_lock", "logging_only")
TRIALS = 2
CHILD_DEADLINE_S = 6.0
CELL_TIMEOUT_S = 20


def _redact(text, outdir):
    # Stack frames are all inside this probe; keep the file name, drop the path.
    text = re.sub(r'File "[^"]*/([^/"]+)"', r'File "<PROBE>/\1"', text)
    text = text.replace(os.path.abspath(outdir), "<TMPDIR>")
    text = text.replace(os.path.abspath(__file__), "<PROBE>/probe_logging_vs_own_lock.py")
    text = text.replace(os.path.dirname(os.path.abspath(__file__)), "<PROBE>")
    return text


def hold_lock_thread():
    def run():
        LOCK.acquire()
        HOLD.set()
        RELEASE.wait(15)
        try:
            LOCK.release()
        except Exception:
            pass
    t = threading.Thread(target=run, daemon=True)
    t.start()
    HOLD.wait(5)
    return t


def cell(side, trial, outdir):
    """Run one trial and return its row."""
    os.makedirs(outdir, exist_ok=True)
    tag = "%s-t%d" % (side, trial)
    log_path = os.path.join(outdir, tag + ".childlog")
    stack_path = os.path.join(outdir, tag + ".stack")

    import logging
    root = logging.getLogger()
    root.handlers[:] = [logging.FileHandler(log_path, mode="w")]
    root.setLevel(logging.INFO)

    hold_lock_thread()                  # lock provably held before the fork

    r, w = os.pipe()
    t0 = time.time()
    pid = os.fork()
    if pid == 0:                        # ---- child ----
        os.close(r)
        try:
            fh = open(stack_path, "w")
            faulthandler.dump_traceback_later(3.0, repeat=False, file=fh)
        except Exception:
            pass
        code = 4
        try:
            logging.info("child-first-line")
            for h in root.handlers:
                h.flush()
            if side == "logging_then_own_lock":
                LOCK.acquire()          # no timeout: inherited held means forever
            code = 0
        except BaseException:
            code = 4
        try:
            os.write(w, str(code).encode())
        finally:
            os.close(w)
            os._exit(code)

    # ---- parent ----
    os.close(w)
    status = None
    deadline = t0 + CHILD_DEADLINE_S
    while time.time() < deadline:
        p, st = os.waitpid(pid, os.WNOHANG)
        if p:
            status = st
            break
        time.sleep(0.02)
    hung = status is None
    if hung:
        try:
            os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        os.waitpid(pid, 0)
    try:
        raw = os.read(r, 32).decode().strip()
    except OSError:
        raw = ""
    os.close(r)
    wall = round(time.time() - t0, 3)

    stack = ""
    if os.path.exists(stack_path):
        with open(stack_path) as f:
            stack = f.read()
    got = ""
    if os.path.exists(log_path):
        with open(log_path) as f:
            got = f.read()
    RELEASE.set()

    return {
        "side": side,
        "trial": trial,
        "outcome": "hung" if hung else "exited",
        "wall_s": wall,
        "child_reported": int(raw) if raw.isdigit() else None,
        "child_log_line_present": "child-first-line" in got,
        "stack_has_lock_wait": ("acquire" in stack or "lock" in stack.lower()),
        "stack_head": _redact(" | ".join(
            ln.strip() for ln in stack.splitlines() if ln.strip()), outdir)[:400],
        "child_deadline_s": CHILD_DEADLINE_S,
        "kernel": os.uname().release,
        "py": sys.version.split()[0],
        "utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }


def main():
    if sys.argv[1] == "--cell":
        side, trial, outdir = sys.argv[2], int(sys.argv[3]), sys.argv[4]
        sys.stdout.write(json.dumps(cell(side, trial, outdir)) + "\n")
        sys.stdout.flush()
        os._exit(0)

    outdir, rows_path = sys.argv[1], sys.argv[2]
    rows = []
    with open(rows_path, "w") as fh:
        for side in SIDES:
            for trial in range(1, TRIALS + 1):
                try:
                    cp = subprocess.run(
                        [sys.executable, os.path.abspath(__file__),
                         "--cell", side, str(trial), outdir],
                        capture_output=True, text=True, timeout=CELL_TIMEOUT_S)
                    line = [l for l in cp.stdout.splitlines() if l.startswith("{")]
                    row = json.loads(line[-1]) if line else {}
                    row.setdefault("side", side)
                    row.setdefault("trial", trial)
                    row.setdefault("outcome", "cell_error")
                    if not line:
                        row["cell_stderr"] = _redact((cp.stderr or "")[-300:], outdir)
                except subprocess.TimeoutExpired:
                    row = {"side": side, "trial": trial,
                           "outcome": "runner_timeout"}
                rows.append(row)
                fh.write(json.dumps(row) + "\n")
                fh.flush()
                print(side, trial, row.get("outcome"),
                      row.get("child_log_line_present"),
                      row.get("wall_s"), flush=True)
    print("TOTAL", len(rows))


if __name__ == "__main__":
    main()
