# Method: write-stage isolation and ownership regression suite

Run at 2026-12-10T11:28:39Z on the assigned Linux host (CPython 3.12.3), using
this process's own TMPDIR. The suite creates one run parent with
`tempfile.mkdtemp(prefix="scratch-suite-")` and removes every directory it
creates before exit; `leftover_dirs` in `suite-results.json` is empty.

Six checks, all in `run_suite.py`, importing the defensive helpers in
`scratch_layout.py`:

1. **Distinct private directories.** 8 threads each allocate a child under
   one run parent with `tempfile.mkdtemp(dir=run_parent)`, all report the same
   logical job `synthetic-job-0001` and a distinct attempt id, and then meet at
   a barrier of eight parties before any of them writes a result manifest.
   Recorded: directory name, mode, and whether the attempt's own manifest
   passes the ownership predicate.
2. **Ownership predicate.** A manifest is accepted only when both `job_id` and
   `attempt` match. Checks: own accepted; foreign attempt rejected; foreign job
   rejected; a manifest missing `attempt` rejected; `validate_result` raises
   `OwnershipError` for both foreign cases.
3. **Cleanup preserves peers.** Three attempt directories are created; one is
   removed with `remove_attempt`, which reads the owner marker first. The other
   two must still exist with readable manifests. A removal call carrying the
   wrong attempt id must raise and delete nothing.
4. **Publish by rename.** A reader thread continuously reads a public
   `result.json` while 200 successive 32 KiB payloads are written to a sibling
   staged name and renamed into place with `os.replace`. Every read must parse
   and carry the full payload; a read that lands before the first publish is
   recorded separately. Counts: reader samples, distinct payload cycles
   observed, malformed reads, final cycle.
5. **Reclamation refuses unproven ownership.** Four candidate directories for
   one attempt: no owner marker, a marker naming a different attempt, a fresh
   matching marker, and a matching marker with mtime set two hours in the past.
   `reclaim_stale(..., older_than_s=3600)` must return `refused:no-marker`,
   `refused:mismatch`, `refused:fresh` and `removed` respectively, and the three
   refused directories must survive.
6. **Directory name carries no authority.** A directory whose name starts with
   `attempt-60-` contains a manifest for `attempt-61`; validating it as
   `attempt-60` must raise.

Reproduce with:

    python3 research/evidence/agent-scratch-dir-collision-2026/run_suite.py

The process exits 0 only when all six checks pass and the run parent is empty.
`suite-results.json` is the verbatim stdout of the recorded run.

Limits: one host and one local filesystem, threads inside one process rather
than separate processes or hosts, no hostile same-UID process, no network
filesystem, no crash or SIGKILL injection, and synthetic manifests and payloads
only. The rename check measures name visibility, not durability: no fsync of
file data or the parent directory is performed. This is not a benchmark; the
0.314 s elapsed time is the suite's own wall clock on this host.
