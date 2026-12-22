#!/usr/bin/env python3
"""libc inotify fixture: file-path vs directory watch under four save modes,
watch budget exhaustion, and queue overflow. No third-party packages."""
import ctypes, ctypes.util, errno, json, os, shutil, stat as statmod, sys, time

libc = ctypes.CDLL(ctypes.util.find_library("c") or "libc.so.6", use_errno=True)
libc.inotify_init1.argtypes = [ctypes.c_int]
libc.inotify_init1.restype = ctypes.c_int
libc.inotify_add_watch.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_uint32]
libc.inotify_add_watch.restype = ctypes.c_int
libc.inotify_rm_watch.argtypes = [ctypes.c_int, ctypes.c_int]
libc.inotify_rm_watch.restype = ctypes.c_int

NONBLOCK = 0o4000
IN_ACCESS=0x001; IN_MODIFY=0x002; IN_ATTRIB=0x004; IN_CLOSE_WRITE=0x008
IN_CLOSE_NOWRITE=0x010; IN_OPEN=0x020; IN_MOVED_FROM=0x040; IN_MOVED_TO=0x080
IN_CREATE=0x100; IN_DELETE=0x200; IN_DELETE_SELF=0x400; IN_MOVE_SELF=0x800
IN_UNMOUNT=0x2000; IN_Q_OVERFLOW=0x4000; IN_IGNORED=0x8000
IN_ONLYDIR=0x01000000; IN_ISDIR=0x40000000

WATCH_MASK = (IN_MODIFY|IN_ATTRIB|IN_CLOSE_WRITE|IN_CREATE|IN_DELETE
              |IN_MOVED_FROM|IN_MOVED_TO|IN_DELETE_SELF|IN_MOVE_SELF)

NAMES = {
 IN_ACCESS:"IN_ACCESS", IN_MODIFY:"IN_MODIFY", IN_ATTRIB:"IN_ATTRIB",
 IN_CLOSE_WRITE:"IN_CLOSE_WRITE", IN_CLOSE_NOWRITE:"IN_CLOSE_NOWRITE",
 IN_OPEN:"IN_OPEN", IN_MOVED_FROM:"IN_MOVED_FROM", IN_MOVED_TO:"IN_MOVED_TO",
 IN_CREATE:"IN_CREATE", IN_DELETE:"IN_DELETE", IN_DELETE_SELF:"IN_DELETE_SELF",
 IN_MOVE_SELF:"IN_MOVE_SELF", IN_UNMOUNT:"IN_UNMOUNT",
 IN_Q_OVERFLOW:"IN_Q_OVERFLOW", IN_IGNORED:"IN_IGNORED", IN_ISDIR:"IN_ISDIR",
}

def mask_names(m):
    out = [n for b, n in NAMES.items() if m & b and n != "IN_ISDIR"]
    if m & IN_ISDIR:
        out.append("IN_ISDIR")
    return out

class Ev(ctypes.Structure):
    _fields_ = [("wd", ctypes.c_int), ("mask", ctypes.c_uint32),
                ("cookie", ctypes.c_uint32), ("len", ctypes.c_uint32)]

def new_fd():
    fd = libc.inotify_init1(NONBLOCK)
    if fd < 0:
        e = ctypes.get_errno()
        raise OSError(e, os.strerror(e))
    return fd

def add_watch(fd, path):
    wd = libc.inotify_add_watch(fd, os.fsencode(path), WATCH_MASK)
    if wd < 0:
        e = ctypes.get_errno()
        raise OSError(e, os.strerror(e))
    return wd

def try_add_watch(fd, path):
    wd = libc.inotify_add_watch(fd, os.fsencode(path), WATCH_MASK)
    if wd < 0:
        e = ctypes.get_errno()
        return None, e, os.strerror(e)
    return wd, None, None

