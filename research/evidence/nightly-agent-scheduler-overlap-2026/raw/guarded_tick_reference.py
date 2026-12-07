#!/usr/bin/env python3
"""Reference guarded tick for an unattended maintenance agent.

One process per scheduler tick. Prevents overlap with a non-blocking flock and
prevents repetition with a marker keyed on the target state (a lockfile digest
or commit). Exits 3 on a skip, and 4 after MAX_SKIPS consecutive skips so a
stalled lock is loud instead of silent.

Usage: STATE=$(sha256sum package-lock.json | cut -d' ' -f1) python3 guarded_tick.py
Env: JOB (command), LOCK_DIR, MAX_SKIPS, JOB_TIMEOUT
"""
import fcntl, hashlib, os, subprocess, sys

LOCK_DIR = os.environ.get("LOCK_DIR", "/var/tmp/nightly-agent")
JOB = os.environ.get("JOB", "")
STATE = os.environ.get("STATE") or ""
MAX_SKIPS = int(os.environ.get("MAX_SKIPS", "3"))
TIMEOUT = float(os.environ.get("JOB_TIMEOUT", "3600"))
os.makedirs(LOCK_DIR, exist_ok=True)
if not STATE:
    sys.exit("STATE must be the digest of the target state (lockfile or commit)")

lock_path = os.path.join(LOCK_DIR, "nightly.lock")
marker_path = os.path.join(LOCK_DIR, "done-%s.marker" % STATE)
skip_path = os.path.join(LOCK_DIR, "consecutive-skips")
lock = open(lock_path, "a+")
try:
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
except BlockingIOError:
    n = (int(open(skip_path).read()) if os.path.exists(skip_path) else 0) + 1
    open(skip_path, "w").write(str(n))
    sys.exit(4 if n >= MAX_SKIPS else 3)

try:
    fd = os.open(marker_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    os.close(fd)
except FileExistsError:
    open(skip_path, "w").write("0")
    sys.exit(3)

rc = 1
try:
    rc = subprocess.run(JOB, shell=True, timeout=TIMEOUT).returncode
finally:
    if rc != 0:
        os.unlink(marker_path)  # a failed run must be retryable
    else:
        open(skip_path, "w").write("0")
sys.exit(rc)
