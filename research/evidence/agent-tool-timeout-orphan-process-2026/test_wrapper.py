#!/usr/bin/env python3
"""Positive/negative control for run_tool_with_tree_cleanup.py.

Runs the same spawn_tree fixture under the cleanup wrapper and verifies that no
descendant survives, the declared port is free and the heartbeat stopped.
usage: test_wrapper.py <run_dir>
"""
import json
import os
import socket
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from run_tool_with_tree_cleanup import run_tool_with_tree_cleanup  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def main():
    d = os.path.abspath(sys.argv[1])
    os.makedirs(d, exist_ok=True)
    port = free_port()
    res = run_tool_with_tree_cleanup([sys.executable, os.path.join(HERE, "spawn_tree.py"), d, str(port)],
                                     timeout=1.2)
    time.sleep(0.8)
    s = socket.socket()
    s.settimeout(0.3)
    accepting = s.connect_ex(("127.0.0.1", port)) == 0
    s.close()
    hb = os.path.join(d, "heartbeat.log")
    a = sum(1 for line in open(hb)) if os.path.exists(hb) else 0
    time.sleep(0.5)
    b = sum(1 for line in open(hb)) if os.path.exists(hb) else 0
    out = {"result": res, "port": port, "port_accepting_after": accepting,
           "heartbeat_lines": [a, b], "heartbeat_advancing_after": b > a}
    print(json.dumps(out))
    assert res["timed_out"] and not accepting and b == a and not res["survivors"]
    print("PASS: timeout returned, tree gone, port free, heartbeat stopped")


if __name__ == "__main__":
    main()