def drain(fd, settle=0.06, cap=20000):
    """Read events until a quiet period, bounded."""
    events = []
    deadline = time.monotonic() + 3.0
    quiet_until = time.monotonic() + settle
    while time.monotonic() < min(deadline, quiet_until) or (not events and time.monotonic() < quiet_until):
        try:
            buf = os.read(fd, 65536)
        except BlockingIOError:
            time.sleep(0.004)
            if time.monotonic() > quiet_until:
                break
            continue
        except OSError as exc:
            if exc.errno == errno.EAGAIN:
                time.sleep(0.004)
                if time.monotonic() > quiet_until:
                    break
                continue
            raise
        if not buf:
            break
        off = 0
        while off < len(buf):
            ev = Ev.from_buffer_copy(buf, off)
            name = buf[off + ctypes.sizeof(Ev): off + ctypes.sizeof(Ev) + ev.len]
            name = name.split(b"\x00")[0].decode() if ev.len else ""
            events.append({"wd": ev.wd, "mask": ev.mask, "names": mask_names(ev.mask),
                           "cookie": ev.cookie, "name": name})
            quiet_until = time.monotonic() + settle
            off += ctypes.sizeof(Ev) + ev.len
            if len(events) >= cap:
                return events
    return events

def wd_info(fd):
    """Watch descriptors currently registered on the instance (read-only)."""
    try:
        with open(f"/proc/self/fdinfo/{fd}") as f:
            return sum(1 for l in f if l.startswith("inotify wd:"))
    except OSError:
        return -1

# ---------------- write modes ----------------
def w_append(path):
    with open(path, "a") as f:
        f.write("append-line\n")
        f.flush(); os.fsync(f.fileno())

def w_replace(path):
    d = os.path.dirname(path)
    tmp = os.path.join(d, ".tmp-save")
    with open(tmp, "w") as f:
        f.write("replaced-content\n"); f.flush(); os.fsync(f.fileno())
    os.replace(tmp, path)

def w_unlink_create(path):
    os.unlink(path)
    with open(path, "w") as f:
        f.write("recreated\n"); f.flush(); os.fsync(f.fileno())

def w_truncate(path):
    with open(path, "r+") as f:
        f.truncate(0); f.seek(0); f.write("truncated\n"); f.flush(); os.fsync(f.fileno())

MODES = [("append", w_append), ("replace", w_replace),
         ("unlink_create", w_unlink_create), ("truncate_in_place", w_truncate)]

def fs_info(path):
    st = os.statvfs(path)
    real = os.path.realpath(path)
    mnt = real
    with open("/proc/mounts") as f:
        best = ""
        for line in f:
            parts = line.split()
            if len(parts) < 3:
                continue
            mp = parts[1].replace("\\040", " ")
            if (real == mp or real.startswith(mp.rstrip("/") + "/")) and len(mp) >= len(best):
                best = mp; fstype = parts[2]; opts = parts[3]
    if not best:
        fstype = "unknown"; opts = ""
    return {"path": real, "mount": best, "fstype": fstype, "mount_options": opts,
            "free_bytes": st.f_bavail * st.f_frsize,
            "total_bytes": st.f_blocks * st.f_frsize}

def matrix_a(root):
    rows = []
    for shape in ("file", "dir"):
        for mname, fn in MODES:
            for rep in range(1, 4):
                base = os.path.join(root, "a", f"{shape}-{mname}-r{rep}")
                if os.path.isdir(base):
                    shutil.rmtree(base)
                os.makedirs(base)
                target = os.path.join(base, "config.yaml")
                with open(target, "w") as f:
                    f.write("v0\n")
                fd = new_fd()
                watch_path = target if shape == "file" else base
                t0 = time.time()
                wd = add_watch(fd, watch_path)
                per_write = []
                ignored = False
                fdinfo_at_start = wd_info(fd)
                for i in range(1, 5):
                    ino_before = os.stat(target).st_ino
                    fn(target)
                    time.sleep(0.02)
                    evs = drain(fd)
                    ino_after = os.stat(target).st_ino
                    if any("IN_IGNORED" in e["names"] for e in evs):
                        ignored = True
                    per_write.append({
                        "write": i, "ino_before": ino_before, "ino_after": ino_after,
                        "ino_changed": ino_before != ino_after,
                        "events": [{"names": e["names"], "name": e["name"],
                                    "cookie": e["cookie"]} for e in evs],
                        "n_events": len(evs), "delivered": len(evs) > 0,
                        "watch_registered_after": wd_info(fd),
                    })
                os.close(fd)
                rows.append({
                    "watch_shape": shape, "write_mode": mname, "repeat": rep,
                    "watch_path": "target file" if shape == "file" else "parent directory",
                    "wd": wd, "ignored_seen": ignored,
                    "fdinfo_watches_at_start": fdinfo_at_start,
                    "writes": per_write,
                    "delivered_after_first": [w["delivered"] for w in per_write],
                    "elapsed_s": round(time.time() - t0, 3),
                    "fs": fs_info(base),
                })
    return rows

