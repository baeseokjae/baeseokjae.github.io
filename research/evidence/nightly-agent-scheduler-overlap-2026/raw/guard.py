import json, os, subprocess, sys, time

ROOT = os.environ["PROBE_ROOT"]
shape = sys.argv[1]
state = os.environ.get("STATE", "sha-v1")
locks = os.path.join(ROOT, "locks")
os.makedirs(locks, exist_ok=True)
JOB = os.path.join(os.environ.get("PROBE_SCRIPTS", ROOT), "job.py")
PY = sys.executable
TTL = float(os.environ.get("TTL_SECONDS", "2.0"))


def note(outcome, reason=""):
    rec = {"shape": shape, "outcome": outcome, "reason": reason,
           "ts": time.time(), "iso": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime()),
           "pid": os.getpid()}
    with open(os.path.join(ROOT, "probe.log"), "a") as f:
        f.write(json.dumps(rec) + "\n")


def run():
    env = dict(os.environ)
    env["SHAPE"] = shape
    r = subprocess.run([PY, JOB], env=env)
    note("ran", "rc=%d" % r.returncode)
    return 0 if r.returncode == 0 else r.returncode


def skip(reason):
    note("skip", reason)
    sys.exit(3)


if shape == "none":
    sys.exit(run())

elif shape in ("flock_nb", "flock_wait", "queue_burst"):
    lf = os.path.join(locks, "nightly.lock")
    flag = "-n" if shape == "flock_nb" else ""
    cmd = ["flock"] + ([flag] if flag else []) + ["-E", "75", lf, "-c", "'%s' '%s'" % (PY, JOB)]
    # flock -c needs a shell string; pass it directly without extra quotes
    cmd = ["flock"] + ([flag] if flag else []) + ["-E", "75", lf, "-c", "%s %s" % (PY, JOB)]
    env = dict(os.environ)
    env["SHAPE"] = shape
    r = subprocess.run(cmd, env=env)
    if r.returncode == 75:
        skip("flock held")
    note("ran", "rc=%d" % r.returncode)
    sys.exit(r.returncode)

elif shape == "pidfile":
    pf = os.path.join(locks, "nightly.pid")
    if os.path.exists(pf):
        try:
            pid = int(open(pf).read().strip())
            os.kill(pid, 0)
            skip("pid %d alive" % pid)
        except (ProcessLookupError, ValueError):
            pass
    with open(pf, "w") as f:
        f.write(str(os.getpid()))
    try:
        rc = run()
    finally:
        try:
            os.unlink(pf)
        except OSError:
            pass
    sys.exit(rc)

elif shape == "mkdir_sticky":
    ld = os.path.join(locks, "nightly.d")
    try:
        os.mkdir(ld)
    except FileExistsError:
        skip("lock dir exists")
    try:
        rc = run()
    finally:
        try:
            os.rmdir(ld)
        except OSError:
            pass
    sys.exit(rc)

elif shape == "mkdir_ttl":
    ld = os.path.join(locks, "nightly.d")
    if os.path.isdir(ld):
        age = time.time() - os.stat(ld).st_mtime
        if age < TTL:
            skip("lock dir exists (age %.2fs < ttl)" % age)
        os.rmdir(ld)  # stale: take it over
    os.mkdir(ld)
    try:
        rc = run()
    finally:
        try:
            os.rmdir(ld)
        except OSError:
            pass
    sys.exit(rc)

elif shape == "keyed":
    # Constructive control: one marker per target state, O_EXCL, removed only on failure.
    marker = os.path.join(locks, "done-%s.marker" % state)
    try:
        fd = os.open(marker, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        os.close(fd)
    except FileExistsError:
        skip("already done for state %s" % state)
    rc = run()
    if rc != 0:
        try:
            os.unlink(marker)
        except OSError:
            pass
    sys.exit(rc)

else:
    sys.exit(90)
