# Schedule migration: New York 09:00 vs. fixed 14:00 UTC

Measured and independently rerun at 2026-12-30T06:14:46Z (server UTC) on CPython 3.12.3. The script simulates nominal instants. It runs no scheduler or browser, reads no report, and makes no network requests. The report opens at 09:00 and stops being available at 09:15 local time in this synthetic example: **[09:00, 09:15)**. The alternative contract requires exactly 14:00 UTC, irrespective of local time.

## Reproduce

From this directory, in a Python 3.12 environment, install the pinned tzdata wheel and regenerate the CSV:

```sh
python3 -m pip install --only-binary=:all: tzdata==2026.6
python3 -B schedule_diff.py > reproduced.csv
cmp schedule-diff.csv reproduced.csv
```

Run without `-O`, so the fixture assertions execute. The experiment used the universal wheel `tzdata-2026.6-py2.py3-none-any.whl`, SHA-256 `0a10eec6e13ef16b627fabed9a5f2ba61a62b1c67f327305f4e7e412a70b4aec` ([release file metadata](https://pypi.org/pypi/tzdata/2026.6/json)); package 2026.6 bundles [IANA 2026f](https://github.com/python/tzdata/releases/tag/2026.6). The script opens the packaged `America/New_York` TZif directly, using [`ZoneInfo.from_file`](https://docs.python.org/3/library/zoneinfo.html#zoneinfo.ZoneInfo.from_file) rather than relying on the host's timezone search path. The rerun used only an independent copy of the script and the pinned wheel, with `TZ=Pacific/Honolulu` and `PYTHONTZPATH=/usr/share/zoneinfo`; the CSV matched byte for byte. CSV SHA-256: `2a2bca3d5475a0a083920733f80786e613faeaf1228d45538642013e7cd0e990`. The CSV is 7,568 bytes; 56 data rows cover 14 dates × two clocks × two triggers. Including the wheel, script, raw CSV and test copies, the fixture is under 1 MiB; there is no database or WAL.

## Independent reference

The oracle uses calendar arithmetic and fixed offsets, not timezone database conversions. [15 U.S.C. § 260a(a)](https://uscode.house.gov/us/usc/t15/s260a) advances the clock one hour starting at 02:00 on March's second Sunday, ending at 02:00 on November's first Sunday. [§ 261(a)](https://uscode.house.gov/us/usc/t15/s261) sets the second zone's standard offset to −05:00 and [§ 263](https://uscode.house.gov/us/usc/t15/s263) names it Eastern; [49 CFR §§ 71.4](https://www.govinfo.gov/content/pkg/CFR-2025-title49-vol1/xml/CFR-2025-title49-vol1-sec71-4.xml) and [71.5](https://www.govinfo.gov/content/pkg/CFR-2025-title49-vol1/xml/CFR-2025-title49-vol1-sec71-5.xml) define its geographic extent. [NIST's timekeeping page](https://www.nist.gov/pml/time-and-frequency-division/popular-links/daylight-saving-time-dst) independently lists March 8 and November 1 for 2026. Applying the old offset at 02:00 gives transition instants March 8 at 07:00Z and November 1 at 06:00Z. The fixture checks each transition at the exact instant and at the preceding second, then checks both schedules against the reference offset on every sampled date.

| 09:00 New York | Offset | Reference UTC |
| --- | --- | --- |
| March 7 | −05:00 | 14:00Z |
| March 8 | −04:00 | 13:00Z |
| October 31 | −04:00 | 13:00Z |
| November 1 | −05:00 | 14:00Z |

## Results

Each window has seven local dates (March 5–11 and October 29–November 4, inclusive). Each row group below has seven nominal ticks; each trigger has 14 in New York. `local_date` is the date being tested; `scheduled_local` is the projected time and offset; `reference_0900_utc` is the independent oracle for that clock's 09:00. The two miss flags are `1` for outside the local interval or unequal to 14:00 UTC, respectively, and `0` otherwise.

| Clock | Trigger | Spring local / UTC misses | Fall local / UTC misses | Combined local / UTC misses |
| --- | --- | ---: | ---: | ---: |
| America/New_York | Fixed 14:00 UTC | 4 / 0 | 3 / 0 | 7 / 0 |
| America/New_York | Zone-aware 09:00 | 0 / 4 | 0 / 3 | 0 / 7 |
| Fixed UTC−05:00 control | Fixed 14:00 UTC | 0 / 0 | 0 / 0 | 0 / 0 |
| Fixed UTC−05:00 control | Local 09:00 | 0 / 0 | 0 / 0 | 0 / 0 |

Fixed 14:00 UTC lands at 10:00 New York on all seven sampled daylight-time dates. When the local window is binding, select 09:00 `America/New_York`; when the exact UTC instant is binding, select fixed 14:00 UTC. If both contracts must hold, neither trigger satisfies both year-round under these rules. Counts are fixture results, not a yearly miss rate or evidence of job success. Any effect on report period depends on application behavior outside the window (for example, if a previously available report is returned); this test does not simulate that behavior. It does not test scheduled delivery, queue delay, completion time, deduplication, overlap, catch-up, or a vendor's handling of repeated/skipped hours. At the modeled nominal 09:00 slot, neither transition creates an ambiguous or nonexistent local time.
