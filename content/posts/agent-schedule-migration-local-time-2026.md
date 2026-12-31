---
title: "Agent schedule migration: Will 9 a.m. in New York stay at 9?"
description: "See when a fixed 14:00 UTC trigger misses a New York report window and how to check your agent’s schedule before switching over."
date: 2026-12-30T06:23:52+00:00
draft: false
tags: ["Browser agents", "Scheduling", "Time zones", "Python"]
schema: schema-agent-schedule-migration-local-time-2026
cover:
  image: /images/agent-schedule-migration-local-time-2026.png
  alt: "The same 14:00 UTC trigger lands at 09:00 in New York on March 7, 2026, and at 10:00 on March 8."
  hidden: false
  hiddenInSingle: false
---

If your browser agent needs a report at 9 a.m. in New York, **schedule it for 09:00 in `America/New_York`**. A fixed 14:00 UTC trigger looks right in winter. During daylight saving time it lands at 10 a.m., an hour late. If the report owner specifies exactly 14:00 UTC instead, keep the fixed trigger.

Suppose the portal offers a morning snapshot from 09:00 until just before 09:15 New York time. A migration check on March 7, 2026 would show identical schedules. The next morning, the fixed trigger would arrive 45 minutes after the window closed. Both schedules would still show one entry for Sunday.

## What to look for in the schedule preview

Compare the same local dates on both sides of each clock change. The middle column shows what you should see in a UTC log for a 9 a.m. New York schedule. The last column shows what someone in New York would see if you kept 14:00 UTC instead.

| Date in 2026 | 09:00 New York in UTC | 14:00 UTC in New York |
|---|---|---|
| March 7 | 14:00 | 09:00 |
| March 8 | 13:00 | 10:00 |
| October 31 | 13:00 | 10:00 |
| November 1 | 14:00 | 09:00 |

[NIST lists the 2026 clock changes](https://www.nist.gov/pml/time-and-frequency-division/popular-links/daylight-saving-time-dst) on March 8 and November 1, both before the morning report. [Eastern standard time](https://uscode.house.gov/us/usc/t15/s263) is [five hours behind UTC](https://uscode.house.gov/us/usc/t15/s261). The [one-hour daylight saving adjustment](https://uscode.house.gov/us/usc/t15/s260a) reduces that difference to four hours. So switching permanently to 13:00 UTC would just move the problem to winter, when the agent would arrive at 08:00.

## Same number of starts, different deadlines

I compared scheduled times for March 5–11 and October 29–November 4, 2026. Each schedule had 14 planned starts. I scored each start twice: once against the fictional New York window and once against a separate requirement to start at exactly 14:00 UTC.

| Daily schedule | Missed local window | Missed exact UTC time |
|---|---:|---:|
| 14:00 UTC | 7 of 14 | 0 of 14 |
| 09:00 New York | 0 of 14 | 7 of 14 |

The fixed trigger missed March 8–11 and October 29–31. On those dates the local window ran from 13:00 up to but excluding 13:15 UTC. If the report owner insists on both requirements, ask which one can change. No single start fits both on those mornings.

As a control, I repeated the comparison with a clock that stayed at UTC−05:00. Both schedules then met both requirements on all 14 dates. The sample deliberately straddles the clock changes, so the seven misses don't predict an annual miss rate.

These are calculated times. No hosted scheduler dispatched a job, and no browser fetched a report. A portal might still offer a file at 10:00, but the calculation can't tell you which reporting period that file covers.

## Before you retire the old trigger

1. Ask the report owner what has to happen inside the window. If the portal checks the request time, a job that starts at 09:00 but spends 16 minutes waiting to sign in is already too late.
2. Preview the replacement schedule across both clock changes. If the scheduler accepts only UTC instants, convert each intended local date and time separately. Reject a year-round 14:00 UTC rule for this local window.
3. On a trial run, record the scheduled instant and the actual report request time with its offset. Compare the request against the window, then check the period printed inside the report against the period you expected. Hold the cutover if either check fails, even if the download succeeded.

If the log shows two starts for the same report, use the [nightly agent guide to overlapping runs and stale locks](/posts/nightly-agent-scheduler-overlap-2026/). A lock can keep a second worker out, but it won't move a single 10:00 request back to 09:00.

## Reproduce the comparison

Save the [Python script](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-schedule-migration-local-time-2026/schedule_diff.py) and [reference CSV](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-schedule-migration-local-time-2026/schedule-diff.csv) in the same directory. In a fresh Python 3.12 environment on Linux, run:

```sh
python3 -m pip install --only-binary=:all: tzdata==2026.6
python3 -B schedule_diff.py > reproduced.csv
cmp schedule-diff.csv reproduced.csv
```

The script uses [Python's ZoneInfo.from_file](https://docs.python.org/3/library/zoneinfo.html) to read New York rules directly from [tzdata 2026.6](https://github.com/python/tzdata/releases/tag/2026.6). It checks them against calendar dates and fixed offsets calculated separately. Leave Python assertions enabled. The [method notes](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-schedule-migration-local-time-2026/METHOD.md) include the transition checks and file hashes.

If the files match, `cmp` prints nothing. To inspect a miss, filter the CSV to `America/New_York` on March 8. Compare `scheduled_local` for the two rows: the 10:00 row has `local_window_miss` set to 1, while the 09:00 row has `utc_1400_miss` set to 1.
