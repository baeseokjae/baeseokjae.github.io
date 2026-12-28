"""Parent harness: spawn child.py with stdout on a pipe of a chosen size, kill at
a deterministic progress index delivered over a dedicated control pipe.

Records, per run: bytes recovered, complete lines recovered, last progress index
seen, exit code / terminating signal, whether the child finished before the kill.
"""
import argparse
import fcntl
import json
import os
import re
import signal
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
CHILD = os.path.join(HERE, "child.py")
LINE_RE = re.compile(rb"^PROGRESS (\d{4}) ", re.M)

CELLS = [
    # name, mode, extra argv, extra env, stdout target, signal, kill index, pipe size
    ("A_default_k40", "print", [], {}, "pipe", "SIGKILL", 40, 65536),
    ("A_default_k250", "print", [], {}, "pipe", "SIGKILL", 250, 65536),
    ("B_dash_u_k40", "print", ["-u"], {}, "pipe", "SIGKILL", 40, 65536),
    ("B_dash_u_k250", "print", ["-u"], {}, "pipe", "SIGKILL", 250, 65536),
    ("C_env_unbuffered_k40", "print", [], {"PYTHONUNBUFFERED": "1"}, "pipe", "SIGKILL", 40, 65536),
    ("D_reconfigure_k40", "reconfigure", [], {}, "pipe", "SIGKILL", 40, 65536),
    ("E_logging_stderr_k40", "logging_stream", [], {}, "pipe", "SIGKILL", 40, 65536),
    ("E_logging_stderr_k250", "logging_stream", [], {}, "pipe", "SIGKILL", 250, 65536),
    ("F_logging_file_k40", "logging_file", [], {}, "pipe", "SIGKILL", 40, 65536),
    ("F_logging_file_k250", "logging_file", [], {}, "pipe", "SIGKILL", 250, 65536),
    ("G_print_redirect_file_k40", "print", [], {}, "file", "SIGKILL", 40, 65536),
    ("H1_sigterm_default_k40", "print", [], {}, "pipe", "SIGTERM", 40, 65536),
    ("H2_sigterm_flush_handler_k40", "sigterm_handler", [], {}, "pipe", "SIGTERM", 40, 65536),
    ("I_A_pipe8k_k40", "print", [], {}, "pipe", "SIGKILL", 40, 8192),
    ("I_A_pipe8k_k250", "print", [], {}, "pipe", "SIGKILL", 250, 8192),
    ("I_A_pipe64k_k40", "print", [], {}, "pipe", "SIGKILL", 40, 65536),
    ("I_A_pipe64k_k250", "print", [], {}, "pipe", "SIGKILL", 250, 65536),
    ("J_clean_exit_A", "print", [], {}, "pipe", None, None, 65536),
    ("J_clean_exit_B", "print", ["-u"], {}, "pipe", None, None, 65536),
    ("J_clean_exit_F", "logging_file", [], {}, "pipe", None, None, 65536),
]


def run_once(cell, total, logfile_dir, seed_note):
    name, mode, argv, env_extra, target, sig, kill_index, pipe_size = cell
    env = dict(os.environ)
    env.update({"MODE": mode, "TOTAL": str(total), "SLEEP": "0.003", "SEED": "fixed"})
    env.update(env_extra)
    logpath = os.path.join(logfile_dir, name + ".log")
    env["LOGFILE"] = logpath
    env["PYTHONHASHSEED"] = "0"

    out_r, out_w = os.pipe()
    ctl_r, ctl_w = os.pipe()
    try:
        fcntl.fcntl(out_w, 1031, pipe_size)  # F_SETPIPE_SZ
    except OSError as exc:
        pass
    env["ROCKB_CTL_FD"] = str(ctl_w)
    argv_full = [sys.executable] + argv + [CHILD]

    chunks = []
    t0 = time.monotonic()
    if target == "file":
        redirect = os.path.join(logfile_dir, name + ".stdout.txt")
        fh = open(redirect, "wb")
        proc = subprocess.Popen(argv_full, stdout=fh, stderr=subprocess.PIPE,
                                env=env, pass_fds=(ctl_w,), cwd=HERE)
    else:
        redirect = None
        proc = subprocess.Popen(argv_full, stdout=out_w, stderr=subprocess.PIPE,
                                env=env, pass_fds=(ctl_w,), cwd=HERE)
    os.close(out_w)
    os.close(ctl_w)
    if target == "file":
        fh.close()

    def drain():
        while True:
            b = os.read(out_r, 65536)
            if not b:
                return
            chunks.append((time.monotonic() - t0, b))

    t = threading.Thread(target=drain, daemon=True)
    t.start()

    stderr_data = b""
    killed_at = None
    if sig:
        seen = 0
        while True:
            b = os.read(ctl_r, 4096)
            if not b:
                break
            seen += len(b)
            if seen >= kill_index:
                try:
                    os.kill(proc.pid, getattr(signal, sig))
                    killed_at = time.monotonic() - t0
                except ProcessLookupError:
                    pass
                break
    _, err = proc.communicate(timeout=30)
    stderr_data = err or b""
    t.join(timeout=5)
    os.close(out_r)
    os.close(ctl_r)

    data = b"".join(c for _, c in chunks)
    if target == "file":
        with open(redirect, "rb") as f:
            data = f.read()
    if mode == "logging_stream":
        data = stderr_data
    if mode == "logging_file":
        with open(logpath, "rb") as f:
            data = f.read()
    complete = LINE_RE.findall(data)
    indices = [int(x) for x in complete]
    lines_total = data.count(b"\n")
    return {
        "cell": name,
        "mode": mode,
        "stdout_target": target,
        "signal": sig,
        "kill_index": kill_index,
        "pipe_size_bytes": pipe_size,
        "sleep_s_between_lines": 0.003,
        "total_lines_configured": total,
        "bytes_recovered": len(data),
        "newlines_recovered": lines_total,
        "progress_lines_recovered": len(indices),
        "last_progress_index": max(indices) if indices else 0,
        "first_progress_index": min(indices) if indices else 0,
        "exit_code": proc.returncode,
        "terminating_signal": -proc.returncode if proc.returncode and proc.returncode < 0 else None,
        "killed_at_monotonic_s": round(killed_at, 4) if killed_at else None,
        "completed_before_kill": (kill_index is not None and (max(indices) if indices else 0) >= total and proc.returncode == 0),
        "stderr_bytes": len(stderr_data),
        "elapsed_s": round(time.monotonic() - t0, 4),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--reps", type=int, default=3)
    ap.add_argument("--total", type=int, default=300)
    ap.add_argument("--out", required=True)
    ap.add_argument("--logdir", required=True)
    args = ap.parse_args()
    os.makedirs(args.logdir, exist_ok=True)
    results = []
    for cell in CELLS:
        for rep in range(args.reps):
            rec = run_once(cell, args.total, args.logdir, rep)
            rec["rep"] = rep
            results.append(rec)
            print(json.dumps(rec))
            sys.stdout.flush()
    with open(args.out, "w") as f:
        json.dump({"generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                   "python": sys.version, "cells": len(CELLS), "reps": args.reps,
                   "total_lines": args.total, "records": results}, f, indent=1)


if __name__ == "__main__":
    main()
