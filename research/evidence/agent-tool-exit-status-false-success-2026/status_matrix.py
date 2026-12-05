import json, os, subprocess, sys, tempfile, time

# The command under test lives in a file on purpose: inline quoting of a failing
# one-liner inside `bash -c '...'` mangles the shape and silently changes what is
# measured. A fixture script removes that confound and makes every shape comparable.
FAIL_SCRIPT = "#!/usr/bin/env bash\nprintf 'Traceback: build failed\\n' >&2\nexit 3\n"

SHAPES = [
    ("bare",                       "bash fail.sh"),
    ("redirect_all",               "bash fail.sh > log.txt 2>&1"),
    ("redirect_stdout_only",       "bash fail.sh > log.txt"),
    ("pipe_tee",                   "bash fail.sh 2>&1 | tee log.txt"),
    ("pipe_tail",                  "bash fail.sh 2>&1 | tail -5"),
    ("pipe_head",                  "bash fail.sh 2>&1 | head -1"),
    ("pipe_grepc",                 "bash fail.sh 2>&1 | grep -c Traceback"),
    ("background",                 "bash fail.sh &"),
    ("or_true",                    "bash fail.sh || true"),
    ("semicolon_echo",             "bash fail.sh; echo done"),
    ("set_e_pipe",                 "set -e; bash fail.sh 2>&1 | tee log.txt"),
    ("pipefail_pipe",              "set -o pipefail; bash fail.sh 2>&1 | tee log.txt"),
    ("timeout_wrap",               "timeout 30 bash -c 'bash fail.sh 2>&1 | tee log.txt'"),
    ("venv_prefix_pipe",           "VIRTUAL_ENV=/nonexistent PATH=/usr/bin:$PATH bash fail.sh 2>&1 | tee log.txt"),
    ("piped_in_pipefail_subshell", "bash -c 'set -o pipefail; bash fail.sh 2>&1 | tee log.txt'"),
]

root = tempfile.mkdtemp(dir=".")
rows = []
for name, cmd in SHAPES:
    d = tempfile.mkdtemp(dir=root)
    open(os.path.join(d, "fail.sh"), "w").write(FAIL_SCRIPT)
    c = cmd.replace("log.txt", os.path.join(d, "log.txt"))
    t0 = time.time()
    p = subprocess.run(["bash", "-c", c], cwd=d, capture_output=True, text=True, timeout=120)
    dt = time.time() - t0
    log = os.path.join(d, "log.txt")
    art = os.path.exists(log)
    txt = open(log, errors="replace").read() if art else p.stdout
    rows.append({
        "shape": name, "shell_command": cmd,
        "reported_returncode": p.returncode,
        "ok_rule_marks_success": p.returncode == 0,
        "declared_artifact_exists": art,
        "failure_text_recovered_bytes": len(txt.encode()),
        "failure_text_present_in_declared_output": "build failed" in txt,
        "elapsed_s": round(dt, 3),
    })

p = subprocess.run([sys.executable, "-c",
                    "import sys; print('Traceback: build failed'); sys.exit(3)"],
                   capture_output=True, text=True)
out_text = p.stdout + p.stderr
rows.append({
    "shape": "subprocess_no_shell", "shell_command": None,
    "reported_returncode": p.returncode,
    "ok_rule_marks_success": p.returncode == 0,
    "declared_artifact_exists": None,
    "failure_text_recovered_bytes": len(out_text.encode()),
    "failure_text_present_in_declared_output": "build failed" in out_text,
    "elapsed_s": None,
})

result = {
    "run_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    "bash": subprocess.run(["bash", "--version"], capture_output=True, text=True).stdout.splitlines()[0],
    "python": sys.version.split()[0], "platform": os.uname().machine,
    "command_under_test": "bash fail.sh  (fail.sh prints a traceback line then sys.exit(3))",
    "command_true_exit_status": 3,
    "rows": rows,
    "n_shapes": len(rows),
    "n_false_success": sum(1 for r in rows if r["ok_rule_marks_success"]),
}
json.dump(result, open("status_matrix_result.json", "w"), indent=1)
print(json.dumps({
    "run_at": result["run_at"], "bash": result["bash"],
    "n_false": result["n_false_success"], "n_total": result["n_shapes"],
    "false_success": [r["shape"] for r in rows if r["ok_rule_marks_success"]],
    "correct": [r["shape"] for r in rows if not r["ok_rule_marks_success"]],
    "false_success_sees_failure_text": [r["shape"] for r in rows
                                        if r["ok_rule_marks_success"]
                                        and r["failure_text_present_in_declared_output"]],
}, indent=1))
