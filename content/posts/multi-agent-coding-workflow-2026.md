---
cover:
  alt: 'Recovery decision cover: a retry that mints a new key duplicated 50 of 50 trials; after a restart a fresh key duplicated 5 of 5 and a persisted key 0 of 5'
  image: /images/multi-agent-coding-workflow-2026.png
  relative: false
date: 2026-06-01 02:41:10+00:00
lastmod: 2026-12-25T16:05:00+00:00
description: 'A stalled worker either repeats a committed side effect or replays a finished step. A worked checklist from a 650-trial retry fixture and an 84-run restart matrix.'
draft: false
schema: schema-multi-agent-coding-workflow-2026
tags:
- AI coding
- multi-agent
- idempotency
- crash recovery
- developer workflow
title: 'How to resume a multi-agent coding workflow safely'
---

A coding subagent stalls on the `POST` that files a review comment. Nothing comes back. You have two buttons — retry the call, or kill the worker and start it again — and they fail in opposite directions: a retry can repeat an effect the server already committed, while a restart can replay a step your own workflow already finished. The decision rests on one question: does a durable record of this call exist, and was it written before the request left? If you check only one thing, read the effect store under the original call key before pressing either button.

This page is that decision, worked as a table. The retry half comes from a 650-trial fault-injection fixture — [the in-process retry measurement that separates a stall before the commit from a stall after it](/posts/agent-tool-retry-duplicate-side-effects-2026/) — and the restart half from [the restart measurement where a completed-step transcript and a done-first journal both duplicated the interrupted write](/posts/agent-crash-restart-step-replay-2026/). Both are single-host loopback fixtures with SQLite, not vendor endpoints, and the last section says exactly what they cannot answer.

## Why a multi-agent workflow makes this harder

