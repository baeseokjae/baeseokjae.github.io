#!/usr/bin/env python3
"""Deterministic log-rotation fixture for BLO-5852 / agent-log-rotation-open-fd-2026.

One host, Python stdlib only, no network. A writer emits numbered JSONL lines
every ~2 ms to agent.log; a rotation happens after line 200; the fixture stops
after line 400 and reconstructs which sequence numbers survive in which file.

Modes
  R   raw os.write writer, O_APPEND; rotation = rename + create new empty path
  F   logging.FileHandler; rotation = rename + create new empty path
  W   logging.handlers.WatchedFileHandler; rotation = rename + create new empty path
  C   raw O_APPEND writer; rotation = copy + 20 ms gap + truncate(path, 0)
  CA  raw tracked-offset writer (no O_APPEND); same copytruncate as C
  N   control: raw O_APPEND writer, no rotation

Output: JSON with per-trial rows + summary, plus a CSV of the trial rows.
"""

import json
import logging
import logging.handlers
import os
import platform
import shutil
import socket
import sys
import threading
import time
import traceback
from pathlib import Path

TRIALS_PER_MODE = 10
LINES_BEFORE = 200
LINES_AFTER = 200
EMIT_INTERVAL_S = 0.002
COPY_TRUNCATE_GAP_S = 0.020
MODES = ["R", "F", "W", "C", "CA", "N"]
LINE_PREFIX = "agent-run"


def make_line(seq):
    return json.dumps(
        {
            "seq": seq,
            "ts": round(time.time(), 6),
            "event": LINE_PREFIX,
            "msg": "tool_call dispatch ok",
        },
        separators=(",", ":"),
    ) + "\n"


class RawAppendWriter:
    """os.write on an O_APPEND descriptor: the fd's offset is irrelevant."""

    def __init__(self, path):
        self.fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o644)

    def write(self, text):
        os.write(self.fd, text.encode())

    def fd_ino(self):
        st = os.fstat(self.fd)
        return st.st_dev, st.st_ino, st.st_size

    def close(self):
        os.close(self.fd)


class RawTrackedWriter:
    """os.write on a descriptor opened WITHOUT O_APPEND: the fd keeps an offset."""

    def __init__(self, path):
        self.fd = os.open(path, os.O_WRONLY | os.O_CREAT, 0o644)

    def write(self, text):
        os.write(self.fd, text.encode())

    def fd_ino(self):
        st = os.fstat(self.fd)
        return st.st_dev, st.st_ino, st.st_size

    def close(self):
        os.close(self.fd)


class LoggingWriter:
    """logging.FileHandler or logging.handlers.WatchedFileHandler."""

    def __init__(self, path, handler_cls):
        self.logger = logging.getLogger("rotation-fixture-%d" % id(self))
        self.logger.setLevel(logging.INFO)
        self.logger.propagate = False
        self.handler = handler_cls(path, mode="a", encoding="utf-8", delay=False)
        self.handler.setFormatter(logging.Formatter("%(message)s"))
        self.logger.addHandler(self.handler)
        self.handler.stream.flush()

    def write(self, text):
        self.logger.info(text.rstrip("\n"))
        self.handler.flush()

    def fd_ino(self):
        st = os.fstat(self.handler.stream.fileno())
        return st.st_dev, st.st_ino, st.st_size

    def close(self):
        self.handler.close()
        self.logger.removeHandler(self.handler)


def make_writer(mode, path):
    if mode in ("R", "C", "N"):
        return RawAppendWriter(path)
    if mode == "CA":
        return RawTrackedWriter(path)
    if mode == "F":
        return LoggingWriter(path, logging.FileHandler)
    if mode == "W":
        return LoggingWriter(path, logging.handlers.WatchedFileHandler)
    raise ValueError(mode)


def read_seqs(path):
    """Return (seq list, raw bytes, count of non-JSON fragments)."""
    try:
        raw = Path(path).read_bytes()
    except FileNotFoundError:
        return [], b"", 0
    seqs = []
    bad = 0
    for chunk in raw.split(b"\n"):
        if not chunk.strip(b"\x00"):
            continue
        try:
            seqs.append(json.loads(chunk)["seq"])
        except Exception:
            bad += 1
    return seqs, raw, bad


def stat_info(path):
    try:
        st = os.stat(path)
        return {"exists": True, "dev": st.st_dev, "ino": st.st_ino,
                "size": st.st_size, "blocks": st.st_blocks}
    except FileNotFoundError:
        return {"exists": False, "dev": None, "ino": None, "size": 0, "blocks": 0}


