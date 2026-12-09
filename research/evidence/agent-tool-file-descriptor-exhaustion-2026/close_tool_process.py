#!/usr/bin/env python3
"""Bound subprocess descriptor retention in an agent tool wrapper.

A Popen built with stdin=PIPE, stdout=PIPE and stderr=PIPE holds three pipe
descriptor ends in the parent process after the child exits. CPython closes them
when the Popen object becomes unreachable (Popen.__del__ / the io objects'
finalisers), so a harness that keeps finished Popen objects in a registry keeps
the descriptors alive too. Three calls per retained handle is enough to exhaust
a small RLIMIT_NOFILE in a long session.

close_tool_process() closes the three pipe ends, reaps the child and returns the
handle to a bounded registry so a finished call cannot pin descriptors.
"""
import gc
import os
import subprocess
import time

DEFAULT_TIMEOUT = 5.0


def fd_count():
    """Open descriptors of this process (Linux). Returns None where /proc is absent."""
    try:
        return len(os.listdir("/proc/self/fd"))
    except OSError:
        return None


def close_tool_process(proc, timeout=DEFAULT_TIMEOUT, kill=False):
    """Release every descriptor this Popen holds and reap the child.

    Steps, each guarded so a partly-initialised or already-dead handle is safe:
      1. optionally kill (kill=True) or terminate the child;
      2. close stdin, stdout, stderr — this is the step that returns the three
         pipe descriptor ends to the process even while the object stays alive;
      3. wait with a timeout so a killed child is reaped, not left a zombie;
      4. return proc so a caller can still read status that it wants to keep.
    """
    if proc is None:
        return None
    if kill:
        try:
            if proc.poll() is None:
                proc.kill()
        except OSError:
            pass
    else:
        try:
            if proc.poll() is None:
                proc.terminate()
        except OSError:
            pass
    for stream in (proc.stdin, proc.stdout, proc.stderr):
        if stream is None:
            continue
        try:
            stream.close()
        except (OSError, ValueError):
            pass
    try:
        proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        try:
            proc.kill()
            proc.wait(timeout=timeout)
        except (OSError, subprocess.TimeoutExpired):
            pass
    return proc


class BoundedRegistry:
    """Keep at most `limit` finished handles, closing whatever it evicts.

    A registry is often kept for status reporting. Bounding it and calling
    close_tool_process() on eviction turns an unbounded leak into a constant
    ceiling of limit * 3 descriptors.
    """

    def __init__(self, limit=8):
        if limit < 1:
            raise ValueError("limit must be >= 1")
        self.limit = limit
        self._items = []

    def add(self, proc):
        self._items.append(proc)
        while len(self._items) > self.limit:
            close_tool_process(self._items.pop(0))
        return proc

    def clear(self):
        for proc in self._items:
            close_tool_process(proc)
        self._items.clear()
        gc.collect()

    def __len__(self):
        return len(self._items)