In a single-process agent, "resume" is a property of one loop and one transcript. Split the work across subagents and the transcript stops being the durable record: each subagent runs in its own context window with its own system prompt, tool access and permission rules, as [Claude Code's subagent documentation](https://docs.claude.com/en/docs/claude-code/sub-agents) describes. The orchestrator can see that a worker stopped, but it cannot see what the worker's tool call did at the server.

Durable-execution engines treat that history as the product — a Temporal application persists its execution history through an SDK ([Temporal SDK architecture](https://docs.temporal.io/encyclopedia/architecture/temporal-sdks)) — and the AWS Builders' Library makes the same assumption from the other side, putting the burden on "the controlling process to shepherd all decomposed services into a known good state" ([making retries safe with idempotent APIs](https://aws.amazon.com/builders-library/making-retries-safe-with-idempotent-APIs/)). An agent loop that stores only completed steps holds a weaker record than either.

Git worktrees do not close the gap. They isolate files and branches, which is why parallel implementation agents do not collide in the repository; they say nothing about a comment, a ticket, a deployment or a payment that landed outside it. The side effects that survive a crash are the ones outside version control, and those are the ones the resume decision is about.

## Two failure shapes that look identical

Both shapes present the same way: no response, a worker that may or may not be alive, and a step whose status you cannot see.

The first is a repeated side effect on retry. The process survives, the timeout fires, and the retry path mints a new request identity for what is logically the same call. In the 650-trial fixture the server held the commit for 0.35 s against a 0.12 s client timeout: when the stall followed the commit, a blind fresh key duplicated in all 50 trials and left 100 committed effects for 50 calls. When the timeout fired before the server began execution, the same policy duplicated in none of 50.

The second is a step replay after restart. Here the process is gone and the new one starts with only what reached durable storage. In the 84-run matrix the effect server had already committed the row and returned a response before the SIGKILL, so what died unrecorded was the client's knowledge, not the effect. A loop that resumed from its completed-step transcript, or from a journal that wrote the done record after the effect, duplicated in 5 of 5 trials at both post-commit kill points. Only a key persisted before the call turned the replay into a no-op: 0 of 5.

The external difference is invisible. The internal difference is the same in both cases: the durable key was minted after the effect instead of before it.

## The worked recovery checklist

| What you can observe | What it licenses | Measured evidence |
|---|---|---|
| Client timeout, worker alive, the retry path mints the key | Nothing. Retrying now will duplicate the committed effect; reconcile first | `a_blind_new_key`, post-commit cell: 50/50 duplicate, 100 effects |
| The failure arrived before the server began execution | Retry is safe for that call | `a_blind_new_key`, pre-commit cell: 0/50 duplicate, 0 effects |
| The original call id was persisted before the request and is reused | Repeat the call; the store returns the first result | `b_reuse_key` 0/50 and `c_arg_hash_dedupe` 0/50 after the commit |
| Worker died; the journal holds an intent record and no done record | Treat as unknown, not failed. Read the effect store by key before re-executing | `intent_reconcile` at K1/K2: 0/5 duplicate, 3 POSTs per trial |
| Worker died; the journal's done record was written after the effect | Still may duplicate — the kill can land between the two writes | `done_first` at K1/K2: 5/5 duplicate |
| No durable journal at all | Assume replay and duplicate, whatever the transcript says | `no_journal` at K1/K2: 5/5 duplicate |
| You refuse to retry and cannot read the store | Zero duplicates, but the effect may stand and the client stays blind | `d_no_retry`: 0/50 duplicate, 50 effects from 50 calls, 1.0 attempt |

The order of the six rules that follow from those rows matters more than any single one:

1. Persist the call key before the request, never in the retry path. A key minted after the stall cannot be reused by the retry, and a key minted by the restarted process cannot match the original call.
2. Treat an intent with no done record as unknown. Do not delete it and do not mint a new key for the same step; that is exactly the cell where `intent_first` and `intent_reconcile` held duplicates at 0 of 5.
3. Read the effect store by key on start, before re-executing. This is what `intent_reconcile` did to cut requests, and it is the only signal available when the store is not perfectly idempotent.
4. Never let the key expire before the intent does. A key lifetime shorter than the retry window turns a deduplicated retry back into a new operation, and neither fixture measured expiry.
5. Bound intent lifetime and alert on orphans. An intent that is days old is a stuck workflow or a bug; both need a human, not another automatic pass.
6. Keep the two writes in a known order even though they cannot share a transaction. The effect store and the journal are separate commits, and a crash between them is precisely why the unknown state exists — SQLite's own definition, that "either all database changes within a single transaction occur or none of them occur", is the guarantee you do not get across two stores ([SQLite atomic commit](https://www.sqlite.org/atomiccommit.html)).

The vendor contract is worth reading as the design you are imitating, not as a property you inherit. For API v1, Stripe saves the status code and body of the first request made with a given idempotency key once endpoint execution begins and returns that saved response to repeats, including `500` errors — the key is client-generated, and the stored response is what makes the repeat safe ([Stripe idempotent requests](https://docs.stripe.com/api/idempotent_requests)). `POST` and `PATCH` carry no protocol-level idempotency, and the header that would add it is still an Internet-Draft, `draft-ietf-httpapi-idempotency-key-header-09`, published 2026-11-21 and expiring 2027-05-25 ([IETF Idempotency-Key draft](https://datatracker.ietf.org/doc/html/draft-ietf-httpapi-idempotency-key-header)). Timeouts, retries and backoff are inherited by any resumed loop, but none of the three reports whether the effect landed ([AWS timeouts, retries and backoff](https://aws.amazon.com/builders-library/timeouts-retries-and-backoff-with-jitter/)).

## Where read-back helps and where it does not

Read-back on start is cheap and it reduced requests, not duplicates: `intent_reconcile` matched the persisted-key policy's zero duplicates but issued 3 POSTs per trial instead of 4. In that fixture the effect store already deduplicated by key, so the read-back was never load-bearing. It becomes load-bearing where the store may not deduplicate or where the key can expire — both of which are outside what was measured, and both of which are common in real multi-agent stacks, where the third-party API on the other end is the one writing the idempotency contract.

The same asymmetry applies to the no-retry option in the table. It produces zero duplicates because it issues no second request; the effect is still written and the client still does not know. That row is only safe with an out-of-band check of the store, which the retry fixture did not implement.

## What the fixtures cannot tell you

Both experiments run on one host against a loopback server backed by SQLite, with a single client process. Every kill in the restart matrix landed on step 1 — the harness declares a `KILL_STEP` constant and never reads it — so K1 and K2 realise one post-commit ordering rather than four distinct ones, and no cell achieved a genuine in-flight pre-commit kill. That means the hardest real case, a step whose outcome was unknown at the moment of death, was not observed; the reconcile policy was exercised only where the effect was already committed.

Also untested: concurrent resume of several workers against the same store, key expiry, key-store loss, non-idempotent servers, truncated journals, and a kill during the resume path itself. Context cost is reported in characters, not tokens — 1,920 characters on the first attempt against 5,640 with one retry — so no per-call price is asserted. Nothing here characterises a vendor endpoint, a load balancer or a multi-region retry path.

The checklist is therefore a decision procedure with measured cells behind each row, not a guarantee. The rule that survives both fixtures is narrow and portable: write the key before the call, treat intent-without-done as unknown, and make the resume path read the effect store instead of trusting the transcript.

The full table is published as a standalone file — every row lists the cell that supports it and the cell it cannot support, plus the recomputed totals and the carried-forward limits: [recovery-decision-table.md](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/multi-agent-coding-workflow-2026/recovery-decision-table.md). You can re-derive every number in it: [recompute_recovery.py](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/multi-agent-coding-workflow-2026/recompute_recovery.py) pins the SHA-256 of both upstream records, asserts all 28 quoted cells and emits a deterministic report, so running `python3 research/evidence/multi-agent-coding-workflow-2026/recompute_recovery.py --root .` from the repository root and getting exit status 0 means the table still matches the ledgers. Its output for this revision is [recomputed.json](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/multi-agent-coding-workflow-2026/recomputed.json), and [method.md](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/multi-agent-coding-workflow-2026/method.md) says which cells the script covers and which limits it cannot test. The 650-row retry ledger and the 84-run restart matrix it aggregates are the ones already published with the two experiments.

## Related

- [Why an in-process retry duplicates a committed effect](/posts/agent-tool-retry-duplicate-side-effects-2026/) — the 650-trial fixture behind the retry rows.
- [Why a restarted agent loop replays the step it already finished](/posts/agent-crash-restart-step-replay-2026/) — the 84-run matrix behind the restart rows.
