#!/usr/bin/env python3
"""Timeout-kill coverage matrix: which wrapper shapes leave the tool tree alive?

Five shapes a real agent harness emits, five trials each, one fresh port per
trial. After the wrapper returns from its timeout we sample at +0.8 s (and a
0.5 s heartbeat delta) whether the launcher, the descendant, the listening port
and the heartbeat survive. Then a retry probe re-runs the same command on the
same port while the orphan still holds it.

CPU only, no model, no network, scratch under the given output directory.
usage: run_matrix.py <out_dir>
"""
import csv
import json
import os
import signal
import socket
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SPAWN = os.path.join(HERE, "spawn_tree.py")
TRIALS = 5
TIMEOUT_S = 1.2
CHECK_AFTER_S = 0.8
DELTA_S = 0.5

NODE_SCRIPT = (
    "const {execSync}=require('child_process');"
    "try{execSync(process.env.CMD,{timeout:1200,stdio:'ignore'});}"
    "catch(e){process.exit(1);}"
)


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def pid_alive(pid):
    try:
        os.kill(pid, 0)
    except (OSError, TypeError):
        return False
    try:
        with open("/proc/%d/stat" % pid) as fh:
            state = fh.read().rsplit(")", 1)[1].split()[0]
        return state != "Z"
    except OSError:
        return False


def port_accepts(port):
    s = socket.socket()
    s.settimeout(0.3)
    try:
        return s.connect_ex(("127.0.0.1", port)) == 0
    finally:
        s.close()


def hb_lines(path):
    try:
        with open(path) as fh:
            return sum(1 for line in fh if line.strip() and not line.startswith("start"))
    except OSError:
        return 0