def run_trial(mode, trial_no, root):
    tdir = root / ("trial-%s-%02d" % (mode, trial_no))
    if tdir.exists():
        shutil.rmtree(tdir)
    tdir.mkdir(parents=True)
    path = str(tdir / "agent.log")
    rotated_path = path + ".1"

    writer = make_writer(mode, path)
    state = {"written": 0, "first_ts": None, "last_ts": None}
    lock = threading.Lock()
    stop = threading.Event()

    def writer_thread():
        seq = 0
        while not stop.is_set():
            seq += 1
            text = make_line(seq)
            now = time.time()
            writer.write(text)
            with lock:
                state["written"] = seq
                if state["first_ts"] is None:
                    state["first_ts"] = now
                state["last_ts"] = now
            time.sleep(EMIT_INTERVAL_S)

    th = threading.Thread(target=writer_thread, daemon=True)
    th.start()

    def wait_for(target, timeout=20.0):
        deadline = time.time() + timeout
        while time.time() < deadline:
            with lock:
                if state["written"] >= target:
                    return True
            time.sleep(0.001)
        return False

    row = {"mode": mode, "trial": trial_no}
    try:
        if not wait_for(LINES_BEFORE):
            raise RuntimeError("writer did not reach %d lines" % LINES_BEFORE)
        t_rot = time.time()
        dev_ino_size = writer.fd_ino()
        row["fd_dev_at_rotation"], row["fd_ino_at_rotation"], row["fd_size_at_rotation"] = (
            dev_ino_size[0], dev_ino_size[1], dev_ino_size[2])
        size_at_rotation = dev_ino_size[2]
        with lock:
            written_at_rotation = state["written"]

        if mode in ("R", "F", "W"):
            os.rename(path, rotated_path)
            Path(path).touch()          # logrotate "create" mode: new empty file
        elif mode in ("C", "CA"):
            shutil.copyfile(path, rotated_path)
            with lock:
                written_after_copy = state["written"]
            time.sleep(COPY_TRUNCATE_GAP_S)
            with lock:
                written_before_truncate = state["written"]
            os.truncate(path, 0)
            row["gap_lines_written"] = written_before_truncate - written_after_copy
            row["lines_written_before_truncate"] = written_before_truncate
        else:  # N: control, no rotation
            pass

        if not wait_for(written_at_rotation + LINES_AFTER):
            raise RuntimeError("writer did not reach the post-rotation target")
        stop.set()
        th.join(timeout=5)
        time.sleep(0.05)
        dev_end, ino_end, size_end = writer.fd_ino()
        row["fd_dev_end"] = dev_end
        row["fd_ino_end"] = ino_end
        with lock:
            total_written = state["written"]
            first_ts = state["first_ts"]
            last_ts = state["last_ts"]
        row["fd_same_inode_before_after"] = (row["fd_ino_at_rotation"] == ino_end)
        row["total_lines_written"] = total_written
        row["lines_written_before_rotation"] = written_at_rotation
        row["pre_rotation_bytes"] = size_at_rotation
        if first_ts and last_ts and last_ts > first_ts:
            row["writer_lines_per_sec"] = round((total_written - 1) / (last_ts - first_ts), 1)
        row["rotation_epoch"] = round(t_rot, 6)
    except Exception as exc:  # keep the row, mark it
        row["error"] = "%s: %s" % (type(exc).__name__, exc)
        row["error_trace"] = traceback.format_exc(limit=3)
        stop.set()
        th.join(timeout=5)
    finally:
        try:
            writer.close()
        except Exception:
            pass

    path_seqs, path_raw, path_bad = read_seqs(path)
    rot_seqs, rot_raw, rot_bad = read_seqs(rotated_path)
    total_written = row.get("total_lines_written", 0)
    expected = set(range(1, total_written + 1))
    found = set(path_seqs) | set(rot_seqs)
    missing = sorted(expected - found)
    dup = sorted({s for s in path_seqs + rot_seqs if (path_seqs + rot_seqs).count(s) > 1})

    row.update({
        "lines_at_path": len(path_seqs),
        "lines_in_rotated_file": len(rot_seqs),
        "bad_fragments_at_path": path_bad,
        "bad_fragments_in_rotated": rot_bad,
        "missing_count": len(missing),
        "missing_first": missing[:5],
        "missing_last": missing[-5:] if missing else [],
        "duplicate_count": len(dup),
        "post_rotation_lines_at_path": len([s for s in path_seqs
                                            if s > row.get("lines_written_before_rotation", 0)]),
        "post_rotation_lines_in_rotated": len([s for s in rot_seqs
                                               if s > row.get("lines_written_before_rotation", 0)]),
        "lines_at_path_before_rotation": len([s for s in path_seqs
                                              if s <= row.get("lines_written_before_rotation", 0)]),
        "lines_in_rotated_before_rotation": len([s for s in rot_seqs
                                                 if s <= row.get("lines_written_before_rotation", 0)]),
        "nul_bytes_at_path": path_raw.count(b"\x00"),
        "nul_bytes_in_rotated": rot_raw.count(b"\x00"),
        "bytes_at_path": len(path_raw),
        "bytes_in_rotated": len(rot_raw),
    })
    pst = stat_info(path)
    rst = stat_info(rotated_path)
    row["path_stat"] = pst
    row["rotated_stat"] = rst
    row["path_inode_matches_fd_end"] = (pst["ino"] == row.get("fd_ino_end"))
    row["rotated_inode_matches_fd_end"] = (rst["ino"] == row.get("fd_ino_end"))
    row["total_bytes_on_disk"] = pst["size"] + rst["size"]
    row["total_blocks_512"] = pst["blocks"] + rst["blocks"]
    try:
        shutil.rmtree(tdir)
    except Exception:
        pass
    return row


