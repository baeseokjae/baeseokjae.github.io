#!/usr/bin/env python3
"""Bounded probe: does a timestamp+size cache key miss a same-second same-size edit?

Matrices:
  A bytecode (timestamp pyc)   4 arms x 3 repeats
  B make                       4 arms x 3 repeats
  C restore (cp -p/rsync/tar/unzip) 5 arms x 3 repeats, two consumers
  D git contrast               3 repeats

Standard library only, no network, no model. All work inside $TMPDIR.
"""
import hashlib, json, os, shutil, struct, subprocess, sys, time

BASE = os.path.join(os.environ["TMPDIR"], "probe-work")
PY = sys.executable
OUT = {"env": {}, "A": [], "B": [], "C": [], "D": []}


def sh(cmd, cwd=None, env=None):
    e = dict(os.environ)
    e.pop("PYTHONPYCACHEPREFIX", None)
    e.pop("PYTHONDONTWRITEBYTECODE", None)
    e.pop("PYTHONSAFEPATH", None)  # this host sets it; it removes cwd from sys.path and breaks `import m`
    if env:
        e.update(env)
    p = subprocess.run(cmd, cwd=cwd, shell=isinstance(cmd, str), env=e,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    first = (p.stdout or "").strip().splitlines()
    return {"cmd": cmd if isinstance(cmd, str) else " ".join(cmd), "exit": p.returncode,
            "first_line": first[0] if first else "", "out": (p.stdout or "").strip()[:400]}


def sha(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def stat_rec(path):
    st = os.stat(path)
    return {"sha256": sha(path), "size": st.st_size,
            "mtime_s": int(st.st_mtime), "mtime_ns": st.st_mtime_ns}


def pyc_header(path):
    with open(path, "rb") as f:
        d = f.read(16)
    magic, flags = struct.unpack("<II", d[0:8])
    rec = {"magic": magic, "flags": flags}
    if flags & 1:
        rec["hash8"] = d[8:16].hex()
    else:
        m, s = struct.unpack("<II", d[8:16])
        rec["src_mtime_u32"] = m
        rec["src_size_u32"] = s
    return rec


def wait_fresh_second(lo=0.02, hi=0.30, max_wait=3.0):
    """Return after a second boundary has just passed, leaving room for 3 fast ops."""
    t0 = time.time()
    while time.time() - t0 < max_wait:
        f = time.time() % 1.0
        if lo <= f <= hi:
            return True
        time.sleep(0.01)
    return False


def run_child(d, var="VALUE"):
    r = sh([PY, "-c", "import m;print(m.%s)" % var], cwd=d)
    return r


def fresh(name):
    d = os.path.join(BASE, name)
    shutil.rmtree(d, ignore_errors=True)
    os.makedirs(d)
    return d


# ---------------- Matrix A: timestamp-keyed bytecode ----------------
def matrix_a():
    # A1: same-size edit inside the same second
    for rep in range(3):
        d = fresh("a1_%d" % rep)
        wait_fresh_second()
        src = os.path.join(d, "m.py")
        open(src, "w").write("VALUE = 1\n")
        r1 = run_child(d)
        pyc = os.path.join(d, "__pycache__", "m.cpython-%d%d.pyc" % sys.version_info[:2])
        before = stat_rec(pyc) if os.path.exists(pyc) else None
        hdr_before = pyc_header(pyc) if before else None
        ref = int(os.stat(src).st_mtime)
        open(src, "w").write("VALUE = 2\n")          # identical byte length
        s2 = os.stat(src)
        r2 = run_child(d)
        after = stat_rec(pyc) if os.path.exists(pyc) else None
        hdr_after = pyc_header(pyc) if after else None
        OUT["A"].append({"arm": "A1_same_second_same_size", "repeat": rep,
                         "source_before": {"sha256": hashlib.sha256(b"VALUE = 1\n").hexdigest(),
                                           "size": 10, "mtime_s": ref},
                         "source_after": {"sha256": hashlib.sha256(b"VALUE = 2\n").hexdigest(),
                                          "size": s2.st_size, "mtime_s": int(s2.st_mtime),
                                          "mtime_ns": s2.st_mtime_ns},
                         "same_second": int(s2.st_mtime) == ref,
                         "pyc_before": before, "pyc_header_before": hdr_before,
                         "pyc_after": after, "pyc_header_after": hdr_after,
                         "pyc_unchanged": bool(before and after and before["sha256"] == after["sha256"]),
                         "child_first": r1["first_line"], "child_second": r2["first_line"],
                         "child_exit": r2["exit"]})

    # A2: same-size edit after a >1 s gap
    for rep in range(3):
        d = fresh("a2_%d" % rep)
        src = os.path.join(d, "m.py")
        open(src, "w").write("VALUE = 1\n")
        r1 = run_child(d)
        pyc = os.path.join(d, "__pycache__", "m.cpython-%d%d.pyc" % sys.version_info[:2])
        before = stat_rec(pyc) if os.path.exists(pyc) else None
        time.sleep(1.10)
        open(src, "w").write("VALUE = 2\n")
        s2 = os.stat(src)
        r2 = run_child(d)
        after = stat_rec(pyc) if os.path.exists(pyc) else None
        OUT["A"].append({"arm": "A2_gap_gt_1s_same_size", "repeat": rep,
                         "source_after": {"size": s2.st_size, "mtime_s": int(s2.st_mtime),
                                          "mtime_ns": s2.st_mtime_ns},
                         "pyc_before": before, "pyc_after": after,
                         "pyc_unchanged": bool(before and after and before["sha256"] == after["sha256"]),
                         "child_first": r1["first_line"], "child_second": r2["first_line"],
                         "child_exit": r2["exit"]})

    # A3: size-changing edit inside the same second
    for rep in range(3):
        d = fresh("a3_%d" % rep)
        wait_fresh_second()
        src = os.path.join(d, "m.py")
        open(src, "w").write("VALUE = 1\n")
        r1 = run_child(d)
        pyc = os.path.join(d, "__pycache__", "m.cpython-%d%d.pyc" % sys.version_info[:2])
        before = stat_rec(pyc) if os.path.exists(pyc) else None
        ref = int(os.stat(src).st_mtime)
        open(src, "w").write("VALUE = 22\n")         # one byte longer
        s2 = os.stat(src)
        r2 = run_child(d)
        after = stat_rec(pyc) if os.path.exists(pyc) else None
        OUT["A"].append({"arm": "A3_same_second_size_change", "repeat": rep,
                         "same_second": int(s2.st_mtime) == ref, "source_after_size": s2.st_size,
                         "pyc_before": before, "pyc_after": after,
                         "pyc_unchanged": bool(before and after and before["sha256"] == after["sha256"]),
                         "child_first": r1["first_line"], "child_second": r2["first_line"],
                         "child_exit": r2["exit"]})

    # A4: hash-based pyc (PEP 552 checked-hash) + PYTHONPYCACHEPREFIX arm
    for rep in range(3):
        d = fresh("a4_%d" % rep)
        wait_fresh_second()
        src = os.path.join(d, "m.py")
        open(src, "w").write("VALUE = 1\n")
        c = sh([PY, "-c", "import py_compile,sys;py_compile.compile(sys.argv[1],invalidation_mode=py_compile.PycInvalidationMode.CHECKED_HASH)", src], cwd=d)
        pyc = os.path.join(d, "__pycache__", "m.cpython-%d%d.pyc" % sys.version_info[:2])
        before = stat_rec(pyc) if os.path.exists(pyc) else None
        hb = pyc_header(pyc) if before else None
        ref = int(os.stat(src).st_mtime)
        open(src, "w").write("VALUE = 2\n")
        s2 = os.stat(src)
        r2 = run_child(d)
        after = stat_rec(pyc) if os.path.exists(pyc) else None
        ha = pyc_header(pyc) if after else None
        OUT["A"].append({"arm": "A4_checked_hash_pyc", "repeat": rep, "nondefault_flag": True,
                         "flag": "--invalidation-mode checked-hash",
                         "compile": c["out"], "same_second": int(s2.st_mtime) == ref,
                         "pyc_before": before, "pyc_header_before": hb,
                         "pyc_after": after, "pyc_header_after": ha,
                         "child_second": r2["first_line"], "child_exit": r2["exit"]})

    for rep in range(3):
        d = fresh("a5_%d" % rep)
        wait_fresh_second()
        pfx = os.path.join(d, "pycache-prefix")
        src = os.path.join(d, "m.py")
        open(src, "w").write("VALUE = 1\n")
        r1 = sh([PY, "-c", "import m;print(m.VALUE)"], cwd=d,
                env={"PYTHONPYCACHEPREFIX": pfx})
        ref = int(os.stat(src).st_mtime)
        open(src, "w").write("VALUE = 2\n")
        s2 = os.stat(src)
        r2 = sh([PY, "-c", "import m;print(m.VALUE)"], cwd=d,
                env={"PYTHONPYCACHEPREFIX": pfx})
        want = "m.cpython-%d%d.pyc" % sys.version_info[:2]
        pycs = [os.path.join(r, f) for r, _, fs in os.walk(pfx) for f in fs if f == want]
        before = stat_rec(pycs[0]) if pycs else None
        # second same-second edit: is the prefixed pyc honoured as current?
        open(src, "w").write("VALUE = 3\n")
        s3 = os.stat(src)
        r3 = sh([PY, "-c", "import m;print(m.VALUE)"], cwd=d,
                env={"PYTHONPYCACHEPREFIX": pfx})
        OUT["A"].append({"arm": "A5_pycacheprefix_same_second", "repeat": rep,
                         "nondefault_flag": True, "flag": "PYTHONPYCACHEPREFIX",
                         "pyc_located": bool(pycs), "pyc_after_edit2": before,
                         "same_second_12": int(s2.st_mtime) == ref,
                         "same_second_23": int(s3.st_mtime) == int(s2.st_mtime),
                         "child_first": r1["first_line"], "child_second": r2["first_line"],
                         "child_third": r3["first_line"]})


# ---------------- Matrix B: make ----------------
MAKEFILE = "out.txt: src.txt\n\t@cp src.txt out.txt\n\t@echo REBUILT\n"


def make_run(d):
    return sh(["make", "-f", "Makefile"], cwd=d)


def matrix_b():
    # B1: build, then two edits inside the second the target was built in
    for rep in range(3):
        d = fresh("b1_%d" % rep)
        open(os.path.join(d, "Makefile"), "w").write(MAKEFILE)
        open(os.path.join(d, "src.txt"), "w").write("one\n")
        m0 = make_run(d)
        tgt = os.stat(os.path.join(d, "out.txt"))
        ref = int(tgt.st_mtime)
        wait_fresh_second()
        open(os.path.join(d, "src.txt"), "w").write("two\n")
        s1 = os.stat(os.path.join(d, "src.txt"))
        m1 = make_run(d)
        open(os.path.join(d, "src.txt"), "w").write("tri\n")
        s2 = os.stat(os.path.join(d, "src.txt"))
        m2 = make_run(d)
        OUT["B"].append({"arm": "B1_build_then_two_same_second_edits", "repeat": rep,
                         "target_after_build": {"mtime_s": int(tgt.st_mtime),
                                                "mtime_ns": tgt.st_mtime_ns,
                                                "content": open(os.path.join(d, "out.txt")).read().strip()},
                         "edit1": {"content": "two", "mtime_s": int(s1.st_mtime),
                                   "mtime_ns": s1.st_mtime_ns,
                                   "same_second_as_target": int(s1.st_mtime) == ref},
                         "make_after_edit1": m1["out"], "rebuilt_edit1": "REBUILT" in m1["out"],
                         "edit2": {"content": "tri", "mtime_s": int(s2.st_mtime),
                                   "mtime_ns": s2.st_mtime_ns,
                                   "same_second_as_edit1": int(s2.st_mtime) == int(s1.st_mtime)},
                         "make_after_edit2": m2["out"], "rebuilt_edit2": "REBUILT" in m2["out"],
                         "target_content_final": open(os.path.join(d, "out.txt")).read().strip(),
                         "source_content_final": open(os.path.join(d, "src.txt")).read().strip()})

    # B2: make -B forces the rebuild
    for rep in range(1):
        d = fresh("b2_%d" % rep)
        open(os.path.join(d, "Makefile"), "w").write(MAKEFILE)
        open(os.path.join(d, "src.txt"), "w").write("one\n")
        make_run(d)
        wait_fresh_second()
        open(os.path.join(d, "src.txt"), "w").write("two\n")
        m1 = make_run(d)
        r = sh(["make", "-B", "-f", "Makefile"], cwd=d)
        OUT["B"].append({"arm": "B2_force_flag", "repeat": rep, "nondefault_flag": True,
                         "flag": "make -B", "make_plain": m1["out"],
                         "make_forced": r["out"], "rebuilt_forced": "REBUILT" in r["out"],
                         "target_content_final": open(os.path.join(d, "out.txt")).read().strip()})

    # B3: equal timestamps (touch -r) with different content -> content-blind
    for rep in range(3):
        d = fresh("b3_%d" % rep)
        open(os.path.join(d, "Makefile"), "w").write(MAKEFILE)
        open(os.path.join(d, "src.txt"), "w").write("one\n")
        make_run(d)
        open(os.path.join(d, "src.txt"), "w").write("two\n")
        sh(["touch", "-r", os.path.join(d, "out.txt"), os.path.join(d, "src.txt")])
        ss, ts = os.stat(os.path.join(d, "src.txt")), os.stat(os.path.join(d, "out.txt"))
        m = make_run(d)
        OUT["B"].append({"arm": "B3_equal_mtime_touch_r", "repeat": rep, "nondefault_flag": True,
                         "flag": "touch -r target src (forced equal mtime, content differs)",
                         "src_mtime_ns": ss.st_mtime_ns, "target_mtime_ns": ts.st_mtime_ns,
                         "equal_ns": ss.st_mtime_ns == ts.st_mtime_ns,
                         "src_sha": sha(os.path.join(d, "src.txt")),
                         "target_sha": sha(os.path.join(d, "out.txt")),
                         "make": m["out"], "rebuilt": "REBUILT" in m["out"],
                         "stale": open(os.path.join(d, "out.txt")).read().strip() != "two"})

    # B4: source restored with an older mtime
    for rep in range(3):
        d = fresh("b4_%d" % rep)
        open(os.path.join(d, "Makefile"), "w").write(MAKEFILE)
        open(os.path.join(d, "src.txt"), "w").write("one\n")
        make_run(d)
        stage = os.path.join(d, "stage")
        os.makedirs(stage)
        open(os.path.join(stage, "src.txt"), "w").write("zero\n")
        sh(["touch", "-d", "2020-01-01T00:00:00Z", os.path.join(stage, "src.txt")])
        cp = sh(["cp", "-p", os.path.join(stage, "src.txt"), os.path.join(d, "src.txt")])
        ss, ts = os.stat(os.path.join(d, "src.txt")), os.stat(os.path.join(d, "out.txt"))
        m = make_run(d)
        OUT["B"].append({"arm": "B4_restore_older_mtime", "repeat": rep, "restore": "cp -p",
                         "cp": cp, "src_mtime_s": int(ss.st_mtime), "target_mtime_s": int(ts.st_mtime),
                         "src_sha": sha(os.path.join(d, "src.txt")),
                         "make": m["out"], "rebuilt": "REBUILT" in m["out"],
                         "target_content": open(os.path.join(d, "out.txt")).read().strip(),
                         "source_content": open(os.path.join(d, "src.txt")).read().strip()})


# ---------------- Matrix C: preserve-mode restores, two consumers ----------------
def bytecode_consumer(d):
    """Separate dir: pyc stamped, then a same-size different-value file restored over m.py."""
    r1 = run_child(d)
    pyc = os.path.join(d, "__pycache__", "m.cpython-%d%d.pyc" % sys.version_info[:2])
    return r1, (stat_rec(pyc) if os.path.exists(pyc) else None)


def matrix_c():
    restores = ["cp -p", "rsync -a", "tar -xp", "unzip"]
    for rep in range(2):
        for how in restores:
            # make consumer
            d = fresh("c_make_%s_%d" % (how.replace(" ", "").replace("-", ""), rep))
            open(os.path.join(d, "Makefile"), "w").write(MAKEFILE)
            open(os.path.join(d, "src.txt"), "w").write("one\n")
            m0 = make_run(d)
            stage = os.path.join(d, "stage")
            os.makedirs(stage, exist_ok=True)
            open(os.path.join(stage, "src.txt"), "w").write("zero\n")
            sh(["touch", "-d", "2020-06-01T12:00:00Z", os.path.join(stage, "src.txt")])
            r = None
            if how == "cp -p":
                r = sh(["cp", "-p", os.path.join(stage, "src.txt"), os.path.join(d, "src.txt")])
            elif how == "rsync -a":
                r = sh(["rsync", "-a", os.path.join(stage, "src.txt"), os.path.join(d, "src.txt")])
            elif how == "tar -xp":
                r = sh(["tar", "-cf", os.path.join(d, "p.tar"), "-C", stage, "src.txt"])
                r2 = sh(["tar", "-xpf", os.path.join(d, "p.tar"), "-C", d])
                r = {"cmd": "tar -cf p.tar -C stage src.txt && tar -xpf p.tar -C work",
                     "exit": r2["exit"], "first_line": r2["first_line"], "out": r2["out"]}
            else:
                import zipfile
                zi = zipfile.ZipInfo("src.txt", date_time=(2020, 6, 1, 12, 0, 0))
                zi.external_attr = 0o644 << 16
                with zipfile.ZipFile(os.path.join(d, "p.zip"), "w", zipfile.ZIP_STORED) as z:
                    z.writestr(zi, open(os.path.join(stage, "src.txt")).read())
                r2 = sh(["unzip", "-oq", os.path.join(d, "p.zip"), "-d", d])
                r = {"cmd": "python zipfile(ZipInfo date_time=2020-06-01T12:00, STORED) && unzip -oq p.zip -d work",
                     "exit": r2["exit"], "first_line": r2["first_line"], "out": r2["out"]}
            ss, ts = os.stat(os.path.join(d, "src.txt")), os.stat(os.path.join(d, "out.txt"))
            m = make_run(d)
            OUT["C"].append({"arm": "C_make_%s" % how, "repeat": rep, "restore": how,
                             "restore_cmd": r, "built_first_make": m0["out"],
                             "src_mtime_s": int(ss.st_mtime), "target_mtime_s": int(ts.st_mtime),
                             "src_older_than_target": ss.st_mtime < ts.st_mtime,
                             "src_sha": sha(os.path.join(d, "src.txt")),
                             "target_sha": sha(os.path.join(d, "out.txt")),
                             "content_equal": sha(os.path.join(d, "src.txt")) == sha(os.path.join(d, "out.txt")),
                             "make": m["out"], "rebuilt": "REBUILT" in m["out"],
                             "target_content": open(os.path.join(d, "out.txt")).read().strip(),
                             "source_content": open(os.path.join(d, "src.txt")).read().strip()})

            # bytecode consumer, natural restore (older mtime, different content)
            d = fresh("c_pyc_%s_%d" % (how.replace(" ", "").replace("-", ""), rep))
            open(os.path.join(d, "m.py"), "w").write("VALUE = 1\n")
            r1, p0 = bytecode_consumer(d)
            stage = os.path.join(d, "stage")
            os.makedirs(stage, exist_ok=True)
            open(os.path.join(stage, "m.py"), "w").write("VALUE = 9\n")
            sh(["touch", "-d", "2020-06-01T12:00:00Z", os.path.join(stage, "m.py")])
            if how == "cp -p":
                sh(["cp", "-p", os.path.join(stage, "m.py"), os.path.join(d, "m.py")])
            elif how == "rsync -a":
                sh(["rsync", "-a", os.path.join(stage, "m.py"), os.path.join(d, "m.py")])
            elif how == "tar -xp":
                sh(["tar", "-cf", os.path.join(d, "p.tar"), "-C", stage, "m.py"])
                sh(["tar", "-xpf", os.path.join(d, "p.tar"), "-C", d])
            else:
                import zipfile
                zi = zipfile.ZipInfo("m.py", date_time=(2020, 6, 1, 12, 0, 0))
                zi.external_attr = 0o644 << 16
                with zipfile.ZipFile(os.path.join(d, "p.zip"), "w", zipfile.ZIP_STORED) as z:
                    z.writestr(zi, open(os.path.join(stage, "m.py")).read())
                sh(["unzip", "-oq", os.path.join(d, "p.zip"), "-d", d])
            s1 = stat_rec(os.path.join(d, "m.py"))
            r2 = run_child(d)
            p1 = stat_rec(os.path.join(d, "__pycache__", "m.cpython-%d%d.pyc" % sys.version_info[:2]))
            OUT["C"].append({"arm": "C_pyc_%s" % how, "repeat": rep, "restore": how,
                             "pyc_header_before": pyc_header(os.path.join(d, "__pycache__", "m.cpython-%d%d.pyc" % sys.version_info[:2])),
                             "source_after_restore": s1,
                             "child_before_restore": r1["first_line"],
                             "child_after_restore": r2["first_line"],
                             "pyc_before": p0, "pyc_after": p1,
                             "pyc_unchanged": bool(p0 and p1 and p0["sha256"] == p1["sha256"])})

    # C5: restore forced to the stamped mtime and size (two same-second variants)
    for rep in range(2):
        d = fresh("c5_%d" % rep)
        wait_fresh_second()
        src = os.path.join(d, "m.py")
        open(src, "w").write("VALUE = 1\n")
        r1, p0 = bytecode_consumer(d)
        stamp = int(os.stat(src).st_mtime)
        open(src, "w").write("VALUE = 2\n")
        sh(["touch", "-d", "@%d" % stamp, src])
        s = os.stat(src)
        r2 = run_child(d)
        pyc = os.path.join(d, "__pycache__", "m.cpython-%d%d.pyc" % sys.version_info[:2])
        p1 = stat_rec(pyc)
        OUT["C"].append({"arm": "C5_restore_forced_equal_timestamp", "repeat": rep,
                         "nondefault_flag": True,
                         "flag": "mtime forced back to the value stamped in the pyc header (two variants written in one second)",
                         "stamped_mtime": stamp, "source_mtime_after": int(s.st_mtime),
                         "source_size": s.st_size,
                         "pyc_header": pyc_header(pyc),
                         "child_before": r1["first_line"], "child_after": r2["first_line"],
                         "pyc_unchanged": p0 and p0["sha256"] == p1["sha256"]})


# ---------------- Matrix D: git contrast ----------------
def matrix_d():
    for rep in range(3):
        d = fresh("d_%d" % rep)
        sh(["git", "init", "-q"], cwd=d)
        sh(["git", "config", "user.email", "p@example.invalid"], cwd=d)
        sh(["git", "config", "user.name", "probe"], cwd=d)
        wait_fresh_second()
        src = os.path.join(d, "m.py")
        open(src, "w").write("VALUE = 1\n")
        sh(["git", "add", "m.py"], cwd=d)
        sh(["git", "commit", "-qm", "v1"], cwd=d)
        ref = int(os.stat(src).st_mtime)
        open(src, "w").write("VALUE = 2\n")
        s2 = os.stat(src)
        porcelain = sh(["git", "status", "--porcelain"], cwd=d)
        diffstat = sh(["git", "diff", "--stat"], cwd=d)
        diff = sh(["git", "diff", "-U0"], cwd=d)
        debug = sh(["git", "ls-files", "--debug", "m.py"], cwd=d)
        OUT["D"].append({"arm": "D_git_same_second_same_size_edit", "repeat": rep,
                         "same_second": int(s2.st_mtime) == ref,
                         "size": s2.st_size, "mtime_s": int(s2.st_mtime),
                         "mtime_ns": s2.st_mtime_ns,
                         "status_porcelain": porcelain["out"],
                         "diff_stat": diffstat["out"],
                         "diff_u0": diff["out"][:300],
                         "index_debug": debug["out"][:300],
                         "git_reports_modified": bool(porcelain["out"].strip()),
                         "sha_after": sha(src)})


def env_rec():
    import platform
    st = sh(["stat", "-f", "-c", "%T", BASE.split("/")[2] if False else os.environ["TMPDIR"]])
    OUT["env"] = {
        "python": sys.version.replace("\n", " "),
        "implementation": platform.python_implementation(),
        "make": sh(["make", "--version"])["first_line"],
        "git": sh(["git", "--version"])["first_line"],
        "rsync": sh(["rsync", "--version"])["first_line"],
        "uname": sh(["uname", "-sr"])["first_line"],
        "fs_type_tmpdir": st["first_line"],
        "tz": os.environ.get("TZ", "(unset, container default)"),
        "utc_now": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "bytecode_env_clean": {"PYTHONDONTWRITEBYTECODE": os.environ.get("PYTHONDONTWRITEBYTECODE"),
                               "PYTHONPYCACHEPREFIX": os.environ.get("PYTHONPYCACHEPREFIX")},
    }
    # the validator this probe is testing, read out of the running interpreter
    src = "/usr/lib/python3.12/importlib/_bootstrap_external.py"
    txt = []
    if os.path.exists(src):
        lines = open(src).read().splitlines()
        for fn in ("def _validate_timestamp_pyc(", "def _validate_hash_pyc("):
            for i, l in enumerate(lines):
                if l.startswith(fn):
                    txt.append("\n".join(lines[i:i + 16]) + "\n")
                    break
    txt.append("PYTHONSAFEPATH=%r (this host sets it; children inherit a cleared env here)" % os.environ.get("PYTHONSAFEPATH"))
    with open(os.path.join(os.environ["TMPDIR"], "python_validate_source.txt"), "w") as f:
        f.write("\n\n".join(txt))


if __name__ == "__main__":
    os.makedirs(BASE, exist_ok=True)
    t0 = time.time()
    env_rec()
    matrix_a()
    matrix_b()
    matrix_c()
    matrix_d()
    OUT["elapsed_s"] = round(time.time() - t0, 2)
    OUT["finished_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    with open(os.path.join(os.environ["TMPDIR"], "probe-results.json"), "w") as f:
        json.dump(OUT, f, indent=1, sort_keys=True)
    # compact summary
    def line(r):
        return {k: v for k, v in r.items() if k in
                ("arm", "same_second", "child_first", "child_second", "child_third",
                 "pyc_unchanged", "rebuilt", "make", "git_reports_modified", "stale",
                 "target_content", "source_content")}
    for m in ("A", "B", "C", "D"):
        print("==", m)
        for r in OUT[m]:
            print(json.dumps(line(r), sort_keys=True))
    print("elapsed", OUT["elapsed_s"], "bytes", sh(["du", "-sh", BASE])["first_line"])