def read_pids(d):
    try:
        with open(os.path.join(d, "pids.json")) as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def run_shape(shape, launcher, d, port):
    """Return (returncode/exception, elapsed, launcher_popen_or_None)."""
    t0 = time.time()
    popen = None
    result = ""
    if shape == "python_list":
        try:
            r = subprocess.run(launcher, timeout=TIMEOUT_S, capture_output=True)
            result = "rc=%d" % r.returncode
        except subprocess.TimeoutExpired:
            result = "TimeoutExpired"
    elif shape == "python_shell":
        cmd = " ".join(launcher)
        try:
            r = subprocess.run(cmd, shell=True, timeout=TIMEOUT_S, capture_output=True)
            result = "rc=%d" % r.returncode
        except subprocess.TimeoutExpired:
            result = "TimeoutExpired"
    elif shape == "node_execsync":
        env = dict(os.environ, CMD=" ".join(launcher))
        try:
            r = subprocess.run(["node", "-e", NODE_SCRIPT], env=env, timeout=TIMEOUT_S + 3,
                               capture_output=True)
            result = "rc=%d" % r.returncode
        except subprocess.TimeoutExpired:
            result = "TimeoutExpired(node)"
    elif shape == "gnu_timeout":
        r = subprocess.run(["timeout", "1.2s"] + launcher, capture_output=True)
        result = "rc=%d" % r.returncode
    elif shape == "killpg":
        popen = subprocess.Popen(launcher, start_new_session=True,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(TIMEOUT_S)
        try:
            os.killpg(popen.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        deadline = time.time() + 0.3
        while time.time() < deadline and pid_alive(popen.pid):
            time.sleep(0.02)
        try:
            os.killpg(popen.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        try:
            popen.wait(timeout=1)
        except subprocess.TimeoutExpired:
            pass
        result = "group_sigterm_then_sigkill"
    return result, time.time() - t0, popen


def sample(d, port, launcher_pid, child_pid):
    hb = os.path.join(d, "heartbeat.log")
    a = hb_lines(hb)
    alive_l = pid_alive(launcher_pid)
    alive_c = pid_alive(child_pid)
    accepts = port_accepts(port)
    time.sleep(DELTA_S)
    b = hb_lines(hb)
    return {
        "launcher_alive": alive_l,
        "descendant_alive": alive_c,
        "port_accepting": accepts,
        "heartbeat_advancing": b > a,
        "hb_before": a,
        "hb_after": b,
    }


def cleanup(pids, run_dir):
    for pid in (pids.get("child"), pids.get("launcher")):
        if pid and pid_alive(pid):
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass
    # sweep any process whose cmdline still names this run directory
    for entry in os.listdir("/proc"):
        if not entry.isdigit():
            continue
        try:
            with open("/proc/%s/cmdline" % entry, "rb") as fh:
                cmdline = fh.read().decode("utf-8", "replace")
        except OSError:
            continue
        if run_dir in cmdline and int(entry) != os.getpid():
            try:
                os.kill(int(entry), signal.SIGKILL)
            except OSError:
                pass


def main():
    out = os.path.abspath(sys.argv[1])
    os.makedirs(out, exist_ok=True)
    rows = []
    shapes = ["python_list", "python_shell", "node_execsync", "gnu_timeout", "killpg"]
    started = time.time()
    for shape in shapes:
        for i in range(1, TRIALS + 1):
            d = os.path.join(out, "runs", shape, "t%d" % i)
            os.makedirs(d, exist_ok=True)
            port = free_port()
            launcher = [sys.executable, SPAWN, d, str(port)]
            result, elapsed, popen = run_shape(shape, launcher, d, port)
            pids = read_pids(d)
            # the check point is +0.8 s after the wrapper returned from its timeout
            time.sleep(CHECK_AFTER_S)
            s = sample(d, port, pids.get("launcher"), pids.get("child"))
            row = {
                "shape": shape,
                "trial": i,
                "port": port,
                "wrapper_result": result,
                "wrapper_elapsed_s": round(elapsed, 3),
                "launcher_pid": pids.get("launcher"),
                "descendant_pid": pids.get("child"),
            }
            row.update(s)
            rows.append(row)
            print(json.dumps(row), flush=True)
            cleanup(pids, d)
            time.sleep(0.15)
    # retry probe: re-run python_list shape on the same port as a live orphan
    d = os.path.join(out, "runs", "retry_probe")
    os.makedirs(d, exist_ok=True)
    port = free_port()
    first = 0
    launcher = [sys.executable, SPAWN, d, str(port)]
    try:
        subprocess.run(launcher, timeout=TIMEOUT_S, capture_output=True)
    except subprocess.TimeoutExpired:
        pass
    time.sleep(CHECK_AFTER_S)
    pids = read_pids(d)
    hb = os.path.join(d, "heartbeat.log")
    before = hb_lines(hb)
    retry_dir = os.path.join(d, "retry")
    os.makedirs(retry_dir, exist_ok=True)
    retry = [sys.executable, SPAWN, retry_dir, str(port)]
    try:
        r = subprocess.run(retry, timeout=TIMEOUT_S + 1, capture_output=True)
        retry_rc = "rc=%d" % r.returncode
    except subprocess.TimeoutExpired:
        retry_rc = "TimeoutExpired"
    time.sleep(0.6)
    after = hb_lines(hb)
    try:
        with open(os.path.join(retry_dir, "bind-error.txt")) as fh:
            bind_error = fh.read().strip()
    except OSError:
        bind_error = None
    probe = {
        "shape": "python_list",
        "port": port,
        "retry_result": retry_rc,
        "retry_bind_error": bind_error,
        "retry_bound": bind_error is None,
        "heartbeat_lines_before_retry": before,
        "heartbeat_lines_after_retry": after,
        "orphan_still_writing": after > before,
        "orphan_pids": pids,
    }
    print(json.dumps({"retry_probe": probe}), flush=True)
    cleanup(pids, d)
    if os.path.exists(os.path.join(retry_dir, "pids.json")):
        cleanup(read_pids(retry_dir), retry_dir)
    with open(os.path.join(out, "matrix.csv"), "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    with open(os.path.join(out, "matrix.json"), "w") as fh:
        json.dump({"trials": rows, "retry_probe": probe}, fh, indent=2)
    tally = {}
    for row in rows:
        t = tally.setdefault(row["shape"], {"trials": 0, "descendant_survived": 0,
                                            "port_held": 0, "heartbeat_advanced": 0})
        t["trials"] += 1
        t["descendant_survived"] += int(bool(row["descendant_alive"]))
        t["port_held"] += int(bool(row["port_accepting"]))
        t["heartbeat_advanced"] += int(bool(row["heartbeat_advancing"]))
    print(json.dumps({"tally": tally}, indent=2))


if __name__ == "__main__":
    main()
