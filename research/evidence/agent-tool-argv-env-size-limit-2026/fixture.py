#!/usr/bin/env python3
"""Measure execve's per-string and total payload ceilings for argv and envp.

Stdlib only, no model, no network. Every arm records what the kernel did (or
which exception the caller saw) and what the child actually received.

Arms
  A  one argument of increasing length
  B  the same payload as a single environment value
  C  many 4 KiB arguments until the whole block is refused
  D  four wrapper shapes at the failing size
  E  a wrapper that truncates the prompt itself before exec
"""
import hashlib
import json
import os
import platform
import resource
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
CHILD = os.path.join(HERE, "child.py")
PY = sys.executable
OUT = os.path.join(HERE, "results.jsonl")
LOG = os.path.join(HERE, "run.log")

rows = []


def emit(record):
    rows.append(record)
    with open(OUT, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, sort_keys=True) + "\n")


def note(message):
    line = "%s %s" % (time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), message)
    print(line, flush=True)
    with open(LOG, "a", encoding="utf-8") as handle:
        handle.write(line + "\n")


def payload(length):
    """Deterministic ASCII filler, exactly `length` bytes."""
    unit = b"abcdefghijklmnopqrstuvwxyz0123456789"
    body = (unit * (length // len(unit) + 1))[:length]
    return body.decode("ascii")


def classify(exc):
    if isinstance(exc, OSError) and exc.errno is not None:
        return {"exception": type(exc).__name__, "errno": exc.errno, "strerror": exc.strerror,
                "message": str(exc)[:200]}
    return {"exception": type(exc).__name__, "errno": None, "strerror": None,
            "message": str(exc)[:200]}


def run_argv(length, arm):
    """Arm A: single argument carrying the payload."""
    started = time.time()
    try:
        done = subprocess.run([PY, CHILD, payload(length), "argv"],
                              capture_output=True, timeout=60)
        child = json.loads(done.stdout.decode().strip() or "{}")
        emit({"arm": arm, "transport": "argv", "declared_bytes": length,
              "exec": "ok", "exit_status": done.returncode,
              "child_received_bytes": child.get("received_bytes"),
              "child_sha12": child.get("sha256_12"),
              "stderr": done.stderr.decode("utf-8", "replace")[:200],
              "elapsed_ms": round((time.time() - started) * 1000, 1)})
        return True
    except Exception as exc:  # noqa: BLE001 - the exception is the measurement
        emit({"arm": arm, "transport": "argv", "declared_bytes": length,
              "exec": "failed", **classify(exc),
              "elapsed_ms": round((time.time() - started) * 1000, 1)})
        return False
    except BaseException:
        raise


def run_env(length, arm):
    """Arm B: same payload as a single environment value."""
    started = time.time()
    env = {"PATH": "/usr/bin:/bin", "ROCKB_PAYLOAD": payload(length)}
    try:
        done = subprocess.run([PY, CHILD, "x", "env"], capture_output=True,
                              env=env, timeout=60)
        child = json.loads(done.stdout.decode().strip() or "{}")
        emit({"arm": arm, "transport": "envp", "declared_bytes": length,
              "exec": "ok", "exit_status": done.returncode,
              "child_received_bytes": child.get("received_bytes"),
              "child_sha12": child.get("sha256_12"),
              "stderr": done.stderr.decode("utf-8", "replace")[:200],
              "elapsed_ms": round((time.time() - started) * 1000, 1)})
        return True
    except Exception as exc:  # noqa: BLE001
        emit({"arm": arm, "transport": "envp", "declared_bytes": length,
              "exec": "failed", **classify(exc),
              "elapsed_ms": round((time.time() - started) * 1000, 1)})
        return False


def run_total(chunk_bytes, count, arm):
    """Arm C: `count` arguments of `chunk_bytes` each."""
    started = time.time()
    args = [PY, CHILD, "x", "argv"] + [payload(chunk_bytes)] * count
    total = chunk_bytes * count
    try:
        done = subprocess.run(args, capture_output=True, timeout=120)
        emit({"arm": arm, "transport": "argv-many", "chunk_bytes": chunk_bytes,
              "arg_count": count, "declared_total_bytes": total,
              "exec": "ok", "exit_status": done.returncode,
              "elapsed_ms": round((time.time() - started) * 1000, 1)})
        return True
    except Exception as exc:  # noqa: BLE001
        emit({"arm": arm, "transport": "argv-many", "chunk_bytes": chunk_bytes,
              "arg_count": count, "declared_total_bytes": total,
              "exec": "failed", **classify(exc),
              "elapsed_ms": round((time.time() - started) * 1000, 1)})
        return False


def main():
    for path in (OUT, LOG):
        if os.path.exists(path):
            os.remove(path)

    note("host: %s %s %s" % (platform.platform(), platform.machine(), platform.release()))
    stack = resource.getrlimit(resource.RLIMIT_STACK)
    page = os.sysconf("SC_PAGESIZE")
    env = {
        "captured_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "platform": platform.platform(),
        "kernel_release": platform.release(),
        "machine": platform.machine(),
        "python": platform.python_version(),
        "python_executable": PY,
        "sc_pagesize": page,
        "max_arg_strlen_expected": 32 * page,
        "rlimit_stack": {"soft": stack[0], "hard": stack[1]},
        "arg_max_getconf": int(os.popen("getconf ARG_MAX").read().strip()),
        "shell_sh": os.path.realpath("/bin/sh"),
    }
    with open(os.path.join(HERE, "environment.json"), "w", encoding="utf-8") as handle:
        json.dump(env, handle, indent=1, sort_keys=True)
    note("environment: page=%d max_arg_strlen=%d rlimit_stack_soft=%s arg_max=%d"
         % (page, 32 * page, stack[0], env["arg_max_getconf"]))

    # ---- Arms A and B: one string of increasing length -------------------
    steps = [1, 2, 4, 8, 16, 32, 64, 96, 112, 120, 124, 128, 132, 144, 192, 256]
    for kib in steps:
        length = kib * 1024
        run_argv(length, "A")
        run_env(length, "B")

    # ---- Arm C: many 4 KiB arguments ------------------------------------
    chunk = 4096
    probes = [64, 128, 256, 384, 448, 496, 500, 504, 508, 512, 520, 560, 640, 768]
    last_ok, first_fail = None, None
    for count in probes:
        ok = run_total(chunk, count, "C")
        if ok:
            last_ok = count
        else:
            first_fail = count
            break
    note("arm C coarse: last_ok_args=%s first_fail_args=%s chunk=%d"
         % (last_ok, first_fail, chunk))
    if last_ok is not None and first_fail is not None and first_fail - last_ok > 1:
        low, high = last_ok, first_fail
        while high - low > 1:
            mid = (low + high) // 2
            if run_total(chunk, mid, "C-bisect"):
                low = mid
            else:
                high = mid
        note("arm C bisect: largest accepted arg count=%d total=%d bytes"
             % (low, low * chunk))

    # ---- Arms D and E: wrapper shapes at a size above the per-string cap --
    over = 160 * 1024  # comfortably past the 128 KiB per-string ceiling
    big = payload(over)
    shapes = []

    started = time.time()
    try:
        done = subprocess.run([PY, CHILD, big, "argv"], capture_output=True, timeout=60)
        shapes.append({"shape": "list_argv", "exec": "ok", "exit_status": done.returncode,
                       "child_received_bytes": json.loads(done.stdout.decode() or "{}").get("received_bytes"),
                       "stderr": done.stderr.decode("utf-8", "replace")[:200]})
    except Exception as exc:  # noqa: BLE001
        shapes.append({"shape": "list_argv", "exec": "failed", **classify(exc)})

    command = "%s %s %s argv" % (PY, CHILD, big)  # prompt interpolated into the shell line
    try:
        done = subprocess.run(command, shell=True, capture_output=True, timeout=60)
        shapes.append({"shape": "shell_true_interpolated", "exec": "ok",
                       "exit_status": done.returncode,
                       "child_received_bytes": None,
                       "stderr": done.stderr.decode("utf-8", "replace")[:300]})
    except Exception as exc:  # noqa: BLE001
        shapes.append({"shape": "shell_true_interpolated", "exec": "failed", **classify(exc)})

    try:
        done = subprocess.run([PY, CHILD, "stdin", "stdin"], input=big.encode(),
                              capture_output=True, timeout=60)
        shapes.append({"shape": "stdin", "exec": "ok", "exit_status": done.returncode,
                       "child_received_bytes": json.loads(done.stdout.decode() or "{}").get("received_bytes"),
                       "stderr": done.stderr.decode("utf-8", "replace")[:200]})
    except Exception as exc:  # noqa: BLE001
        shapes.append({"shape": "stdin", "exec": "failed", **classify(exc)})

    temp_path = os.path.join(tempfile.mkdtemp(dir=HERE), "prompt.txt")
    with open(temp_path, "w", encoding="ascii") as handle:
        handle.write(big)
    try:
        done = subprocess.run([PY, CHILD, temp_path, "file"], capture_output=True, timeout=60)
        shapes.append({"shape": "temp_file", "exec": "ok", "exit_status": done.returncode,
                       "child_received_bytes": json.loads(done.stdout.decode() or "{}").get("received_bytes"),
                       "stderr": done.stderr.decode("utf-8", "replace")[:200]})
    except Exception as exc:  # noqa: BLE001
        shapes.append({"shape": "temp_file", "exec": "failed", **classify(exc)})

    emit({"arm": "D", "transport": "wrapper-shapes", "declared_bytes": over,
          "shapes": shapes, "elapsed_ms": round((time.time() - started) * 1000, 1)})
    for shape in shapes:
        note("arm D %-28s exec=%-6s received=%s"
             % (shape["shape"], shape["exec"], shape.get("child_received_bytes")))

    # ---- Arm E: the wrapper caps the argument itself ---------------------
    cap = 4 * 1024
    intent = payload(over)
    truncated = intent[:cap]
    try:
        done = subprocess.run([PY, CHILD, truncated, "argv"], capture_output=True, timeout=60)
        child = json.loads(done.stdout.decode() or "{}")
        emit({"arm": "E", "transport": "self-truncating-wrapper",
              "declared_bytes": len(intent), "sent_bytes": len(truncated),
              "exec": "ok", "exit_status": done.returncode,
              "child_received_bytes": child.get("received_bytes"),
              "lost_bytes": len(intent) - child.get("received_bytes", 0),
              "stderr": done.stderr.decode("utf-8", "replace")[:200],
              "sha256_declared": hashlib.sha256(intent.encode()).hexdigest()[:12],
              "sha256_sent": hashlib.sha256(truncated.encode()).hexdigest()[:12]})
        note("arm E exec=ok declared=%d sent=%d lost=%d (no error surfaced)"
             % (len(intent), len(truncated), len(intent) - child.get("received_bytes", 0)))
    except Exception as exc:  # noqa: BLE001
        emit({"arm": "E", "transport": "self-truncating-wrapper", "exec": "failed", **classify(exc)})

    note("done: %d rows" % len(rows))


if __name__ == "__main__":
    main()
