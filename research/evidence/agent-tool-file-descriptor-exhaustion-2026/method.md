# Method: bounded file-descriptor probe

Host: Linux 6.17.0-1019-oracle aarch64, CPython 3.12.3 (main, Nov 25 2026, 18:13:16) [GCC 13.3.0], soft/hard RLIMIT_NOFILE 524288/524288.
Run at 2026-12-07 ~11:45 UTC from $TMPDIR (task scratch /tmp/rockb-018f73bc-8h51fc4e).

Design: each cell forks a child, lowers RLIMIT_NOFILE to the target value inside the child
(parent untouched), counts open descriptors with `len(os.listdir('/proc/self/fd'))` before and
after every call, and records the call index and errno of the first failure. Children are
`/usr/bin/true` so no application code is involved.

Patterns (4): `subprocess.run(['true'], capture_output=True)` per call; `Popen` with
stdin/stdout/stderr=PIPE retained in a list and never read, waited or closed; `Popen` with all
three streams to DEVNULL retained and never waited; `Popen` with the three pipes closed and
`wait()` per call. Limits: 64, 256, 1024. Trials: 3 per cell for the PIPE-retained pattern,
3 per cell for the other patterns at 64. Total wall time 1.2 s.

Extra measurements per cell: fd count after `gc.collect()` while the registry still holds the
Popen objects; fd count after clearing the registry and running `gc.collect()` again; whether a
plain `os.open('/dev/null')` succeeds immediately after the first PIPE-retained failure.

Limitations: limits were lowered with RLIMIT_NOFILE in a forked child, not by exhausting a real
container; one host, one Python build, `true` children only; no agent harness was run. The
descriptor delta of 3 per retained Popen is specific to three PIPEs over a fixed base; a real
harness that also keeps a log file or socket per call leaks more per call.

Raw records: local/probe.json (18 cells). Script: local/probe_fd.py. Host limits: local/host-rlimit.txt.

## Correction r1 (2026-12-07)

The first submission recorded remote-source check times of 11:48:00Z, later than its own 11:44:57Z
submission, so those times were not observed checks. Nothing about the measurements changed. In this
run every HTTPS source was fetched again and the response archived under `sources/` (HTML pages and
the CPython 3.11 `subprocess.py`), with per-response `checked_at` recorded from the completed fetch:

- docs.python.org/3/library/subprocess.html - 2026-12-07T11:52:30.656416Z, 208,649 bytes
- docs.python.org/3/library/resource.html - 2026-12-07T11:52:30.705580Z, 59,106 bytes
- man7.org/linux/man-pages/man3/errno.3.html - 2026-12-07T11:52:32.254880Z, 111,250 bytes
- man7.org/linux/man-pages/man2/open.2.html - 2026-12-07T11:52:33.573554Z, 76,506 bytes
- raw.githubusercontent.com/python/cpython/3.11/Lib/subprocess.py - 2026-12-07T11:52:33.774862Z, 88,725 bytes

`sources/fetch-records.json` holds those records with response SHA256. Local experiment files stay
under `local/` and are declared only in `first_party_evidence`; no local path appears in `sources`.
