# Method: agent-file-watch-inode-swap-2026

Environment (recorded 2026-12-21T07:06:11Z from the run host):

- kernel `7.0.0-1020-oracle`, Python 3.12.3
- fixture root `$TMPDIR` on `ext4` mounted `/` with options
  `rw,relatime,discard,errors=remount-ro,commit=30`, 13.0 GB free of 96 GB
- run as uid 1001 (non-root), so the two kernel limits were **read** and not **set**
- `inotifywait`, `fswatch` and `watchman` are absent on this host, so the fixture
  speaks to libc through Python `ctypes`; no third-party packages were installed

## Reproduce

    cd "$TMPDIR"
    python3 fixture.py "$TMPDIR/run3" 70 > raw-2026-12-21.json

`fixture.py` is the exact script used; `raw-2026-12-21.json` is its unedited output.
Total synthetic data: 32,768 empty files in matrix C plus 95,817 empty files in
matrix B, well under the 64 MiB cap (all files are zero length).

## Arms

Matrix A - 2 watch shapes x 4 save modes x 3 repeats, 4 writes per arm (96 writes
total), fresh directory per arm:

| save mode | what it does |
|---|---|
| `append` | `open(path,"a")` + fsync |
| `replace` | write `.tmp-save` in the same directory, fsync, `os.replace(tmp, path)` |
| `unlink_create` | `os.unlink(path)` then create and write |
| `truncate_in_place` | `open(path,"r+")`, `truncate(0)`, rewrite, fsync |

Watch shapes: `inotify_add_watch` on the target path (`config.yaml`) and on the
parent directory, mask
`IN_MODIFY|IN_ATTRIB|IN_CLOSE_WRITE|IN_CREATE|IN_DELETE|IN_MOVED_FROM|IN_MOVED_TO|IN_DELETE_SELF|IN_MOVE_SELF`.

Liveness probe: the count of `inotify wd:` lines in `/proc/self/fdinfo/<fd>`.
An earlier revision of the script probed liveness by calling `inotify_add_watch`
again; that call re-registers the watch and silently revived the dead
subscription, contaminating writes 2-3. The `fdinfo` read is read-only and is
what the recorded run uses.

Matrix B - add watches on distinct paths until `inotify_add_watch` fails.
4000 files per directory, empty files, deadline-guarded (`df -h` captured at the
same moment).

Matrix C - drain nothing while creating files in a watched directory, then read
once. Files are created with `O_CREAT|O_WRONLY` and closed immediately, so each
file yields two queued events for this mask (`IN_CREATE` then `IN_CLOSE_WRITE`).

## Scope limits of this method

- One filesystem (`ext4`) and one kernel. `overlayfs`, NFS/CIFS, 9p and FUSE are
  not measured here; the man page documents the semantics but not per-filesystem
  behaviour, so the article must state the boundary rather than generalise.
- Both kernel limits were observed at their default values, not manipulated: the
  ENOSPC and IN_Q_OVERFLOW arms are "observed at default", not "driven to a
  configured edge".
- Matrix C measures event-count loss, not wall-clock loss; no timing claim.
