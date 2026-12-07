import json, os, shutil, subprocess, sys, tempfile, time

BASE = os.environ.get("PROBE_ROOT") or tempfile.mkdtemp(prefix="nightly-probe-")
SCRIPTS = os.environ.get("PROBE_SCRIPTS") or BASE
PY = sys.executable
G = os.path.join(SCRIPTS, "guard.py")
TICK = float(os.environ.get("TICK_SECONDS", "0.8"))
SHAPES = ["none", "flock_nb", "flock_wait", "pidfile", "mkdir_sticky", "mkdir_ttl"]


def root_for(name):
    r = os.path.join(BASE, "shapes", name)
    shutil.rmtree(r, ignore_errors=True)
    os.makedirs(r)
    return r


def tick(shape, root, state="sha-v1", ttl="1.6"):
    env = dict(os.environ)
    env["PROBE_ROOT"] = root
    env["STATE"] = state
    env["TTL_SECONDS"] = ttl
    env["JOB_SECONDS"] = os.environ.get("JOB_SECONDS", "2.0")
    return subprocess.Popen([PY, G, shape], env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def series(shape, root, n=6, state="sha-v1", delay=TICK):
    ps = []
    for _ in range(n):
        ps.append(tick(shape, root, state))
        time.sleep(delay)
    for p in ps:
        p.wait()


def summarize(root):
    ev = []
    p = os.path.join(root, "events.jsonl")
    if os.path.exists(p):
        for line in open(p):
            line = line.strip()
            if line:
                ev.append(json.loads(line))
    starts = [e for e in ev if e["event"] == "start"]
    ends = [e for e in ev if e["event"] == "end"]
    pts = [(e["ts"], 1) for e in starts] + [(e["ts"], -1) for e in ends]
    pts.sort()
    cur = mx = 0
    for _, d in pts:
        cur += d
        mx = max(mx, cur)
    arts = 0
    ad = os.path.join(root, "artifacts")
    if os.path.isdir(ad):
        arts = len(os.listdir(ad))
    skips = []
    lp = os.path.join(root, "probe.log")
    ran = 0
    if os.path.exists(lp):
        for line in open(lp):
            r = json.loads(line)
            if r["outcome"] == "skip":
                skips.append(r["reason"])
            else:
                ran += 1
    return {"executions": len(starts), "executions_completed": len(ends),
            "max_concurrent": mx, "pr_artifacts": arts, "skipped": len(skips),
            "skip_reasons": skips, "guard_ticks_that_ran": ran}


def tick_outcomes(root):
    out = []
    lp = os.path.join(root, "probe.log")
    if os.path.exists(lp):
        for line in open(lp):
            r = json.loads(line)
            out.append(r["outcome"] if r["outcome"] != "skip" else "skipped:" + r["reason"])
    return out


result = {"protocol": {"tick_seconds": TICK, "job_seconds": os.environ.get("JOB_SECONDS", "2.0"),
                       "ttl_seconds": 1.6, "ticks": 6},
          "started_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
          "matrix": {}, "crash": {}, "pid_reuse": {}, "queue_burst": {}, "state_keyed": {}}

for s in SHAPES:
    r = root_for(s)
    series(s, r)
    result["matrix"][s] = summarize(r)

# queued burst: five ticks 0.2s apart -- a catch-up queue that serialises but does not dedupe
r = root_for("queue_burst")
series("flock_wait", r, n=5, delay=0.2)
result["queue_burst"] = summarize(r)

# SIGKILL the guard 0.6s into a run; then three more ticks
for s in ("pidfile", "mkdir_sticky"):
    r = root_for("crash_" + s)
    p = tick(s, r)
    time.sleep(0.6)
    p.kill()  # SIGKILL the scheduler-side wrapper
    p.wait()
    time.sleep(2.2)  # let the orphaned job finish
    leftover = sorted(os.listdir(os.path.join(r, "locks"))) if os.path.isdir(os.path.join(r, "locks")) else []
    series(s, r, n=3)
    result["crash"][s] = {"lock_files_left": leftover,
                          "ticks_after_kill": tick_outcomes(r),
                          "executions_total": summarize(r)["executions"]}

# PID reuse: stale PID file pointing at an unrelated live process
r = root_for("pid_reuse")
os.makedirs(os.path.join(r, "locks"), exist_ok=True)
decoy = subprocess.Popen(["sleep", "30"])
with open(os.path.join(r, "locks", "nightly.pid"), "w") as f:
    f.write(str(decoy.pid))
series("pidfile", r, n=1)
result["pid_reuse"] = {"decoy_pid": decoy.pid, "tick_outcomes": tick_outcomes(r),
                       "executions": summarize(r)["executions"]}
decoy.kill()

# state-keyed control
r = root_for("keyed_static")
series("keyed", r, n=6, state="sha-v1")
result["state_keyed"]["static_state"] = summarize(r)

r = root_for("keyed_changed")
ps = []
for i in range(6):
    ps.append(tick("keyed", r, "sha-v1" if i < 3 else "sha-v2"))
    time.sleep(TICK)
for p in ps:
    p.wait()
result["state_keyed"]["state_changed_midway"] = summarize(r)

# DST: same local wall clock, two distinct UTC instants
import datetime
import zoneinfo
tz = zoneinfo.ZoneInfo("America/New_York")
a = datetime.datetime(2026, 11, 1, 1, 30, tzinfo=tz, fold=0)
b = datetime.datetime(2026, 11, 1, 1, 30, tzinfo=tz, fold=1)
result["dst"] = {"local": "2026-11-01 01:30 America/New_York",
                 "utc_instants": [a.astimezone(datetime.timezone.utc).isoformat(),
                                  b.astimezone(datetime.timezone.utc).isoformat()],
                 "distinct": a.astimezone(datetime.timezone.utc) != b.astimezone(datetime.timezone.utc)}

result["finished_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

with open(os.path.join(BASE, "probe_result.json"), "w") as f:
    json.dump(result, f, indent=1)

with open(os.path.join(BASE, "matrix.csv"), "w") as f:
    f.write("shape,executions,pr_artifacts,max_concurrent,skipped,ticks\n")
    for k, v in list(result["matrix"].items()) + [("queue_burst", result["queue_burst"])]:
        f.write("%s,%d,%d,%d,%d,6\n" % (k, v["executions"], v["pr_artifacts"],
                                        v["max_concurrent"], v["skipped"]))
    for k, v in result["state_keyed"].items():
        f.write("keyed_%s,%d,%d,%d,%d,6\n" % (k, v["executions"], v["pr_artifacts"],
                                              v["max_concurrent"], v["skipped"]))

print(json.dumps(result, indent=1))
