---
title: "Isolate Agent Scratch Directories and Verify Result Ownership Across Retries"
date: 2026-12-10T11:30:00+00:00
description: "Two concurrent attempts of one job need separate scratch directories and a provable link from each result to its attempt. A six-check Python suite on one Linux host: 8 concurrent attempts, 8 distinct 0700 directories, 0 malformed reads across 1,977 rename-published reads, and cleanup or reclamation refusing unproven ownership."
draft: false
tags:
  - agent scratch directory
  - concurrent agent runs
  - temp directory isolation
  - result ownership
  - atomic rename
  - agent harness reliability
  - agent infrastructure debugging
schema: schema-agent-scratch-dir-collision-2026
cover:
  image: /images/agent-scratch-dir-collision-2026-presentation.png
  alt: "Cover graphic titled 'Isolate the directory. Prove the result.' with three panels from a six-check run: 8 of 8 concurrent attempts got distinct 0700 directories, 0 of 1,977 reads were malformed while results were rename-published, and 3 of 4 stale candidates were refused while 1 proven owner was reclaimed; footer reads suite-results.json, 6/6 passed, 0.314 s, CPython 3.12.3 on Linux aarch64."
  caption: "Six synthetic checks on one Linux host. Every value is from suite-results.json: 8/8 concurrent attempts isolated in mode-0700 directories, 0 malformed reads across 1,977 rename-published reads, and 3 of 4 stale-reclamation candidates refused for unproven ownership."
  relative: false
  hidden: false
images:
  - /images/agent-scratch-dir-collision-2026-presentation.png
lastmod: 2026-12-10T12:07:21+00:00
---

An agent job is retried after a timeout while the first attempt is still finishing. Both attempts are legitimate: the scheduler cannot know the first is alive, and the work has to complete. If both were told to use `/tmp/<job-id>`, they now write into the same directory. One attempt overwrites the other's result, or cleanup at the end of the first deletes files the second is still writing. The published artifact may end up carrying one attempt's bytes under another attempt's job id, and nothing in the log names the directory as the cause.

This is not the same problem as running the same job twice. Scheduler deduplication decides how many executions should exist; this article is about what each execution is allowed to write into, and how a reader can tell which attempt produced a given result. It assumes two executions exist on purpose and asks what must be true for them to coexist without corrupting each other.

## What `mkdtemp` guarantees, and what it does not

CPython's documentation for `tempfile.mkdtemp` is unusually direct: it "creates a temporary directory in the most secure manner possible. There are no race conditions in the directory's creation. The directory is readable, writable, and searchable only by the creating user ID" (https://docs.python.org/3/library/tempfile.html). That is exactly the property two concurrent attempts need at the allocation step: neither can be handed the path the other received, and on POSIX the mode is 0700.

Two things it does not give you. First, uniqueness is not identity. A directory that was created securely can still contain a manifest written by a different attempt, or by a process that was handed the wrong path. Second, the same page says "The user of `mkdtemp()` is responsible for deleting the temporary directory and its contents when done with it". Allocation does not come with a cleanup boundary, and the high-level `TemporaryDirectory` helper warns that "cleanup is not robust against the tree being modified while it is removed" (same page). Two live attempts under one parent make exactly that modification normal.

So the directory name and its mode answer "did we collide at creation". They do not answer "does this result belong to me", and they do not decide what may be deleted.

## Run-owned parent, per-attempt child, manifest-bound result

The layout that the regression suite encodes has four rules:

1. One parent directory per logical run, created once with `mkdtemp`. Its path is the only shared state the attempts have.
2. One child per attempt, created with `mkdtemp(dir=run_parent)` and prefixed with an opaque attempt id. The id is validated against `[a-z0-9][a-z0-9._-]{0,63}` so it cannot escape the parent.
3. An `owner.json` marker inside the child, written before any work starts, naming the job and the attempt. It is written to a sibling partial name and renamed into place, so a reader never sees a half-written marker.
4. A `result.json` inside the child, naming the same job and attempt. Acceptance is a content check on that manifest, never an inference from the directory name.

The core helpers, condensed for reading. The full versions in `scratch_layout.py` also validate the attempt id, record the writer's pid, and refuse a rename across filesystems:

```python
def allocate(run_parent, job_id, attempt_id):
    workdir = Path(tempfile.mkdtemp(prefix=f"{attempt_id}-", dir=run_parent))
    write_json_atomic(workdir / "owner.json",
                      {"job_id": job_id, "attempt": attempt_id, "created_at": time.time()})
    return workdir

def validate_result(workdir, job_id, attempt_id):
    manifest = read_json(Path(workdir) / "result.json")
    if manifest.get("job_id") != job_id or manifest.get("attempt") != attempt_id:
        raise OwnershipError(...)
    return manifest

def publish(staged, final):
    os.replace(staged, final)   # staged and final share a directory and filesystem
```

