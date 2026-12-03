---
title: "Agent Crash Recovery: Why a Restarted Loop Repeats the Step"
date: 2026-12-03T05:54:00+00:00
description: "An 84-run crash fixture on one host: resuming from a completed-step transcript or a done-first journal duplicated the interrupted write in 5 of 5 post-commit kills, while a key written before the call duplicated 0 of 5. Includes the reconcile comparison, the harness limits and a recovery checklist."
draft: false
tags:
  - agent crash recovery
  - agent restart idempotency
  - exactly once tool call restart
  - durable agent journal
  - duplicate side effects after restart
  - checkpoint and replay agent loop
  - local agent durability test
schema: schema-agent-crash-restart-step-replay-2026
cover:
  image: /images/agent-crash-restart-step-replay-2026-presentation.png
  alt: "Diagram of the fixture timeline: the agent writes an intent record, sends the tool call, the effect ledger commits, and only then the done record is written. Four kill markers sit on that line. K1 and K2 both kill after the commit and before the done record, and both produced 5 of 5 duplicate effects when the restarted loop minted a fresh key; K3 and K4 produced none. A key persisted before the call produced 0 of 5 duplicates at all four points."
  caption: "One fixture, 84 runs: the two post-commit kills duplicated under a fresh key and not under a persisted one. K1 and K2 realize the same durable ordering and differ only in delay. Derived from the run matrix described in the article."
  relative: false
  hidden: false
images:
  - /images/agent-crash-restart-step-replay-2026-presentation.png
lastmod: 2026-12-03T06:04:39+00:00
---

An agent loop files a ticket, posts a review comment, or writes a memory row, and then the process dies: OOM kill, deploy, container restart, closed laptop. The loop comes back and resumes from whatever it persisted, usually the transcript of completed steps. Nobody in that loop can tell whether the interrupted step will run a second time, be skipped, or be retried into a duplicate. The decision is not in the retry wrapper. It is in where the durable record sits relative to the side effect, and in whether the idempotency key outlives the process that minted it.

This article measures that decision. A three-step ticket-filing agent talks to a local effect server backed by SQLite, kills itself at a named point, and a controller resumes it. Four journal policies run against four kill points, 5 trials each, plus four clean controls: 84 runs in 65 seconds on one host. The driver is a local 0.5B model that emits the tool-call JSON once; the same three validated calls are replayed in every trial, so the model is the call emitter, not the subject.

## Where the retry measurement stopped

