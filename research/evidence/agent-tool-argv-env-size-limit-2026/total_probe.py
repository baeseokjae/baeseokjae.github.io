#!/usr/bin/env python3
"""How much of the exec budget does the inherited environment take?

Same 4096-byte arguments as Arm C of fixture.py, but with the environment
pinned to a controlled size instead of inherited from the caller's shell.
Stdlib only; the child (child.py) reports nothing that is used here.
"""
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
CHILD = os.path.join(HERE, "child.py")
PY = sys.executable
CHUNK = 4096
OUT = os.path.join(HERE, "total_probe.jsonl")


def payload(length):
    unit = b"abcdefghijklmnopqrstuvwxyz0123456789"
    return (unit * (length // len(unit) + 1))[:length].decode("ascii")


def accepted(count, env):
    args = [PY, CHILD, "x", "argv"] + [payload(CHUNK)] * count
    try:
        subprocess.run(args, capture_output=True, timeout=120, env=env)
        return True
    except OSError:
        return False


rows = []
if os.path.exists(OUT):
    os.remove(OUT)  # each run rewrites the probe file, so a rerun is byte-stable
for env_bytes in (0, 4096, 65536):
    env = {"PATH": "/usr/bin:/bin"}
    if env_bytes:
        env["ROCKB_CONTEXT"] = payload(env_bytes)
    low, high = 1, 1024
    while high - low > 1:
        mid = (low + high) // 2
        if accepted(mid, env):
            low = mid
        else:
            high = mid
    row = {"env_bytes": env_bytes, "chunk_bytes": CHUNK, "max_accepted_args": low,
           "max_accepted_payload_bytes": low * CHUNK}
    rows.append(row)
    with open(OUT, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(row, sort_keys=True) + "\n")
    print(json.dumps(row, sort_keys=True), flush=True)
