#!/usr/bin/env python3
"""Fake tool command: a launcher that starts a long-lived 'server' descendant.

This mirrors the shape of a real tool call (test worker, dev server, migration):
the process the harness starts is a launcher; the process that actually holds a
port and keeps working is its child. The launcher stays alive while the child
runs, so killing the launcher is not the same as killing the tree.

usage: spawn_tree.py <run_dir> <port>
"""
import json
import os
import subprocess
import sys

SERVER = r'''
import os, socket, sys, time, traceback
out, port = sys.argv[1], int(sys.argv[2])
try:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind(("127.0.0.1", port))
    s.listen(16)
except OSError as exc:
    with open(os.path.join(out, "bind-error.txt"), "w") as fh:
        fh.write("%s: %s\n" % (type(exc).__name__, exc))
    sys.exit(98)
os.makedirs(out, exist_ok=True)
hb = open(os.path.join(out, "heartbeat.log"), "a", buffering=1)
hb.write("start pid=%d port=%d t=%.3f\n" % (os.getpid(), port, time.time()))
while True:
    hb.write("%.3f %d\n" % (time.time(), os.getpid()))
    time.sleep(0.1)
'''


def main():
    out, port = sys.argv[1], int(sys.argv[2])
    os.makedirs(out, exist_ok=True)
    child = subprocess.Popen([sys.executable, "-c", SERVER, out, str(port)])
    with open(os.path.join(out, "pids.json"), "w") as fh:
        json.dump({"launcher": os.getpid(), "child": child.pid, "port": port}, fh)
    raise SystemExit(child.wait())


if __name__ == "__main__":
    main()
