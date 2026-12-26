import json
import subprocess
import sys
import time

ARMS = [
    "fork_lock_held_blocking",
    "fork_lock_held_nonblocking",
    "fork_logging_lock_held",
    "fork_busy_thread_no_lock",
    "fork_no_thread_control",
    "fork_lock_held_sqlite",
    "fork_lock_held_import",
    "spawn_lock_held_blocking",
    "forkserver_lock_held_blocking",
    "spawn_no_thread_control",
]
REPS = 5
OUT = sys.argv[1]
CELL = sys.argv[2]

rows = []
with open(OUT, "w") as fh:
    for arm in ARMS:
        for rep in range(1, REPS + 1):
            t0 = time.time()
            try:
                cp = subprocess.run(
                    [sys.executable, CELL, arm, str(rep), OUT + ".d"],
                    capture_output=True, text=True, timeout=25)
                line = [l for l in cp.stdout.splitlines() if l.startswith("{")]
                rec = json.loads(line[-1]) if line else {}
                rec.setdefault("outcome", "cell_error")
                rec["cell_exit"] = cp.returncode
                if not line:
                    rec["cell_stderr"] = (cp.stderr or "")[-300:]
            except subprocess.TimeoutExpired:
                rec = {"arm": arm, "rep": rep, "outcome": "runner_timeout"}
            rec["runner_wall_s"] = round(time.time() - t0, 3)
            rows.append(rec)
            fh.write(json.dumps(rec) + "\n")
            fh.flush()
            print(arm, rep, rec.get("outcome"), rec.get("child_reported"),
                  rec.get("runner_wall_s"), flush=True)
print("TOTAL", len(rows))
