---
title: "Your Agent's Log Vanished at Rotation: The Descriptor Still Writing to a Dead File"
date: 2026-12-15T10:26:00+00:00
description: "A 60-trial fixture on one Linux host: after a logrotate-style rename the live path held 0 bytes and 0 lines in 10 of 10 trials while all 400 lines sat in .1, logging.FileHandler repeated it, WatchedFileHandler reopened, and copytruncate lost 9-11 lines across both copytruncate arms while the non-append writer also left 17.6 KB of NUL bytes in the live file."
draft: false
tags:
  - log rotation
  - logrotate copytruncate
  - stale file descriptor
  - agent logging
  - WatchedFileHandler
  - JSONL audit log
schema: schema-agent-log-rotation-open-fd-2026
cover:
  image: /images/agent-log-rotation-open-fd-2026-presentation.png
  alt: "Chart titled 'Where the 400 lines ended up after one rotation': six horizontal bars, one per arm. The rename arm and the FileHandler arm are entirely amber, all 400 lines stranded in the rotated .1 file with none at the path. The WatchedFileHandler bar is half teal, half amber: 200 lines at the path, 200 in .1. Both copytruncate bars show 190 teal at the path, 200 amber in .1 and a small red segment for the 9-10 lines lost in the copy-to-truncate gap; the tracked-offset arm is annotated as also leaving a NUL hole. The control bar is entirely teal with 400 lines at the path."
  caption: "Per-arm outcome of the 60 trials (10 per arm): readable lines at the path, lines stranded in the rotated file, and lines lost in the copy-to-truncate gap. Derived from rotation-results.json in this article's evidence directory."
  relative: false
  hidden: false
images:
  - /images/agent-log-rotation-open-fd-2026-presentation.png
lastmod: 2026-12-15T10:37:00+00:00
---

An agent runs all night. At 03:00 an operator checks `/var/log/agent/run.log` because a watchdog page fired: no new lines for four minutes. The file is there, the agent process is alive, the CPU is busy, and the log is empty. The operator restarts the agent, which fixes the symptom and destroys the evidence. The incident report says the agent hung.

It did not hang. At midnight `logrotate` renamed `run.log` to `run.log.1` and created a fresh empty `run.log`. The agent's logging handle still pointed at the old inode, so every line written after midnight went into `run.log.1`, which kept growing uncompressed while the file everyone was watching stayed at zero bytes. The second half of the incident is sitting in the rotated file.

This article is a measurement of that failure on one Linux host: 60 trials across six writer and rotation shapes, with the per-trial rows published rather than reduced to an anecdote. The short version is that rename-based rotation strands a live writer in 10 of 10 trials, Python's `logging.FileHandler` is not exempt, `logging.handlers.WatchedFileHandler` recovers in 10 of 10, and `copytruncate` loses lines in 10 of 10 and can additionally put 17.6 KB of NUL bytes at the head of a file that looks healthy by size.

## Why the descriptor keeps writing