A publisher that has to expose a result writes a complete staged file in the attempt's own directory and renames it into the public name. A consumer that has to trust a result calls the validator before it reads anything else.

## Six checks on one host

The suite is `run_suite.py` with the helpers in `scratch_layout.py`. It ran on CPython 3.12.3, Linux 7.0.0-1020-oracle aarch64, Ubuntu 24.04.5 LTS, with all scratch data under the process's own TMPDIR. All six checks passed in 0.314 s; the run parent was empty at the end.

| Check | Observed |
| --- | --- |
| 8 concurrent attempts, same job id | 8 distinct directories, all mode 0700, 8/8 own manifests accepted |
| Ownership predicate | own manifest accepted; foreign attempt, foreign job and missing field rejected; 2/2 validator calls raised |
| Cleanup of one attempt | own directory removed, 2 peer directories intact with readable manifests; 2/2 mismatched removal calls refused |
| Publish by rename | 200 publish cycles of a 32 KiB payload, 1,977 reader samples, 120 distinct payload cycles observed, 0 malformed or partial reads |
| Stale reclamation | no marker, mismatched marker and fresh marker refused; the one stale matching directory removed |
| Directory name as authority | a directory named `attempt-60-*` holding an `attempt-61` manifest rejected |

The concurrency check starts eight threads that share one run parent and one logical job id, `synthetic-job-0001`, with a distinct attempt id each. Each thread allocates its own child, and each then waits on a barrier of eight parties before writing its result manifest: no thread publishes a result until all eight directories exist. The eight allocations therefore all happen under the shared parent before any result appears, and the eight manifest writes that follow are concurrent once the barrier releases them. The directories are unique, and the mode is 0700 in every case, which is the documented `mkdtemp` behaviour confirmed on this host rather than a new guarantee.

The test count matters less than what each assertion refuses to accept. The suite is a set of negative controls: a foreign attempt id, a foreign job id, a missing field, a wrong directory name, a missing owner marker, a fresh marker and a marker belonging to another attempt all have to fail closed.

## Ownership has to come from content

The most tempting shortcut is to derive ownership from the path. If the directory is called `attempt-00-…`, the result inside it must be attempt 00's, so the check becomes "does the filename match". The suite breaks that shortcut directly: a valid directory named for attempt 60 is given a manifest for attempt 61, and `validate_result` raises. The name is useful for humans reading `ls`; it is not evidence.

The validator can only reject mismatches it can see. If a writer stamps the wrong job id into its own manifest, no downstream check can recover the truth from that file. Provenance therefore has two halves: the attempt must generate its identity from its own allocation, and the consumer must compare, not assume. A hash of the result content recorded by the publisher would let a later reader detect a file swapped after publication, but that is a different control from the one tested here.

## Cleanup and reclamation must prove ownership first

The cleanup failure mode is a single line: `shutil.rmtree(run_parent)` at the end of an attempt. It would remove the peer attempt's directory too, and the peer's next write would fail against a path that no longer exists. The safe primitive is narrower. `remove_attempt` reads `owner.json` and refuses unless both fields match before it unlinks anything. In the suite, removing attempt 31 left attempts 30 and 32 intact, and calling removal on 30 or 32 with attempt 31's id raised twice without deleting either.

