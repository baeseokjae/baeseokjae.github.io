# Method — nightly-agent-scheduler-overlap-2026

Measured 2026-12-07T07:44:54Z .. 07:46:04Z on the assigned job host. CPU only, no model,
no network. Scratch directory: the per-run `$TMPDIR` (never a shared `/tmp/rockbgen`).

## Environment

- Linux 6.17.0-1019-oracle aarch64, 2 vCPU
- Python 3.12.13 (venv at /home/ubuntu/blog-automation/.venv)
- util-linux flock 2.39.3

## Files

- `raw/job.py` — fake maintenance agent: sleeps `JOB_SECONDS` (2.0 s), then writes
  `artifacts/pr-<state>-<pid>.json` (branch name `auto/<state>-<pid>`), appending
  `start`/`end` events with epoch timestamps and PIDs to `events.jsonl`. One
  execution = one artifact, by construction (the name embeds the PID).
- `raw/guard.py <shape>` — one scheduled tick. Shapes: `none`, `flock_nb`,
  `flock_wait`, `pidfile`, `mkdir_sticky`, `mkdir_ttl`, `keyed`. Takes the guard,
  runs the job in the foreground, releases, exits 3 when it skips. Writes one JSON
  line per tick to `probe.log` (outcome + reason).
- `raw/run_probe.py` — driver. Six ticks 0.8 s apart per shape (job 2.0 s, so ticks
  overlap); a 5-tick burst 0.2 s apart under blocking flock; SIGKILL of the tick
  wrapper 0.6 s into a run for the `pidfile` and `mkdir_sticky` shapes followed by
  three more ticks; a PID-reuse point that writes a stale PID file naming an
  unrelated live `sleep 30`; a state-keyed control (`O_EXCL` marker named for the
  state digest, removed only on a failed run) with a static state and with one
  state change at tick 3; and a `zoneinfo` DST check.
- `raw/probe_result.json`, `raw/matrix.csv` — machine-readable results.
- `raw/dst_zones.py`, `raw/dst-zones-2026-12-07.json` — the `zoneinfo` scan that
  enumerates which UTC instants a given local wall-clock time maps to, and its
  output for America/New_York 01:30 and 02:30, Europe/Berlin 02:30 and 03:00,
  Australia/Sydney 02:30 and 03:00, and Europe/Athens 03:00. Arithmetic only; no
  cron daemon was run.
- `raw/events-<shape>.jsonl`, `raw/probe-<shape>.log` — per-shape raw records.

## Reproduce

```
cd <this dir>/raw
PROBE_ROOT=$(mktemp -d) PROBE_SCRIPTS=$PWD JOB_SECONDS=2.0 TICK_SECONDS=0.8 \
  /home/ubuntu/blog-automation/.venv/bin/python run_probe.py
```

Wall time ~70 s (`probe_result.json` 07:44:54Z .. 07:46:04Z). The probe writes
`probe_result.json` and `matrix.csv` into `$PROBE_ROOT`, not over the checked-in
copies, which are the planning run's. One trial per shape per invocation; the article
protocol repeats each shape five times and reports counts and ranges (five recorded
trials: 70.2–71.7 s each).

## How to read the numbers

- `executions` = `start` events observed. `pr_artifacts` = files in `artifacts/`.
  In this fixture they are equal on purpose; the artifact is a stand-in for a PR,
  not independent corroboration of one.
- `max_concurrent` = max overlap of `start`/`end` intervals from `events.jsonl`.
- `skipped` = ticks whose `probe.log` line has `outcome: "skip"`, with the reason
  string preserved verbatim (`flock held`, `pid N alive`, `lock dir exists`,
  `already done for state ...`).

## Caveats recorded with the data

- The PID-file crash trial blocked 2 of 3 post-kill ticks ("pid alive") in this
  matrix run, but an isolated re-check of the same kill sequence found the number
  gone immediately after reaping. Recovery timing is therefore reported as
  non-deterministic, not as a rule.
- NFS/CIFS lock semantics, a real systemd timer, a real cron daemon at DST, GitHub
  Actions concurrency groups and natural kernel PID recycling were **not**
  exercised. Their behaviour is cited from primary documentation in the brief
  (`systemd.timer(5)`, `crontab(5)`, GitHub Actions concurrency docs) and labelled
  as documented, not measured.