A file descriptor is not a filename. `open(2)` states that a call to `open()` creates a new open file description and that "a file descriptor is a reference to an open file description; this reference is unaffected if path is subsequently removed or modified to refer to a different file" ([man7.org open(2)](https://man7.org/linux/man-pages/man2/open.2.html)). A rename does not touch the file's inode at all; it re-points the directory entry. Creating a new file at the old path allocates a different inode.

The logrotate manual describes both behaviours plainly. In `create` mode the manual says that "immediately after rotation (before the postrotate script is run) the log file is created (with the same name as the log file just rotated)", and about `copytruncate` it warns that "there is a very small time slice between copying the file and truncating it, so some logging data might be lost" ([logrotate.8.in](https://github.com/logrotate/logrotate/blob/main/logrotate.8.in)).

Put those two statements together and you get the whole failure: after a rename-and-create, the old inode still has a live writer and the new path has no writer. A collector that opens the path reads an empty file, and a watchdog that counts lines per minute at the path sees zero. `tail` does not show the change by default; it hides it. GNU coreutils `tail -f` follows the descriptor, so a `tail -f` started before the rename keeps printing the lines that now land in `run.log.1`: the manual says that when following a descriptor tail "does not detect that the file has been unlinked or renamed and issues no message". It is `tail -F` (`--follow=name --retry`) that reopens the empty path and prints nothing ([GNU coreutils manual, tail invocation](https://www.gnu.org/software/coreutils/manual/html_node/tail-invocation.html)). Nothing is broken except the association between the name and the bytes.

## The fixture

The fixture is a single stdlib Python script that emits a JSONL line with a monotonically increasing sequence number roughly every 2 ms, records its own descriptor's device and inode with `os.fstat`, and rotates once after line 200, continuing to line 400. It then reads every candidate file and reconstructs which sequence numbers are readable where. The gap between copy and truncate in the `copytruncate` arms is a deliberate 20 ms, chosen so the race is observable rather than a measurement of logrotate's real timing.

| mode | writer | rotation performed |
|---|---|---|
| R | `os.write` on `O_WRONLY\|O_CREAT\|O_APPEND` | rename to `.1`, then create an empty file at the path |
| F | `logging.FileHandler`, mode `a` | same as R |
| W | `logging.handlers.WatchedFileHandler`, mode `a` | same as R |
| C | `os.write` on `O_APPEND` | `shutil.copyfile` to `.1`, 20 ms sleep, `os.truncate(path, 0)` |
| CA | `os.write` on a descriptor opened without `O_APPEND` | same as C |
| N | `os.write` on `O_APPEND` | none (control) |

Run conditions: CPython 3.12.3 on aarch64, Linux kernel 7.0.0-1020-oracle, one writer thread per trial, no network, 10 trials per mode, 60 trials total, 54.92 s wall clock, started 2026-12-15T10:04:15Z. The trial directory was the run's own scratch directory. The fixture records whether the path's inode equals the writer descriptor's inode at the end, whether the descriptor survived the rename, the size and allocated blocks of both files, and the NUL byte count at the path.

Two honest boundaries. First, `logrotate(8)` itself was not executed: the fixture reproduces its `create` and `copytruncate` file operations directly (`os.rename` plus creating an empty file; `copyfile` plus `truncate`). Everything this article says about logrotate comes from its manual page, and everything it says about bytes comes from the fixture. Second, compression was not exercised, so the "logrotate compressed `.1` while the writer kept appending into it" case is a consequence of the mechanism, not a measured result here.

## The 60-trial matrix

Summary of the ten trials per mode. "Lines at path" and "lines in .1" are readable complete JSONL lines after the run stopped; "missing" is sequence numbers readable in neither file.

| mode | lines at path | lines in .1 | post-rotation lines at path | missing seq | NUL bytes at path | path inode == fd at end | mean total bytes |
|---|---|---|---|---|---|---|---|
| R | 0 | 400 | 0 | 0 | 0 | 0/10 | 33,849 |
| F | 0 | 400 | 0 | 0 | 0 | 0/10 | 33,851 |
| W | 200 | 200 | 200 | 0 | 0 | 10/10 | 33,853 |
| C | 190-191 | 200 | 190-191 | 9-10 | 0 | 10/10 | 33,041 |
| CA | 189-190 | 200 | 189-190 | 10-11 | 17,623-17,722 | 10/10 | 50,719 |
| N | 400 | 0 | 200 | 0 | 0 | 10/10 | 33,844 |

The per-trial rows, all 60, with no trial excluded:

| mode | trial | at path | in .1 | post-rot at path | missing | gap lines | NUL at path | bytes at path | bytes in .1 | total bytes | inode match |
|---|---|---|---|---|---|---|---|---|---|---|---|
| R | 1 | 0 | 400 | 0 | 0 | - | 0 | 0 | 33,858 | 33,858 | no |
| R | 2 | 0 | 400 | 0 | 0 | - | 0 | 0 | 33,852 | 33,852 | no |
| R | 3 | 0 | 400 | 0 | 0 | - | 0 | 0 | 33,846 | 33,846 | no |
| R | 4 | 0 | 400 | 0 | 0 | - | 0 | 0 | 33,854 | 33,854 | no |
| R | 5 | 0 | 400 | 0 | 0 | - | 0 | 0 | 33,848 | 33,848 | no |
| R | 6 | 0 | 400 | 0 | 0 | - | 0 | 0 | 33,846 | 33,846 | no |
| R | 7 | 0 | 400 | 0 | 0 | - | 0 | 0 | 33,857 | 33,857 | no |
| R | 8 | 0 | 400 | 0 | 0 | - | 0 | 0 | 33,851 | 33,851 | no |
| R | 9 | 0 | 400 | 0 | 0 | - | 0 | 0 | 33,846 | 33,846 | no |
| R | 10 | 0 | 400 | 0 | 0 | - | 0 | 0 | 33,834 | 33,834 | no |
| F | 1 | 0 | 400 | 0 | 0 | - | 0 | 0 | 33,846 | 33,846 | no |
| F | 2 | 0 | 400 | 0 | 0 | - | 0 | 0 | 33,858 | 33,858 | no |
| F | 3 | 0 | 400 | 0 | 0 | - | 0 | 0 | 33,848 | 33,848 | no |
| F | 4 | 0 | 400 | 0 | 0 | - | 0 | 0 | 33,854 | 33,854 | no |
| F | 5 | 0 | 400 | 0 | 0 | - | 0 | 0 | 33,846 | 33,846 | no |
| F | 6 | 0 | 400 | 0 | 0 | - | 0 | 0 | 33,862 | 33,862 | no |
| F | 7 | 0 | 400 | 0 | 0 | - | 0 | 0 | 33,848 | 33,848 | no |
| F | 8 | 0 | 400 | 0 | 0 | - | 0 | 0 | 33,852 | 33,852 | no |
| F | 9 | 0 | 400 | 0 | 0 | - | 0 | 0 | 33,846 | 33,846 | no |
| F | 10 | 0 | 400 | 0 | 0 | - | 0 | 0 | 33,850 | 33,850 | no |
| W | 1 | 200 | 200 | 200 | 0 | - | 0 | 16,981 | 16,876 | 33,857 | yes |
| W | 2 | 200 | 200 | 200 | 0 | - | 0 | 16,987 | 16,871 | 33,858 | yes |
| W | 3 | 200 | 200 | 200 | 0 | - | 0 | 16,989 | 16,864 | 33,853 | yes |
| W | 4 | 200 | 200 | 200 | 0 | - | 0 | 16,975 | 16,874 | 33,849 | yes |
| W | 5 | 200 | 200 | 200 | 0 | - | 0 | 16,982 | 16,869 | 33,851 | yes |
| W | 6 | 200 | 200 | 200 | 0 | - | 0 | 16,979 | 16,870 | 33,849 | yes |
| W | 7 | 200 | 200 | 200 | 0 | - | 0 | 16,985 | 16,861 | 33,846 | yes |
| W | 8 | 200 | 200 | 200 | 0 | - | 0 | 16,982 | 16,877 | 33,859 | yes |
| W | 9 | 200 | 200 | 200 | 0 | - | 0 | 16,979 | 16,868 | 33,847 | yes |
| W | 10 | 200 | 200 | 200 | 0 | - | 0 | 16,988 | 16,873 | 33,861 | yes |
| C | 1 | 190 | 200 | 190 | 10 | 10 | 0 | 16,134 | 16,876 | 33,010 | yes |
| C | 2 | 191 | 200 | 191 | 9 | 9 | 0 | 16,215 | 16,876 | 33,091 | yes |
| C | 3 | 191 | 200 | 191 | 9 | 9 | 0 | 16,211 | 16,861 | 33,072 | yes |
| C | 4 | 190 | 200 | 190 | 10 | 10 | 0 | 16,129 | 16,868 | 32,997 | yes |
| C | 5 | 190 | 200 | 190 | 10 | 10 | 0 | 16,138 | 16,864 | 33,002 | yes |
| C | 6 | 191 | 200 | 191 | 9 | 9 | 0 | 16,217 | 16,867 | 33,084 | yes |
| C | 7 | 190 | 200 | 190 | 10 | 10 | 0 | 16,125 | 16,864 | 32,989 | yes |
| C | 8 | 191 | 200 | 191 | 9 | 9 | 0 | 16,214 | 16,868 | 33,082 | yes |
| C | 9 | 191 | 200 | 191 | 9 | 9 | 0 | 16,215 | 16,872 | 33,087 | yes |
| C | 10 | 190 | 200 | 190 | 10 | 10 | 0 | 16,129 | 16,868 | 32,997 | yes |
| CA | 1 | 190 | 200 | 190 | 10 | 9 | 17,640 | 33,857 | 16,876 | 50,733 | yes |
| CA | 2 | 190 | 200 | 190 | 10 | 9 | 17,637 | 33,849 | 16,872 | 50,721 | yes |
| CA | 3 | 190 | 200 | 190 | 10 | 9 | 17,623 | 33,836 | 16,860 | 50,696 | yes |
| CA | 4 | 190 | 200 | 190 | 10 | 9 | 17,640 | 33,854 | 16,875 | 50,729 | yes |
| CA | 5 | 189 | 200 | 189 | 11 | 10 | 17,722 | 33,859 | 16,873 | 50,732 | yes |
| CA | 6 | 189 | 200 | 189 | 11 | 10 | 17,714 | 33,840 | 16,868 | 50,708 | yes |
| CA | 7 | 190 | 200 | 190 | 10 | 9 | 17,634 | 33,851 | 16,869 | 50,720 | yes |
| CA | 8 | 190 | 200 | 190 | 10 | 9 | 17,631 | 33,843 | 16,867 | 50,710 | yes |
| CA | 9 | 190 | 200 | 190 | 10 | 9 | 17,637 | 33,850 | 16,873 | 50,723 | yes |
| CA | 10 | 190 | 200 | 190 | 10 | 9 | 17,633 | 33,847 | 16,868 | 50,715 | yes |
| N | 1 | 400 | 0 | 200 | 0 | - | 0 | 33,840 | 0 | 33,840 | yes |
| N | 2 | 400 | 0 | 200 | 0 | - | 0 | 33,844 | 0 | 33,844 | yes |
| N | 3 | 400 | 0 | 200 | 0 | - | 0 | 33,841 | 0 | 33,841 | yes |
| N | 4 | 400 | 0 | 200 | 0 | - | 0 | 33,836 | 0 | 33,836 | yes |
| N | 5 | 400 | 0 | 200 | 0 | - | 0 | 33,855 | 0 | 33,855 | yes |
| N | 6 | 400 | 0 | 200 | 0 | - | 0 | 33,846 | 0 | 33,846 | yes |
| N | 7 | 400 | 0 | 200 | 0 | - | 0 | 33,842 | 0 | 33,842 | yes |
| N | 8 | 400 | 0 | 200 | 0 | - | 0 | 33,841 | 0 | 33,841 | yes |
| N | 9 | 400 | 0 | 200 | 0 | - | 0 | 33,847 | 0 | 33,847 | yes |
| N | 10 | 400 | 0 | 200 | 0 | - | 0 | 33,849 | 0 | 33,849 | yes |

## The rename arm: the path is empty and the file is full

In the R arm the writer emitted 400 numbered lines at 441.7-469.3 lines/s. Rotation happened after line 200. When the run stopped, the file at `agent.log` existed with size 0 and allocated blocks 0, and contained zero readable lines in 10 of 10 trials. `agent.log.1` contained all 400 lines and 33,834-33,858 bytes in 10 of 10 trials. No sequence number was lost and none was duplicated.

The inode fields say why. `os.fstat` on the writer's own descriptor showed the same inode before and after the rename in 10 of 10 trials; the inode of the file at the path differed from the descriptor's in 10 of 10 trials. In trial 1 the descriptor was on inode 59,902 and the file at the path was inode 59,903 with size 0. The writer never noticed anything happened, which is exactly the problem: it has no reason to look.

This is what the operator's tools see, and the `tail` case is the one that misleads. `tail -F /var/log/agent/run.log` tracks the name, so after the rename it reopens the new empty file and prints nothing. A plain `tail -f` follows the descriptor, so the same command started before the rotation keeps printing the agent's post-rotation lines out of `agent.log.1` while the operator believes it is watching `/var/log/agent/run.log`. A collector that opens the path per batch reads an empty file. A watchdog scoring "lines in the last five minutes at the path" scores zero while the agent is healthy and writing at ~450 lines/s. And the disk does not get the space back, because `agent.log.1` is still open for writing and keeps growing through the retention window it was supposed to be frozen in.

The same thing happens with a `delaycompress` or `compress` configuration: the compressor runs against a file that still has a live writer appending to it. The fixture did not exercise compression, so treat that as the mechanical consequence of the mechanism above rather than a measured result.

## FileHandler is not exempt, WatchedFileHandler is

The F arm replaced the raw descriptor with `logging.FileHandler(path, mode="a")`. Its ten trials are indistinguishable from R: 0 lines and 0 bytes at the path, all 400 lines and 33,846-33,862 bytes in `.1`, no missing or duplicated sequence numbers, and the handler's descriptor still on the pre-rotation inode at the end of every trial. `FileHandler` does not stat the path and does not reopen; it holds the stream it opened, which is what the Python documentation implies when it says the handler writes to the named file and that "by default, the file grows indefinitely" ([logging.handlers](https://docs.python.org/3/library/logging.handlers.html)).

The W arm used `logging.handlers.WatchedFileHandler`. The documentation for that handler is explicit: it "watches the file to see if it has changed since the last emit. (A file is deemed to have changed if its device or inode have changed.) If the file has changed, the old file stream is closed, and the file opened to get a new stream." Ten of ten trials matched that description: 200 lines at the path, 200 lines in `.1`, 200 post-rotation lines at the path, 0 post-rotation lines in `.1`, 0 missing, 0 duplicated, and the handler's descriptor on the same inode as the path at the end of every trial.

The split is worth reading carefully: 200 lines in `.1` and 200 at the path means the boundary is the first emit after the rename, not the rename instant. `WatchedFileHandler` checks at emit time, so any line written between the rename and the next emit lands in the rotated file. At 2 ms per line that is invisible; with a 30-second idle gap followed by a rotation, the first post-rotation line can still end up in `.1`.

The minimal change, if the writer is Python and owns its handler:

```python
import logging.handlers

handler = logging.handlers.WatchedFileHandler("/var/log/agent/run.log", mode="a")
handler.setFormatter(logging.Formatter("%(message)s"))
log = logging.getLogger("agent")
log.addHandler(handler)
log.setLevel(logging.INFO)
```

If the writer is not Python, or the handler class is buried in a framework, the equivalent is a signal handler that closes and reopens the stream on `SIGHUP` (or `SIGUSR1`) plus a matching `postrotate` stanza in the logrotate configuration. That pattern is a recommendation from the mechanism in this article, not a measured arm: only `logging.FileHandler` and `logging.handlers.WatchedFileHandler` on CPython 3.12.3 were run.

## copytruncate: lines lost in the gap, and a hole that looks like a healthy file

`copytruncate` exists because so many programs cannot be told to reopen. The logrotate manual gives the reason: it "can be used when some program cannot be told to close its logfile and thus might continue writing (appending) to the previous log file forever", with the caveat about "a very small time slice between copying the file and truncating it, so some logging data might be lost".

The C arm reproduced that with an O_APPEND writer and a 20 ms gap, and it lost sequence numbers in every trial: 10 lines in five trials and 9 in five, at a measured 471.9-478.8 lines/s. The lost count equalled `gap_lines_written` exactly in all ten trials, and the lost sequence numbers were always the contiguous block starting at 201, the first line after the rotation trigger. The rotated copy held a complete 200-line snapshot because the copy happened before the gap; the path ended with 190-191 readable lines, all of them post-rotation. In the O_APPEND shape there was no NUL byte anywhere: the kernel repositions the offset to the new end of file before each write, so the bytes after the truncate are contiguous ([open(2) O_APPEND](https://man7.org/linux/man-pages/man2/open.2.html)).

The CA arm is the one that surprises operators. Same copy, same 20 ms, same truncate, but the writer opened its descriptor without `O_APPEND`, so it keeps its own offset across the truncate. Result in 10 of 10 trials: the file at the path ended at 33,836-33,859 bytes, which is the size of a perfectly healthy 400-line log, while 17,623-17,722 of those bytes were NUL and only 189-190 lines were readable. The pre-rotation history was gone from the live file and survived only in the copy. Allocated blocks tell the truth that the size hides: the path had 40 blocks allocated (20,480 bytes) for a 33,857-byte file, against 72 blocks (36,864 bytes) for the no-rotation control's file. Total footprint for the pair averaged 50,719 bytes, 49.9% above the control's 33,844, because a full copy of the pre-rotation log is on disk while the live file is simultaneously sparse.

For a JSONL audit log this is worse than losing lines, because the file still parses as a file. A reader tailing it gets a stream of NUL bytes, a JSON decoder raises on the first chunk, and a size-based monitor reports normal growth. The only cheap check is to read the first bytes rather than `stat` the size.

## The control

The N arm wrote 400 lines with no rotation at all: 400 lines at the path, 0 missing, 0 duplicated, 0 NUL bytes, 33,836-33,855 bytes, in 10 of 10 trials at 441.3-475.0 lines/s. That is the point of the control. The empty path in the R and F arms and the lost lines in the C and CA arms are artefacts of the rotation, not of the writer, the reader or the sequence reconstruction. A writer that loses nothing when left alone is a writer whose losses can be attributed to the rotation.

## The decision rule

Four rules follow from the rows, and each one is tied to a specific observation rather than to a general fear of logrotate.

First, for a long-lived agent, use a handler that reopens. `WatchedFileHandler` recovered in 10 of 10 trials here; `FileHandler` failed in 10 of 10. If the framework owns the handler, check its source for a `stat` and a reopen on emit, or wire `SIGHUP` to a reopen, before pointing logrotate at the file.

Second, do not use `copytruncate` for JSONL audit logs. It lost 9-11 lines in 20 of 20 trials across both writer shapes, and in the non-append shape it also produced a 17.6 KB NUL region at the head of a live file whose size looked correct. `create` with a reopen is strictly better than `copytruncate` with an unreopenable writer, and equal to it only when the writer genuinely cannot reopen.

Third, monitor the inode and the combined byte count, not the path's size. A rotation artefact shows up as a path inode change with the old inode still open. `stat -c '%i %s'` on the path before and after the rotation window, plus the sum of `log` and `log.1` sizes, distinguishes "quiet agent" from "writer moved to another inode" without reading a single log line.

Fourth, keep the rotated file under the same retention and compression policy as the live one, and verify that it is closed. A `.1` file with a live writer is not frozen, so a compression or deletion step that assumes it can safely rewrite it is operating on a moving target. This is a recommendation; compression was not measured.

## Limitations and what would change the conclusion

The fixture reproduces logrotate's file operations; it does not run `logrotate(8)`. Its state file, `postrotate` scripts, `delaycompress` and `compress` are out of scope, so any statement about logrotate's own timing or compression is documentation, not measurement.

The 20 ms gap is a fixture parameter chosen so the race is observable. Real copy-truncate windows are shorter, and the number of lines lost scales with write rate times gap length; 9-10 lines is what this fixture produced at roughly 450 lines/s, not a general loss rate.

One host, one filesystem, one writer thread per trial, no NFS, no container overlay, no multi-process writers, no `fsync` variants. The sparse-hole result depends on the filesystem supporting sparse files, which this one does; the allocated-block comparison would differ on a filesystem that does not.

Handler coverage is limited to `logging.FileHandler` and `logging.handlers.WatchedFileHandler` on CPython 3.12.3. Node.js `pino` or `winston`, Go `log/slog` and Rust `tracing` are not tested here and should be treated as documentation-only; if a framework's file sink reopens on inode change, the rename arm does not apply to it.

What would change the conclusion: a `FileHandler` configuration that reopened on rename would break the F arm; a copytruncate run that lost zero lines in ten trials would cut the copytruncate section; a non-append writer that produced no sparse hole would cut the NUL claim. None of those happened in these 60 trials, and the failure conditions were evaluated against the rows rather than assumed.

## Evidence

The run is reproducible from the published files: the fixture, the 60-row result JSON, the flat CSV, the per-condition verification counts and the method note.

- [rotation_fixture.py](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-log-rotation-open-fd-2026/scripts/rotation_fixture.py) - the stdlib-only fixture, all six arms
- [rotation-results.json](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-log-rotation-open-fd-2026/results/rotation-results.json) - meta, 60 per-trial rows, per-mode summary
- [rotation-trials.csv](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-log-rotation-open-fd-2026/results/rotation-trials.csv) - the same 60 rows, flat
- [verification.json](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-log-rotation-open-fd-2026/results/verification.json) - pass counts per pre-registered failure condition
- [METHOD.md](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-log-rotation-open-fd-2026/results/METHOD.md) - reproduction steps and explicit non-coverage

Related reading on this site: [where each coding agent keeps its logs before rotation](https://baeseokjae.github.io/posts/coding-agent-debug-logs-guide-2026/) covers the paths this article rotates; [the silent-generation watchdog](https://baeseokjae.github.io/posts/local-agent-stall-watchdog-2026/) covers the other kind of silence an operator has to distinguish from a dead agent; [the descriptor-exhaustion failure](https://baeseokjae.github.io/posts/agent-tool-file-descriptor-exhaustion-2026/) is the case with too many descriptors rather than one descriptor on the wrong inode; and [the nightly scheduler overlap](https://baeseokjae.github.io/posts/nightly-agent-scheduler-overlap-2026/) is the run shape that most often crosses a rotation boundary.