def summarise(rows):
    out = {}
    for mode in MODES:
        mrows = [r for r in rows if r["mode"] == mode and "error" not in r]
        if not mrows:
            out[mode] = {"trials": 0}
            continue
        def rng(key):
            vals = [r[key] for r in mrows if key in r]
            return {"min": min(vals), "max": max(vals)} if vals else None
        out[mode] = {
            "trials": len(mrows),
            "lines_at_path": rng("lines_at_path"),
            "lines_in_rotated_file": rng("lines_in_rotated_file"),
            "post_rotation_lines_at_path": rng("post_rotation_lines_at_path"),
            "post_rotation_lines_in_rotated": rng("post_rotation_lines_in_rotated"),
            "missing_count": rng("missing_count"),
            "duplicate_count": rng("duplicate_count"),
            "nul_bytes_at_path": rng("nul_bytes_at_path"),
            "path_inode_matches_fd_end_true": sum(1 for r in mrows if r["path_inode_matches_fd_end"]),
            "fd_same_inode_before_after_true": sum(1 for r in mrows if r["fd_same_inode_before_after"]),
            "trails_with_missing": sum(1 for r in mrows if r["missing_count"] > 0),
            "writer_lines_per_sec": rng("writer_lines_per_sec"),
            "mean_total_bytes": round(sum(r["total_bytes_on_disk"] for r in mrows) / len(mrows), 1),
            "mean_lines_at_path": round(sum(r["lines_at_path"] for r in mrows) / len(mrows), 1),
            "mean_missing": round(sum(r["missing_count"] for r in mrows) / len(mrows), 1),
        }
    return out


def main():
    root = Path(sys.argv[1] if len(sys.argv) > 1 else os.environ.get("TMPDIR", "/tmp")) / "rotation-fixture"
    root.mkdir(parents=True, exist_ok=True)
    meta = {
        "host": socket.gethostname(),
        "kernel": platform.release(),
        "python": sys.version.split()[0],
        "python_build": platform.python_version(),
        "machine": platform.machine(),
        "fs": None,
        "root": str(root),
        "started_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "params": {
            "trials_per_mode": TRIALS_PER_MODE,
            "lines_before_rotation": LINES_BEFORE,
            "lines_after_rotation": LINES_AFTER,
            "emit_interval_s": EMIT_INTERVAL_S,
            "copy_truncate_gap_s": COPY_TRUNCATE_GAP_S,
        },
    }
    try:
        meta["fs"] = os.popen("stat -f -c %T %s" % root).read().strip()
    except Exception:
        pass
    rows = []
    t0 = time.time()
    for mode in MODES:
        for trial in range(1, TRIALS_PER_MODE + 1):
            rows.append(run_trial(mode, trial, root))
    meta["elapsed_s"] = round(time.time() - t0, 2)
    result = {"meta": meta, "trials": rows, "summary": summarise(rows)}
    out_json = Path(os.environ.get("TMPDIR", "/tmp")) / "rotation-results.json"
    out_json.write_text(json.dumps(result, indent=2))
    keys = ["mode", "trial", "lines_at_path", "lines_in_rotated_file", "post_rotation_lines_at_path",
            "post_rotation_lines_in_rotated", "missing_count", "duplicate_count", "gap_lines_written",
            "nul_bytes_at_path", "bytes_at_path", "bytes_in_rotated", "total_bytes_on_disk",
            "pre_rotation_bytes", "writer_lines_per_sec", "path_inode_matches_fd_end",
            "fd_same_inode_before_after", "total_lines_written"]
    csv_lines = [",".join(keys)]
    for r in rows:
        csv_lines.append(",".join(str(r.get(k, "")) for k in keys))
    (Path(os.environ.get("TMPDIR", "/tmp")) / "rotation-trials.csv").write_text("\n".join(csv_lines) + "\n")
    print(json.dumps({"meta": meta, "summary": result["summary"]}, indent=2))
    errors = [r for r in rows if "error" in r]
    if errors:
        print("ERRORS:", json.dumps(errors[:3], indent=2))


if __name__ == "__main__":
    main()
