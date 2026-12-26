# Resume decision table: multi-agent coding workflow

Worked decision table for [How to resume a multi-agent coding workflow safely](https://baeseokjae.github.io/posts/multi-agent-coding-workflow-2026/).

This is a re-aggregation of two recorded first-party fixtures, not a new experiment. No
trials were run for this page. Totals below were recomputed from the raw records on
2026-12-25T15:15:16Z and re-verified on 2026-12-25T16:00Z by `recompute_recovery.py` in this
directory, which pins both input hashes, asserts all 28 quoted cells and prints
`recomputed.json`. Run `python3 research/evidence/multi-agent-coding-workflow-2026/recompute_recovery.py
--root .` from the repository root; exit status 0 means every number below still matches the
records. `method.md` states what the script covers and what the fixtures cannot answer.

## Source datasets (unchanged bytes)

| Dataset | Path | Rows | SHA-256 |
|---|---|---|---|
| In-process retry ledger | research/evidence/agent-tool-retry-duplicate-side-effects-2026/ledger.csv | 650 | 9c0ce280f00d69cdc80f088af36653e28c66b93efa00e6697492229e955c8ccd |
| Restart matrix | research/evidence/agent-crash-restart-step-replay-2026/matrix.csv | 84 | 03fb9258eb1ce94f310a7aab6f4870c4b4f4aabe8e48d6924194029f21f25c9c |

Retry fixture: one ThreadingHTTPServer plus a SQLite effect ledger on loopback, 50 trials
per policy per fault mode, 0.12 s client timeout against a 0.35 s late reply, at most three
retries. Policies: a_blind_new_key, b_reuse_key, c_arg_hash_dedupe, d_no_retry.

Restart fixture: 4 journal policies x 4 labelled kill points x 5 trials plus 4 clean
controls, SIGKILL, local effect server, three-step ticket agent. All kills landed on
step 1; K1 and K2 realise the same post-commit ordering.

## Decision table

| Observed state | Action licensed | Cell that supports it | Cell it does not support |
|---|---|---|---|
| Client timeout, worker alive, key minted in the retry path | Reconcile before retrying; a retry will duplicate | a_blind_new_key / timeout_after: 50/50 duplicate, 100 effects | timeout_before: 0/50, 0 effects |
| Failure arrived before the server began execution | Retry that call | a_blind_new_key / timeout_before: 0/50 duplicate | timeout_after: 50/50 |
| Original call id persisted before the request, reused on retry | Repeat; the store returns the first result | b_reuse_key 0/50, c_arg_hash_dedupe 0/50 (identical arguments only) | non-identical retries, which were not measured |
| Worker died, intent record present, no done record | Unknown, not failed: read the effect store by key before re-executing | intent_first 0/5, intent_reconcile 0/5 at K1/K2 | any true pre-commit kill, which was never achieved |
| Worker died, done record written after the effect | May still duplicate: the kill can land between the two writes | done_first 5/5 at K1/K2 | K3/K4, where the effect had not been sent |
| No durable journal | Assume replay and duplicate | no_journal 5/5 at K1/K2 | nothing: the transcript is the only record and it is not durable |
| Retry refused, store not readable | Zero duplicates, effect may stand, client stays blind | d_no_retry: 0/50 duplicate, 50 effects from 50 calls, 1.0 attempt | silent success, indistinguishable without an out-of-band reconcile |

## Ordered rules derived from the table

1. Persist the call key before the request, never in the retry path.
2. Treat intent-without-done as unknown; do not delete it and do not mint a new key.
3. Read the effect store by key on start, before re-executing.
4. Never let the key expire before the intent does.
5. Bound intent lifetime and alert on orphans.
6. Keep the two writes in a known order even when they cannot share a transaction.

## Measured totals used in the article

- Retry, post-commit cell: a_blind_new_key 50/50 duplicate with 100 effects; b_reuse_key
  0/50; c_arg_hash_dedupe 0/50; d_no_retry 0/50 with 50 effects and 1.0 attempt.
- Retry, pre-commit cell: a_blind_new_key 0/50 duplicate, 0 effects.
- Restart: no_journal and done_first 5/5 duplicate at K1 and K2; intent_first and
  intent_reconcile 0/5; intent_reconcile issued 15 POSTs over 5 trials (3 per trial)
  against 20 (4 per trial) for the other policies; lost_steps 0 in every fault cell.
- Context cost: 1,920 characters on the first attempt, 5,640 with one retry. Characters,
  not billed tokens.

## Limits (carried forward, not inferred)

Single host, loopback, SQLite, one client process. Every kill landed on step 1 because the
harness declares KILL_STEP and never reads it, so no genuine in-flight pre-commit kill was
observed. Concurrent multi-worker resume, key expiry, key-store loss, non-idempotent
servers, truncated journals and a kill during the resume path were not tested. The
reconcile policy was exercised only where the effect was already committed. No vendor
endpoint, load balancer, multi-region retry path or monetary cost is characterised.
