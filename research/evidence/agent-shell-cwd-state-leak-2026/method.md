# Method: agent-shell-cwd-state-leak-2026

Deterministic stdlib fixture, no model, no network, no GPU. Run from any scratch dir:

    python3 run_fixture.py out

It builds `ws/root` (git repo) with a nested repo at `pkg/`, runs one fixed 10-step
transcript in four harness shapes, three repetitions per arm, and writes
`out/raw-records.json`. Observed elapsed: about 3 s per full run. The canonical
records hold 120 step records (4 arms x 3 reps x 10 steps) and nine deleted-cwd
probe commands: `pwd`, `ls` and a relative write in each of arms A, C and D, which
is 27 probe records across the three repetitions. Arm B has no probe block.
Fixture directory at completion: 147960 bytes (limit 64 MiB).

Arms:
- A persistent `bash --noprofile --norc`, commands on stdin, output to per-step
  files, effective cwd read from `/proc/<pid>/cwd`.
- B per-call `subprocess.run(bash -c cmd, cwd=ROOT)`.
- C per-call with a harness-tracked cwd: a standalone `cd X` updates the cwd of the
  next call (the shape documented for Claude Code's Bash tool); commands run with
  that cwd.
- D persistent shell that executes each command in a subshell which first `cd`s to
  the workspace root, so a `cd` cannot affect the next call.

Per step recorded: effective cwd, exit code, stderr byte count and first line,
stdout, `pwd` output where asked, files new since the previous step, git HEADs of
both repos, and which HEAD moved. After the transcript: `git status --short` for
both repos. Then an out-of-band probe in each arm that keeps a cwd: the shell
enters `pkg`, `pkg` is deleted, and `pwd`, `ls`, and a relative write are run, so
nine probe commands in the canonical records.

Determinism controls: `GIT_AUTHOR_DATE`/`GIT_COMMITTER_DATE` pinned to
2026-01-02T03:04:05+0000; commits made both by the fixture and by the transcript
inherit those variables; `python3 -E -B` so PyPI/site env and `.pyc` mtimes cannot
change the tree. Three repetitions per arm produce byte-identical records in all
four arms. Two early runs failed this check because a `.pyc` entered the commit
tree (arm B/D) and were discarded; only the last, deterministic run is retained.

Scope limits: synthetic two-repo layout; one host, one Python and git version (in
`env.txt`); the deleted-directory step removes the directory out of band; the
environment-variable arm from the selection was not rerun locally.
