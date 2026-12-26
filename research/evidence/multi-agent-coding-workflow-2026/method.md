# Reproducing the resume decision table

Files in this directory:

| File | What it is |
|---|---|
| `recovery-decision-table.md` | The worked decision table linked from the article. Each row names the cell that supports it and the cell it cannot support. |
| `recompute_recovery.py` | Recomputes every aggregate the article quotes from the two recorded fixtures, asserting each one. Deterministic. |
| `recomputed.json` | Byte-for-byte output of the script on 2026-12-25 UTC. Contains the input hashes, all cells, all 28 checks and the carried-forward limits. |

No trial was run for this page. The script re-aggregates two ledgers that were
already published with the two experiment articles; it does not re-execute either
harness.

## Run it

From the repository root:

```
python3 research/evidence/multi-agent-coding-workflow-2026/recompute_recovery.py --root .
```

Exit status 0 means the two input files matched their pinned SHA-256 and all 28
quoted cells agreed. Any mismatch prints a JSON error naming the input or the
check and exits 1. The report is printed on stdout; `--out <path>` also writes it
to a file. Output has sorted keys and no timestamps, so two runs over the same
inputs produce identical bytes and `recomputed.json` can be hash-pinned.

## Inputs (not copied here, not re-published)

| Dataset | Path in this repository | Rows | SHA-256 |
|---|---|---|---|
| In-process retry ledger | `research/evidence/agent-tool-retry-duplicate-side-effects-2026/ledger.csv` | 650 | `9c0ce280f00d69cdc80f088af36653e28c66b93efa00e6697492229e955c8ccd` |
| Restart matrix | `research/evidence/agent-crash-restart-step-replay-2026/matrix.csv` | 84 | `03fb9258eb1ce94f310a7aab6f4870c4b4f4aabe8e48d6924194029f21f25c9c` |

The pinned hashes are in `EXPECTED_INPUTS` in the script. A changed upstream
ledger fails the run rather than silently producing new numbers: to accept a
changed dataset you must edit the pin and re-check the article by hand. The
originals stay where they were published; duplicating them here would create two
copies that can drift.

## What the checks cover

- Retry fixture, post-commit stall (`a_blind_new_key` / `timeout_after`): 50/50
  trials duplicated, 100 committed effects for 50 calls.
- Retry fixture, pre-commit stall (`timeout_before`): 0/50 duplicate, 0 effects.
- Persisted-key policies after the commit: `b_reuse_key` 0/50, `c_arg_hash_dedupe`
  0/50 (identical arguments only).
- No-retry control: 0/50 duplicate, 50 effects from 50 calls, 1.0 attempt.
- Context cost in characters: 1,920 first attempt, 5,640 with one retry. Not
  tokens, not price.
- Restart matrix: `done_first` and `no_journal` 5/5 duplicate at K1 and K2;
  `intent_first` and `intent_reconcile` 0/5; `intent_reconcile` 15 POSTs over 5
  trials (3 per trial) against 20 (4 per trial) elsewhere.

The claim that every kill landed on step 1 is not in either CSV. It comes from
the restart harness itself: `research/evidence/agent-crash-restart-step-replay-2026/harness.py`
line 23 declares `KILL_STEP = 2  # unused: no code path reads it; every kill lands
on step 1`. That is a source-code observation about the fixture, and it is why
K1 and K2 realise one post-commit ordering rather than four distinct ones.

## What this does not establish

Single host, loopback HTTP, SQLite, one client process. No vendor endpoint, load
balancer, multi-region retry path or monetary cost is characterised.
Concurrent multi-worker resume, key expiry, key-store loss, non-idempotent
servers, truncated journals and a kill during the resume path were not tested.
The reconcile policy was exercised only where the effect was already committed,
so no cell shows a resolved in-flight pre-commit kill.

## Privacy

Both aggregate inputs are first-party loopback fixture data: synthetic ticket
IDs, status codes, attempt counts and character counts. Nothing here contains a
credential, token, `.env` value, personal name, customer record, external host or
host-identifying path. The files in this directory are safe to publish as
first-party artifacts; the two upstream ledgers are not re-published from here.