def matrix_b(root, deadline, cap=200000):
    limit = int(open("/proc/sys/fs/inotify/max_user_watches").read().strip())
    base = os.path.join(root, "b")
    os.makedirs(base, exist_ok=True)
    fd = new_fd()
    t0 = time.time()
    wds = []
    n = 0
    err = None
    partial_reason = None
    per_dir = 4000
    di = 0
    while n < min(limit + 5000, cap):
        if time.monotonic() > deadline:
            partial_reason = "time budget reached before ENOSPC"
            break
        d = os.path.join(base, f"d{di}")
        di += 1
        os.makedirs(d)
        for j in range(per_dir):
            p = os.path.join(d, f"f{j}")
            os.close(os.open(p, os.O_CREAT | os.O_WRONLY, 0o600))
            wd, e, s = try_add_watch(fd, p)
            if wd is None:
                err = {"errno": e, "errno_name": errno.errorcode.get(e, str(e)),
                       "strerror": s, "watches_added": n, "elapsed_s": round(time.time()-t0, 3)}
                break
            wds.append(wd)
            n += 1
        if err:
            break
    if not err and partial_reason is None:
        partial_reason = "cap reached without error"
    df = os.popen("df -h " + base).read().strip()
    os.close(fd)  # releases every watch with the instance
    return {"max_user_watches": limit, "watches_added": n,
            "error": err, "partial_reason": partial_reason,
            "elapsed_s": round(time.time()-t0, 3), "df_h": df,
            "fs": fs_info(base)}

def matrix_c(root, deadline):
    limit = int(open("/proc/sys/fs/inotify/max_queued_events").read().strip())
    base = os.path.join(root, "c")
    os.makedirs(base, exist_ok=True)
    fd = new_fd()
    wd = add_watch(fd, base)
    n_create = min(limit * 2, 60000)
    t0 = time.time()
    created = 0
    for j in range(n_create):
        if j % 2000 == 0 and time.monotonic() > deadline:
            break
        os.close(os.open(os.path.join(base, f"q{j:06d}"), os.O_CREAT | os.O_WRONLY, 0o600))
        created += 1
    evs = drain(fd, settle=0.3, cap=100000)
    os.close(fd)
    overflow = [e for e in evs if "IN_Q_OVERFLOW" in e["names"]]
    creates = [e for e in evs if "IN_CREATE" in e["names"]]
    return {"max_queued_events": limit, "files_created": created,
            "events_read": len(evs), "in_create_events": len(creates),
            "q_overflow_events": len(overflow),
            "q_overflow_wd_values": sorted({e["wd"] for e in overflow}),
            "lost_creates": created - len(creates),
            "first_events": evs[:3], "last_events": evs[-3:],
            "elapsed_s": round(time.time()-t0, 3), "fs": fs_info(base)}

if __name__ == "__main__":
    root = sys.argv[1]
    os.makedirs(root, exist_ok=True)
    budget = float(sys.argv[2]) if len(sys.argv) > 2 else 120.0
    t_start = time.monotonic()
    out = {"started_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
           "kernel": os.uname().release, "host_fs": fs_info(root),
           "limits": {k: int(open("/proc/sys/fs/inotify/" + k).read().strip())
                      for k in ("max_user_watches", "max_queued_events", "max_user_instances")}}
    out["matrix_a"] = matrix_a(root)
    out["matrix_b"] = matrix_b(root, t_start + budget)
    out["matrix_c"] = matrix_c(root, t_start + budget + 20)
    out["finished_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    print(json.dumps(out, indent=1))