The `shutil.rmtree` documentation adds two limits worth knowing. It requires "path must point to a directory (but not a symbolic link to a directory)", and the symlink-attack-resistant implementation is only used where fd-based functions exist; `shutil.rmtree.avoids_symlink_attacks` reports which case applies (https://docs.python.org/3/library/shutil.html). A reclaimer that deletes a path chosen by a glob should therefore check `is_symlink()` and `is_dir()` itself instead of delegating that decision to the removal call.

Reclaiming directories left by a crashed attempt needs the same proof plus an age. The suite gives `reclaim_stale` four candidates for one attempt: a directory with no marker, one whose marker names a different attempt, a fresh matching one, and a matching one whose mtime was set two hours into the past. The first three are refused with distinct statuses; only the last is removed. The age test is what separates "the run is gone" from "the run is slow", and the marker test is what separates "my abandoned directory" from "someone else's live one".

This is the same retention trap that test frameworks document. pytest's `tmp_path` is "a temporary directory unique to each test function", and concurrent invocations are supported by configuring a unique base directory per run. But when `--basetemp` is set, "The directory given to `--basetemp` will be cleared blindly before each test run" (https://docs.pytest.org/en/stable/how-to/tmp_path.html). A harness that points that option at a directory shared with another live process has recreated the bug at the test-runner layer.

## Publishing by rename, without claiming durability

A result that appears under its final name should be either the previous complete file or the new complete file. POSIX gives that property to `rename()`: if the new name exists, "a link named new shall remain visible to other threads throughout the renaming operation and refer either to the file referred to by new or old before the operation began", and a failed rename other than `EIO` leaves the new name unaffected (https://pubs.opengroup.org/onlinepubs/9699919799/functions/rename.html).

The suite tests the reader's side of that promise. While 200 payloads of 32 KiB were staged and renamed into `result.json`, a reader thread parsed whatever it found. All 1,977 samples parsed and carried the full payload; none was truncated, and no read found the name absent. That is evidence about name visibility on this filesystem, not about durability. `rename` does not `fsync` the file data or the parent directory, so a crash can still lose a rename that a reader observed, and network filesystems may not offer the same semantics.

## What this suite does not cover

One host, one local filesystem, eight threads inside one process. Separate processes and separate hosts were not exercised, and no hostile same-UID process raced the fixture. There was no crash or `SIGKILL` injection, so the reclamation check used an mtime two hours old rather than a real orphaned run. Network filesystems, Windows and macOS were not tested. pytest's behaviour is quoted from its documentation, not re-run here, and no pytest version is pinned. The 0.314 s figure is this suite's own wall clock, not a benchmark, and it says nothing about how a real run scales. The reader sample count depends on scheduler timing rather than on the code under test: 1,977 is the count recorded for the 2026-12-10T11:28:39Z run in `suite-results.json`, one observation from this host, not a repeatable constant.

The suite is also deliberately not a race demonstration. It does not publish code that writes one attempt's bytes into another attempt's result, and it does not try to make a foreign result pass validation. Its job is to fail closed on the cases a well-behaved writer can hit.

## A checklist for an existing runner

1. Replace `/tmp/<job-id>` with `<run-parent>/<attempt-id>-<random>`, where the random suffix comes from `mkdtemp` and the parent is created once per run.
2. Write an owner marker and a result manifest that both name the job and the attempt; accept a result only after comparing both fields.
3. Publish only by renaming a complete staged file inside the same directory; never write into the public name in place.
4. Clean up with a function that proves ownership before it deletes, and never call recursive removal on the run parent while another attempt may be live.
5. Reclaim stale directories only with a matching owner marker and an age threshold; refuse symlinks and unreadable markers.
6. Log the attempt id and directory with the result. "Attempt 2 published to attempt-02-…" is a trace you can audit; a bare job id is not.

The execution-count half of the problem is separate: how many times the work was requested, and what a guard's on-disk state does after `SIGKILL`, is covered in [nightly-agent-scheduler-overlap-2026](https://baeseokjae.github.io/posts/nightly-agent-scheduler-overlap-2026/). If a replayed step inherits a directory it did not create, the ordering question belongs to [agent-crash-restart-step-replay-2026](https://baeseokjae.github.io/posts/agent-crash-restart-step-replay-2026/). Request identity is not file identity, which is why an idempotency key does not replace this namespace: see [agent-tool-retry-duplicate-side-effects-2026](https://baeseokjae.github.io/posts/agent-tool-retry-duplicate-side-effects-2026/). A run can exit 0 and still have validated the wrong file — [agent-tool-exit-status-false-success-2026](https://baeseokjae.github.io/posts/agent-tool-exit-status-false-success-2026/) — and a timeout can leave a child alive after its directory is gone, which is [agent-tool-timeout-orphan-process-2026](https://baeseokjae.github.io/posts/agent-tool-timeout-orphan-process-2026/).

## Evidence

The defensive helpers, the six-check suite, its recorded output and its method are published with this article:

- `scratch_layout.py` — https://github.com/baeseokjae/baeseokjae.github.io/blob/main/research/evidence/agent-scratch-dir-collision-2026/scratch_layout.py
- `run_suite.py` — https://github.com/baeseokjae/baeseokjae.github.io/blob/main/research/evidence/agent-scratch-dir-collision-2026/run_suite.py
- `suite-results.json` — https://github.com/baeseokjae/baeseokjae.github.io/blob/main/research/evidence/agent-scratch-dir-collision-2026/suite-results.json
- `suite-method.md` — https://github.com/baeseokjae/baeseokjae.github.io/blob/main/research/evidence/agent-scratch-dir-collision-2026/suite-method.md

`run_suite.py` is re-runnable on a CPU-only Linux host with Python 3.12 and no network or model access; it creates its scratch data under the process TMPDIR and removes it before exit. Every count in the table is read from `suite-results.json`, not estimated.
