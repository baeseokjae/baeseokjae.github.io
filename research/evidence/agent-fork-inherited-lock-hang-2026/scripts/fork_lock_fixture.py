"""One arm/rep cell for the fork-inherited-lock experiment.

Usage: python fork_lock_fixture.py <arm> <rep> <outdir>  (the recorded run used a copy named cell.py)
Prints one JSON line describing the outcome. Each cell is launched by the
runner as its own process under an external `timeout`, so a hang inside the
forking parent still yields an outcome.
"""
import json
import logging
import os
import signal
import sys
import threading
import time
import faulthandler

LOCK = threading.Lock()          # module-global; inherited held under fork
HOLD = threading.Event()         # parent-thread "lock is held" signal
RELEASE = threading.Event()      # keep the holder thread alive
BUSY_STOP = threading.Event()

LOG_PATH = None


def hold_lock_thread(wait=True, timeout=None):
    def run():
        ok = LOCK.acquire(wait, timeout) if timeout is not None else LOCK.acquire(wait)
        if ok:
            HOLD.set()
            RELEASE.wait(30)
            try:
                LOCK.release()
            except Exception:
                pass
    t = threading.Thread(target=run, daemon=True)
    t.start()
    HOLD.wait(5)
    return t


def busy_thread():
    def spin():
        while not BUSY_STOP.is_set():
            pass
    t = threading.Thread(target=spin, daemon=True)
    t.start()
    time.sleep(0.2)
    return t


# ---------- child bodies ----------
def child_acquire_blocking():
    LOCK.acquire()          # no timeout: blocks forever if inherited held
    return 0


def child_acquire_nonblocking():
    return 0 if LOCK.acquire(False) else 3


def child_first_log():
    logging.info("child-first-line")
    for h in logging.getLogger().handlers:
        try:
            h.flush()
        except Exception:
            pass
    return 0


def child_sqlite():
    import sqlite3
    con = sqlite3.connect(":memory:")
    con.execute("create table t(x)")
    con.execute("insert into t values (1)")
    con.commit()
    con.close()
    return 0


def child_import_stdlib():
    import json.decoder, urllib.parse, sqlite3, http.client
    return 0


def run_fork_cell(child_fn, outdir, tag, timeout=6.0):
    stack_path = os.path.join(outdir, tag + ".stack")
    r, w = os.pipe()
    t0 = time.time()
    pid = os.fork()
    if pid == 0:                      # ---- child ----
        os.close(r)
        try:
            fh = open(stack_path, "w")
            faulthandler.dump_traceback_later(3.0, repeat=False, file=fh)
        except Exception:
            pass
        code = 4
        try:
            code = child_fn()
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
    deadline = t0 + timeout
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
    elapsed = round(time.time() - t0, 3)
    stack = ""
    if os.path.exists(stack_path):
        with open(stack_path) as f:
            stack = f.read()
    return {
        "outcome": "hung" if hung else "exited",
        "child_reported": int(raw) if raw.isdigit() else None,
        "wall_s": elapsed,
        "stack_has_lock_wait": ("acquire" in stack or "lock" in stack.lower()),
        "stack_head": " | ".join(
            ln.strip() for ln in stack.splitlines() if ln.strip())[:400],
    }


def run_mp_cell(method, child_fn, outdir, tag, timeout=6.0):
    import multiprocessing as mp
    ctx = mp.get_context(method)
    q = ctx.Queue()
    t0 = time.time()
    p = ctx.Process(target=_mp_entry, args=(child_fn, q))
    p.start()
    p.join(timeout)
    hung = p.is_alive()
    if hung:
        p.terminate()
        p.join(2)
        if p.is_alive():
            p.kill()
    code = None
    try:
        code = q.get_nowait()
    except Exception:
        code = None
    return {
        "outcome": "hung" if hung else "exited",
        "child_reported": code,
        "wall_s": round(time.time() - t0, 3),
        "stack_has_lock_wait": False,
        "stack_head": "",
    }


def _mp_entry(child_fn, q):
    name = child_fn
    fn = {"acquire_blocking": child_acquire_blocking,
          "first_log": child_first_log}.get(name)
    try:
        q.put(fn())
    except BaseException:
        q.put(4)


# ---------- arms ----------
def arm(arm, outdir, tag):
    if arm == "fork_lock_held_blocking":
        hold_lock_thread()
        return run_fork_cell(child_acquire_blocking, outdir, tag)
    if arm == "fork_lock_held_nonblocking":
        hold_lock_thread()
        return run_fork_cell(child_acquire_nonblocking, outdir, tag)
    if arm == "fork_logging_lock_held":
        # a thread is inside a slow logging handler, holding the module lock
        global LOG_PATH
        LOG_PATH = os.path.join(outdir, tag + ".childlog")

        class Slow(logging.Handler):
            def emit(self, record):
                time.sleep(60)         # holds the handler+module lock across the fork, never released before the child timeout

        root = logging.getLogger()
        root.handlers[:] = [Slow(), logging.FileHandler(LOG_PATH)]
        root.setLevel(logging.INFO)
        t = threading.Thread(target=lambda: logging.info("parent-line"), daemon=True)
        t.start()
        time.sleep(0.5)                # parent thread now holds logging._lock
        res = run_fork_cell(child_first_log, outdir, tag, timeout=5.0)
        got = ""
        if os.path.exists(LOG_PATH):
            with open(LOG_PATH) as f:
                got = f.read()
        res["child_log_line_present"] = "child-first-line" in got
        return res
    if arm == "fork_busy_thread_no_lock":
        busy_thread()
        return run_fork_cell(child_acquire_nonblocking, outdir, tag)
    if arm == "fork_no_thread_control":
        return run_fork_cell(child_acquire_nonblocking, outdir, tag)
    if arm == "fork_lock_held_sqlite":
        hold_lock_thread()
        return run_fork_cell(child_sqlite, outdir, tag)
    if arm == "fork_lock_held_import":
        hold_lock_thread()
        return run_fork_cell(child_import_stdlib, outdir, tag)
    if arm == "spawn_lock_held_blocking":
        hold_lock_thread()
        return run_mp_cell("spawn", "acquire_blocking", outdir, tag)
    if arm == "forkserver_lock_held_blocking":
        hold_lock_thread()
        return run_mp_cell("forkserver", "acquire_blocking", outdir, tag)
    if arm == "spawn_no_thread_control":
        return run_mp_cell("spawn", "acquire_blocking", outdir, tag)
    raise SystemExit("unknown arm: " + arm)


def main():
    a, rep, outdir = sys.argv[1], sys.argv[2], sys.argv[3]
    tag = "%s-r%s" % (a, rep)
    os.makedirs(outdir, exist_ok=True)
    t0 = time.time()
    res = arm(a, outdir, tag)
    res.update({"arm": a, "rep": int(rep),
                "cell_wall_s": round(time.time() - t0, 3),
                "uname": os.uname().release, "py": sys.version.split()[0]})
    sys.stdout.write(json.dumps(res) + chr(10))
    sys.stdout.flush()
    os._exit(0)


if __name__ == "__main__":
    main()
