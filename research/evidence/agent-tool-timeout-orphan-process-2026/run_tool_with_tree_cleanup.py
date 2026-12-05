#!/usr/bin/env python3
"""Make 'timed out' and 'stopped' the same verdict.

Starts the tool as its own session/process-group leader, so a timeout can be
delivered to the whole tree rather than to the launcher alone. Returns only
after the group is gone (SIGTERM, bounded grace, SIGKILL) and reports whether
anything survived.

Caveat: a descendant that calls setsid()/double-forks leaves this group; use a
cgroup, a systemd scope or a subreaper where the tool may daemonize.
"""
import os
import signal
import subprocess
import time


def _alive(pid):
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    try:
        with open("/proc/%d/stat" % pid) as fh:
            return fh.read().rsplit(")", 1)[1].split()[0] != "Z"
    except OSError:
        return False


def run_tool_with_tree_cleanup(argv, timeout, grace=2.0):
    proc = subprocess.Popen(argv, start_new_session=True)
    try:
        return {"returncode": proc.wait(timeout=timeout), "timed_out": False,
                "survivors": []}
    except subprocess.TimeoutExpired:
        pass
    pgid = proc.pid  # start_new_session makes the child the group leader
    for sig, budget in ((signal.SIGTERM, grace), (signal.SIGKILL, 1.0)):
        try:
            os.killpg(pgid, sig)
        except ProcessLookupError:
            break
        end = time.time() + budget
        while time.time() < end and _alive(proc.pid):
            time.sleep(0.05)
    try:
        proc.wait(timeout=1.0)
    except subprocess.TimeoutExpired:
        pass
    survivors = [pid for pid in _group_members(pgid) if _alive(pid)]
    return {"returncode": proc.returncode, "timed_out": True, "survivors": survivors}


def _group_members(pgid):
    members = []
    for entry in os.listdir("/proc"):
        if not entry.isdigit():
            continue
        try:
            with open("/proc/%s/stat" % entry) as fh:
                fields = fh.read().rsplit(")", 1)[1].split()
            if int(fields[2]) == pgid:  # field 5 of stat: pgrp
                members.append(int(entry))
        except (OSError, IndexError, ValueError):
            continue
    return members
