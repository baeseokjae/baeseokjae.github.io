import json, os, sys, time, datetime

ROOT = os.environ["PROBE_ROOT"]
EV = os.path.join(ROOT, "events.jsonl")


def ev(d):
    d["ts"] = time.time()
    d["iso"] = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="milliseconds")
    d["pid"] = os.getpid()
    with open(EV, "a") as f:
        f.write(json.dumps(d) + "\n")
        f.flush()
        os.fsync(f.fileno())


state = os.environ.get("STATE", "sha-v1")
shape = os.environ.get("SHAPE", "direct")
arts = os.path.join(ROOT, "artifacts")
os.makedirs(arts, exist_ok=True)
ev({"event": "start", "state": state, "shape": shape})
time.sleep(float(os.environ.get("JOB_SECONDS", "2.5")))
# Each execution opens its own PR-shaped artifact: branch name derived from state + pid,
# which is what a real agent would do (new branch, new PR, same upgrade).
path = os.path.join(arts, "pr-%s-%d.json" % (state, os.getpid()))
with open(path, "w") as f:
    json.dump({"state": state, "pid": os.getpid(), "branch": "auto/%s-%d" % (state, os.getpid())}, f)
ev({"event": "end", "state": state, "artifact": os.path.basename(path)})