The question is not whether a retry inside a live process can duplicate. A previous measurement on this site answered that with 650 fault-injection trials and then named its own boundary in print: "Retries stop at four attempts, so nothing here says what happens across a process restart, and the argument-hash policy only covers retries that send identical arguments" ([agent-tool-retry-duplicate-side-effects-2026](https://baeseokjae.github.io/posts/agent-tool-retry-duplicate-side-effects-2026/)). That is the line this test begins from. A timeout is survivable; process death is the harder case, because the retry wrapper itself is gone and the new process starts with only what reached durable storage.

Process death is also not a graceful shutdown. The kill harness uses SIGKILL, which the Linux signal page defines as a signal that "cannot be caught, blocked, or ignored" (https://man7.org/linux/man-pages/man7/signal.7.html). No cleanup handler runs, no buffer is flushed, and the order in which two writes reached disk is the only thing that survives.

## Two durable things, four places to die

The fixture separates two durable stores on purpose. The effect store is a SQLite ledger whose composite primary key is `(trial, key)`: a row is the effect, and the key is the idempotency key that the client sent. SQLite enforces that primary key, so a second insert with the same pair is ignored. The agent's own journal is a separate file, written with a temp-file-plus-rename so a single record is never half-written. Those are two commits, not one. SQLite's own definition of atomic commit is scoped to a single transaction: "Atomic commit means that either all database changes within a single transaction occur or none of them occur" (https://www.sqlite.org/atomiccommit.html). Writing the effect and writing the journal are two transactions in two stores, and a crash can land between them.

That gives four labelled kill points. In the run as executed, all four land on step 1: the worker always starts its loop at step 1, and although the harness declares a `KILL_STEP` constant, no code path reads it, so each kill fires on the first step and steps 2 and 3 complete only after the resume.

- `K1_precommit` — the harness name, but not a pre-commit kill as realized. The client sends the request and the server holds the commit for 900 ms; `post()` blocks until that commit returns, and the worker kills itself 250 ms after the response. The effect is already committed when the process dies, so this cell is a delayed post-commit kill.
- `K2_after_commit` — the server committed and responded; the worker dies immediately after the response, before writing any client record. The same durable ordering as K1, without the 250 ms gap.
- `K3_after_intent` — the intent record is written; the tool call has not been sent.
- `K4_after_done` — the done record is written; the tool result has not been surfaced.

Because K1 and K2 realize the same ordering, the matrix covers three distinct orderings, not four. A genuine in-flight pre-commit kill — a SIGKILL while the request is still uncommitted at the server — was not achieved in this fixture, so no cell here observes a step whose effect outcome was unknown at the moment of death.

The four client policies differ only in what they persist and in which key they use after the restart:

- `no_journal` — resume from the completed-step transcript; the retry mints a fresh key.
- `done_first` — append a completion record after the effect; the retry mints a fresh key.
- `intent_first` — write `{step, key, intent}` before the call, mark done after; the retry reuses the persisted key.
- `intent_reconcile` — the same write-ahead record, plus a ledger read by key on start; if the effect is already there, mark done without re-executing.

A duplicate is a fourth ledger row where three steps were expected. A lost step is a missing step id. Both are read back from the database after the controller finishes, not inferred from the client's log.

## What the 84 runs showed

| Policy | K1 duplicates | K2 duplicates | K3 | K4 | POSTs per trial at K1/K2 |
|---|---|---|---|---|---|
| `no_journal` | 5/5 | 5/5 | 0/5 | 0/5 | 4 |
| `done_first` | 5/5 | 5/5 | 0/5 | 0/5 | 4 |
| `intent_first` | 0/5 | 0/5 | 0/5 | 0/5 | 4 |
| `intent_reconcile` | 0/5 | 0/5 | 0/5 | 0/5 | 3 |

No policy lost a step in any fault cell, and the four clean controls each produced exactly three rows across steps 1, 2 and 3. The duplicate column splits cleanly: every policy that minted a fresh key on resume duplicated at both post-commit kills, and every policy that reused a persisted key duplicated nowhere. The K1 and K2 columns are one ordering measured twice, with and without the 250 ms gap, and they agree in every policy.

## The kill after the commit is the one that duplicates

K1 and K2 are the same failure seen twice. In both, the effect server had committed the row and returned a response before the SIGKILL; what died unrecorded was the client's knowledge of it. The step-1 row was already present in the ledger when the controller looked in every trial of both cells. A restarted loop that resumed from its own completed-step list found no step 1, re-ran it, and with a fresh key the server had no reason to refuse the second write. The duplicate is not an artefact of a slow server: it is what happens when the only durable record of a confirmed effect is the transcript that never got written.

This is the ordering problem that server-side idempotency guidance describes from the other side. Amazon's guidance is to "incorporate a unique caller-provided client request identifier into our API contract" and to make "the process that combines recording the idempotent token and all mutating operations related to servicing the request" one "atomic, consistent, isolated, and durable (ACID) operation" (https://aws.amazon.com/builders-library/making-retries-safe-with-idempotent-APIs/). That protects a retry only if the caller sends the same identifier. Stripe's contract is the same shape: "A client generates an idempotency key, which is a unique key that the server uses to recognize subsequent retries of the same request" (https://docs.stripe.com/api/idempotent_requests). A key held only in the memory of the process that died is not a client-generated key for this purpose; it is a new operation with a new key.

The write-ahead record is the agent-side half of the same idea, and it is the ordering PostgreSQL's WAL uses: changes to data files "must be written only after those changes have been logged" (https://www.postgresql.org/docs/current/wal-intro.html). Here the "log" is the agent's own journal, not the effect store's WAL, and the fixture writes the intent — step, key, arguments — before the call, then marks it done after the response. An intent found on restart with no done record is neither success nor failure; it is an unknown outcome with a known key, which is the state a correct retry has to be built from. This fixture never produced that state — its kills either preceded the call or followed a commit the client had already been told about — so the rule is stated as a consequence of the ordering, not as a measured result.

## Reconcile buys a request, not correctness

`intent_reconcile` produced exactly the same duplicate counts as `intent_first` at every kill point. The difference is the POST count at the two post-commit cells: three posts per trial instead of four, because the read-back found the committed effect and skipped the redundant request. On a store that deduplicates correctly, that is a latency and load saving, not a correctness fix — the reused key was already turning the second write into a no-op. Read-back becomes load-bearing when the store may not deduplicate, when keys can expire, or when the effect endpoint has no key contract at all. Those cases were not measured here.

The contrast with a workflow engine is instructive: Temporal persists a workflow execution event history "so that if there is a failure, the SDK Worker is able to Replay the execution and resume where it left off" (https://docs.temporal.io/encyclopedia/architecture/temporal-sdks). The durable history is the product, not a side file the agent remembers to write. A loop that keeps a transcript only of completed steps is running a weaker version of the same idea, and the weak point is exactly the step whose outcome is unknown.

## A recovery checklist for an existing loop

1. Persist the idempotency key before the call, never after it. If the key is minted in the retry path, the restart cannot reuse it.
2. Treat a persisted intent with no done record as unknown, not failed. Do not delete it and do not mint a new key for the same step.
3. On start, read the effect store by key before re-executing. That is cheap when it succeeds, and it is the only signal available when the store is not perfectly idempotent.
4. Never let the journal key expire before the intent does. A key with a shorter lifetime than the retry window turns a deduplicated retry back into a new operation.
5. Bound intent lifetime and alert on orphans. An intent that is days old is either a stuck workflow or a bug, and both need a human.
6. Keep the two writes in a known order even when they cannot share a transaction. Ordering is what makes the unknown state detectable at all.

## What this fixture does not show

One host, one local model as the call emitter, one effect server on loopback, three steps, 5 trials per cell. Every kill lands on step 1; the harness's `KILL_STEP` constant is declared but never read. K1 and K2 realize the same post-commit ordering, and no cell achieved a genuine in-flight pre-commit kill, so this fixture says nothing about a step whose effect outcome is still unknown at the moment of death — the reconcile policy was exercised only where the effect was already committed. The K1 delay is an instrument for determinism, not a model of production latency. The journal and the effect store are separate SQLite databases — the point of the ordering question, but also a design choice; a shared-transaction loop was not measured. Key expiry, key-store loss, non-idempotent servers, truncated journals, and a kill during the resume path itself were not tested, so the zero lost steps here is a property of this fixture, not a general guarantee. Context cost is reported in characters, not tokens, and no monetary cost is claimed.

The harness, the 84-row matrix and the raw ledger are in the evidence directory for this article, sanitised of credentials and host-identifying data: [harness.py](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-crash-restart-step-replay-2026/harness.py), [matrix.csv](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-crash-restart-step-replay-2026/matrix.csv), [matrix.json](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-crash-restart-step-replay-2026/matrix.json) and [effects.db](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-crash-restart-step-replay-2026/effects.db). The related determinism question — whether the same call repeats inside one session — is measured separately in [agent-tool-call-repeatability-2026](https://baeseokjae.github.io/posts/agent-tool-call-repeatability-2026/), and what a store does with a row after it is written is covered in [agent-memory-write-visibility-window-2026](https://baeseokjae.github.io/posts/agent-memory-write-visibility-window-2026/).
