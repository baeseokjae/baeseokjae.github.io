#!/usr/bin/env python3
"""Child probe: report exactly what bytes reached this process.

Never trusts the caller: reads argv[1] or ROCKB_PAYLOAD from its own
environment and reports the observed byte length plus a hash prefix, so a
truncated payload is visible rather than inferred.
"""
import hashlib
import json
import os
import sys

mode = sys.argv[2] if len(sys.argv) > 2 else "argv"
# Optional argv[3]: the environment variable to read in env mode. Defaults to
# ROCKB_PAYLOAD, so every existing caller (fixture.py, arms A/B/D/E) is unchanged.
env_name = sys.argv[3] if len(sys.argv) > 3 else "ROCKB_PAYLOAD"
if mode == "argv":
    payload = sys.argv[1] if len(sys.argv) > 1 else ""
    raw = payload.encode("utf-8", "surrogateescape")
elif mode == "env":
    payload = os.environ.get(env_name, "")
    raw = payload.encode("utf-8", "surrogateescape")
elif mode == "stdin":
    raw = sys.stdin.buffer.read()
elif mode == "file":
    with open(sys.argv[1], "rb") as handle:
        raw = handle.read()
else:
    raise SystemExit("unknown mode")

print(json.dumps({
    "mode": mode,
    "received_bytes": len(raw),
    "sha256_12": hashlib.sha256(raw).hexdigest()[:12],
    "argv0_bytes": len(sys.argv[0].encode()),
}))
