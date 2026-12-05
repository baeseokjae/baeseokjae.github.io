import json, os, subprocess, sys, tempfile, time

# Each step writes its own declared artifact only if it actually runs to completion,
# so "reported success" and "artifact exists" can be compared cell by cell.
STEPS = {
    "lint":    ("python3 -c \"open('lint.ok','w').write('ok');print('lint ok')\"", "lint.ok"),
    "build":   ("bash fail.sh", "dist/app.tar"),
    "unit":    ("python3 -c \"import os;os.makedirs('reports',exist_ok=True);open('reports/unit.xml','w').write('12 passed');print('12 passed')\"", "reports/unit.xml"),
    "migrate": ("python3 -c \"import os;os.makedirs('db',exist_ok=True);open('db/schema.lock','w').write('v1');print('migrations applied')\"", "db/schema.lock"),
    "package": ("python3 -c \"import os;os.makedirs('dist',exist_ok=True);open('dist/app.tar','w').write('pkg');print('packaged')\"", "dist/app.tar"),
}
ORDER = ["lint", "build", "unit", "migrate", "package"]
FAIL_SCRIPT = "#!/usr/bin/env bash\nprintf 'Traceback: build failed\\n' >&2\nexit 3\n"

SHAPES = {
    "bare":     lambda c, log: c,
    "piped_tee": lambda c, log: c + " 2>&1 | tee " + log,
    "pipefail": lambda c, log: "set -o pipefail; " + c + " 2>&1 | tee " + log,
}

root = tempfile.mkdtemp(dir=".")
results = {}
for shape, wrap in SHAPES.items():
    wd = tempfile.mkdtemp(dir=root)
    open(os.path.join(wd, "fail.sh"), "w").write(FAIL_SCRIPT)
    records = []
    for name in ORDER:
        cmd, art = STEPS[name]
        log = os.path.join(wd, name + ".log")
        p = subprocess.run(["bash", "-c", wrap(cmd, log)], cwd=wd,
                           capture_output=True, text=True, timeout=120)
        records.append({
            "step": name, "declared_artifact": art,
            "reported_returncode": p.returncode,
            "reported_success": p.returncode == 0,
            "artifact_exists": os.path.exists(os.path.join(wd, art)),
            "failure_text_in_step_log": (os.path.exists(log) and
                                         "build failed" in open(log, errors="replace").read()),
        })
    results[shape] = {
        "steps": records,
        "steps_reported_successful": sum(1 for r in records if r["reported_success"]),
        "steps_with_artifact": sum(1 for r in records if r["artifact_exists"]),
        "failing_step_reported_success": next(r["reported_success"] for r in records if r["step"] == "build"),
        "downstream_steps_that_ran_without_build_artifact": [r["step"] for r in records
                                                            if r["step"] in ("unit", "migrate", "package")
                                                            and r["artifact_exists"]],
    }

out = {"run_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
       "bash": subprocess.run(["bash", "--version"], capture_output=True, text=True).stdout.splitlines()[0],
       "plan": ORDER, "failing_step": "build (step 2, exits 3)",
       "shapes": results}
json.dump(out, open("plan_runner_result.json", "w"), indent=1)
print(json.dumps({k: {"reported_successful": v["steps_reported_successful"],
                      "steps_with_artifact": v["steps_with_artifact"],
                      "build_reported_success": v["failing_step_reported_success"],
                      "downstream_ran_without_build_artifact": v["downstream_steps_that_ran_without_build_artifact"],
                      "detail": [(r["step"], r["reported_returncode"], r["artifact_exists"]) for r in v["steps"]]}
                  for k, v in results.items()}, indent=1))
