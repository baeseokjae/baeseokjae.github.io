---
title: "Atomic Saves Kill the Watch: Why Your Agent's Edit Never Reaches the Reloader (2026)"
date: 2026-12-21T00:00:00+00:00
lastmod: 2026-12-21T00:00:00+00:00
tags:
  - inotify
  - file watching
  - atomic save
  - os.replace
  - agent workspace
  - ENOSPC
  - file descriptor limits
  - dev server reload
  - filesystem
  - reproducible fixture
description: "A 24-arm fixture on ext4 shows a file-path inotify watch dying on the first inode-replacing save in 6 of 6 arms while a directory watch survives 12 of 12, plus ENOSPC at 95,817 watches with 13 GB free and one IN_Q_OVERFLOW hiding 24,576 of 32,768 creates."
draft: false
schema: "schema-agent-file-watch-inode-swap-2026"
cover:
  image: /images/agent-file-watch-inode-swap-2026.png
  alt: 'Two-row table from the fixture: a file-path inotify watch under an inode-replacing save shows IN_IGNORED then zero registered watches and 6 of 6 arms dead, while a parent-directory watch on the same save shows IN_MOVED_TO with one watch held and 12 of 12 arms alive; below, an ENOSPC watch budget at 95,817 of 95,876 watches with 13 GB free and one IN_Q_OVERFLOW hiding 24,576 of 32,768 creates.'
  caption: 'Measured on ext4, kernel 7.0.0-1020-oracle, non-root · fixture output, not a vendor benchmark'
---

An agent saves a file, the watcher downstream says nothing, and the run reports success. That silence has two very different causes: in [A Stalled Local Agent Still Looks Healthy](https://baeseokjae.github.io/posts/local-agent-stall-watchdog-2026/) the silence is a slow model server — a 1,361-token prefill left an Ollama stream byte-silent for 77.98 s, and the fix is a longer timeout — while here the model is irrelevant, the bytes land correctly, and the kernel has already delivered the only event it will ever deliver. The distinction from the other direction is the same shape: two names sharing one inode keep one watch, so a hard-linked copy is still watched, but one name pointed at a new inode drops the watch entirely — and it is that second case that quietly disconnects reloaders. This post measures the second case on one host, four save modes, two watch shapes and three repeats per arm, and reports where the boundary actually falls.

One scoping sentence before anything else, because the title is broader than the measurement. Appending to a file does not kill a file-path watch, and rewriting a file in place does not kill it either. What kills it is a save that replaces the inode — the write-temp-then-rename pattern that editors, formatters, config writers and a great many agents use precisely because it is the safe way to save.

## The save is not the failure

`os.replace` is documented as a silent save: "If dst exists and is a file, it will be replaced silently if the user has permission." The same entry adds that "If successful, the renaming will be an atomic operation (this is a POSIX requirement)" ([the `os.replace` docs](https://docs.python.org/3/library/os.html#os.replace)). So a reader who suspects their agent of corrupting a file by saving it "unsafely" is looking at the wrong half of the problem. On disk, after the rename, the content is the new content, `stat` reports a fresh mtime, and `ls -l` looks exactly like a successful save. Nothing was lost.

What changed is which inode the pathname points at. The watcher's subscription was not to the pathname; it was to the old inode. In the fixture below, the replace arms alternated between two inode numbers on every write — 3224518 → 3224519 → 3224518 → 3224519 in `file/replace` repeat 1 — which is the ordinary behaviour of allocator reuse when a temp file is created and a target is unlinked per save. Each save hands the name to a different object. A watch on the name is a watch on whatever object held it at registration time.

That is the whole failure. It is not a race, not a slow filesystem, not a partial write, and not something a retry fixes: the fourth save produces exactly as many events as the third, which is none.

## What the kernel actually documents

Two man pages describe the pieces, and reading them together explains why the symptom is so quiet.

`inotify(7)` defines two watch-removal events. `IN_DELETE_SELF` means "Watched file/directory was itself deleted", and the page adds that "an `IN_IGNORED` event will subsequently be generated for the watch descriptor". `IN_IGNORED` itself means "Watch was removed explicitly (`inotify_rm_watch(2)`) or automatically (file was deleted, or filesystem was unmounted)" ([inotify(7)](https://man7.org/linux/man-pages/man7/inotify.7.html), Linux man-pages 6.20). The word "automatically" is doing all the work: the kernel removes the watch without any call from the watcher, and the only notification is an event that a watcher may never print.

`inotify_add_watch(2)` says what the watch is keyed to: "A successful call to `inotify_add_watch()` returns a unique watch descriptor for this inotify instance, for the filesystem object (inode) that corresponds to path. ... If the filesystem object was already being watched (perhaps via a different link to the same object), then the descriptor for the existing watch is returned" ([inotify_add_watch(2)](https://man7.org/linux/man-pages/man2/inotify_add_watch.2.html)). Two consequences follow directly. First, the subscription is to an inode, not to a path, so replacing the inode under a path is invisible to `inotify` as "the same file changed". Second — and this is why hard links behave differently from renames — two names for one inode share one watch, so a snapshot made by hard-linking a tree stays watched while a snapshot made by copying it does not.

Nothing in either page is an implementation detail you can opt out of. A watcher that registers a file path has exactly one inode of coverage, and the safe-save pattern destroys that coverage on the first save.

## The fixture: 24 arms, four save modes, two watch shapes

The harness is [`fixture.py`](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-file-watch-inode-swap-2026/fixture.py): Python standard library only, libc `inotify` reached through `ctypes` (`inotify_init1`, `inotify_add_watch`, `read`), no third-party packages, no network at run time. That constraint is not aesthetic — `inotifywait`, `fswatch` and `watchman` are absent on this host, and a fixture that depends on one of them measures that tool as much as the kernel.

Each arm uses a fresh directory holding one target file, `config.yaml`, and runs four writes in sequence, recording per event the mask set, the name and the rename cookie, plus whether anything at all was delivered on each write. Liveness is read from `/proc/self/fdinfo/<fd>` as the count of `inotify wd:` lines — a read-only probe, which matters for a reason covered below.

Four save modes:

| mode | what it does |
|---|---|
| `append` | `open(path, "a")`, write, `fsync` |
| `replace` | write `.tmp-save` in the same directory, `fsync`, `os.replace(tmp, path)` |
| `unlink_create` | `os.unlink(path)`, then create and write |
| `truncate_in_place` | `open(path, "r+")`, `truncate(0)`, rewrite, `fsync` |

Two watch shapes: `inotify_add_watch` on the target path, and on the parent directory. Mask: `IN_MODIFY | IN_ATTRIB | IN_CLOSE_WRITE | IN_CREATE | IN_DELETE | IN_MOVED_FROM | IN_MOVED_TO | IN_DELETE_SELF | IN_MOVE_SELF`. Three repeats per cell, four writes per arm: 24 arms, 96 writes.

Host for every number below, as recorded at 2026-12-21T07:06:11Z: kernel `7.0.0-1020-oracle`, Python 3.12.3, uid 1001 (non-root), `ext4` on `/` mounted `rw,relatime,discard,errors=remount-ro,commit=30`, 13 GB free of 96 GB. The unedited output is [`raw-2026-12-21.json`](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-file-watch-inode-swap-2026/raw-2026-12-21.json) and the run procedure is [`method.md`](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-file-watch-inode-swap-2026/method.md); both are published with this article.

## What the fixture measured

Every row below is three repeats, and the three repeats agreed exactly.

| watch shape | save mode | events on write 1 | writes 2–4 | watches registered after |
|---|---|---|---|---|
| file path | `append` | `IN_MODIFY`, `IN_CLOSE_WRITE` | delivered | 1 |
| file path | `truncate_in_place` | `IN_MODIFY`, `IN_CLOSE_WRITE` | delivered | 1 |
| file path | `replace` | `IN_ATTRIB`, `IN_DELETE_SELF`, `IN_IGNORED` | **nothing** | **0** |
| file path | `unlink_create` | `IN_ATTRIB`, `IN_DELETE_SELF`, `IN_IGNORED` | **nothing** | **0** |
| parent dir | `append` | `IN_MODIFY`, `IN_CLOSE_WRITE` | delivered | 1 |
| parent dir | `truncate_in_place` | `IN_MODIFY`, `IN_CLOSE_WRITE` | delivered | 1 |
| parent dir | `replace` | `IN_CREATE`, `IN_MODIFY`, `IN_CLOSE_WRITE`, `IN_MOVED_FROM`, `IN_MOVED_TO` | delivered | 1 |
| parent dir | `unlink_create` | `IN_DELETE`, `IN_CREATE`, `IN_MODIFY`, `IN_CLOSE_WRITE` | delivered | 1 |

The two dead rows are the article. Both are the file-path watch under an inode-replacing save: 6 of 6 arms across both modes and all three repeats received `IN_ATTRIB`, `IN_DELETE_SELF`, `IN_IGNORED` on write 1 and zero events on writes 2, 3 and 4, with `/proc/self/fdinfo` reporting no registered watches after write 1. The in-place modes kept one watch and delivered on all four writes in 6 of 6 arms. The directory watch never lost a subscription: 12 of 12 arms delivered on all four writes with one watch registered throughout.

The leading `IN_ATTRIB` is worth naming rather than hiding, because it is not what a reader would predict from the documentation alone. On this ext4 instance the sequence begins with an attribute change — the target's link count dropping as the rename displaces it — before the self-delete and the ignore. It is an observed detail of this filesystem and this rename path; the portable part is `IN_DELETE_SELF` followed by `IN_IGNORED`, which is what the man page promises.

The directory watch's `replace` row also shows why a directory watcher has to do slightly more work than "any event means reload". One save produced five events, and the two that describe the actual save share a cookie: `IN_MOVED_FROM` on `.tmp-save` and `IN_MOVED_TO` on `config.yaml`, both carrying cookie 1229097 in repeat 1 (1229098, 1229099 and 1229100 on the three subsequent writes). A watcher that reloads on `IN_MODIFY` alone will fire on the temp file before the rename completes; a watcher that pairs the cookie knows the rename finished. Measured consequence, not stylistic preference: the same five-event burst arrived on every one of the three `dir/replace` repeats.

## Four ways a reader talks itself out of a dead watch

The reason this failure survives observability is that four ordinary checks all come back consistent with "nothing happened", and three of them are consistent with "everything is fine".

**The process is alive.** It is. The watcher's `read()` is not returning an error; it is blocking on a descriptor with no watches left, which is indistinguishable from a descriptor with watches and no activity. A process check, a `ps`, a supervisor heartbeat and a listening socket all pass.

**The mtime is new.** It is, because the save succeeded. Recency of the file says nothing about who is subscribed to it.

**The inode number is the same.** This one is the trap. In the `unlink_create` arms the fixture recorded *identical* inode numbers before and after every write, constant within each arm: 3224524 → 3224524 across all four writes in repeat 1, and 3224526 and 3224528 in repeats 2 and 3 — while `/proc/self/fdinfo` reported zero watches after write 1. The allocator handed the same inode number back to the file created moments after the unlink, so a monitor comparing `stat().st_ino` would report "unchanged" about a path whose subscription was already gone. Inode-number comparison is therefore necessary but not sufficient; it can only rule a watch *out*, never in. The `replace` arms behaved the other way, alternating two numbers on every save — 3224518/3224519 in the `file/replace` repeat 1 arm — so even the reuse behaviour is mode-dependent on the same filesystem.

**No events means no changes.** This is the inference the whole post is about. Under a dead watch, "no events" is a fact about the subscription and carries zero information about the file.

## The error string that points at the wrong subsystem

When a reader does hit an inotify limit, the message sends them somewhere else entirely. In the budget arm the fixture added watches on distinct empty paths until the call failed:

- `max_user_watches` read as 95,876 from `/proc/sys/fs/inotify/max_user_watches`
- `inotify_add_watch` succeeded 95,817 times, then failed after 3.154 s with errno 28, `ENOSPC`, strerror `No space left on device`
- at that moment `df -h` on the same directory reported 96G size, 84G used, 13G available, 88% use

`ENOSPC` is documented in [inotify_add_watch(2)](https://man7.org/linux/man-pages/man2/inotify_add_watch.2.html) as "The user limit on the total number of inotify watches was reached or the kernel failed to allocate a needed resource." Nothing about it concerns disk space, and a reader who follows the string to `df` finds 13 GB free and concludes the error is spurious.

The 59-watch shortfall is the second half of the same lesson: the budget is per real user ID, so the ceiling arrives early and is shared with everything else that user runs. This host was a desktop-class machine where the fixture was the dominant holder; on a busy machine with several editors and node processes open, an agent can be the process that fails while holding very few watches of its own, and the error it gets names no culprit. That attribution here is by subtraction and by the documented per-UID semantics — the other holders were not individually enumerated, so 59 is measured, and *which* processes held them is not.

The same page, read together with [`proc_sys_fs_inotify(5)`](https://man7.org/linux/man-pages/man5/proc_sys_fs_inotify.5.html), also says what happens when the queue fills: `max_queued_events` caps the events queued to one instance, and "Events in excess of this limit are dropped, but an `IN_Q_OVERFLOW` event is always generated."

## Two more ways the kernel stops reporting

| arm | configured limit | what happened | what the reader saw |
|---|---|---|---|
| watch budget | `max_user_watches` 95,876 | 95,817 watches added, then `ENOSPC` | `No space left on device`, 13 GB free, 3.233 s |
| event queue | `max_queued_events` 16,384 | 32,768 files created with no reads in 1.185 s | 16,384 events retained, one `IN_Q_OVERFLOW` with `wd` −1, 24,576 creates never reported |

The queue arm is the more dangerous of the two, because it is not silent — it is *nearly* silent, which is worse: one event among sixteen thousand. Thirty-two thousand files were created inside a watched directory with nothing draining the descriptor. The instance retained exactly 16,384 events — 8,192 `IN_CREATE` plus 8,192 `IN_CLOSE_WRITE`, the two events this mask yields per file — and then emitted a single `IN_Q_OVERFLOW` with `wd` of −1. Twenty-four thousand five hundred and seventy-six creates, 75% of the burst, were never reported. The events that survived were the earliest files, `q000000` through `q008191`.

So the loss is counted in events, not files: with this mask each file costs two queue slots, and a create-only mask would have covered roughly twice as many files before overflowing. That ratio is a property of the mask, and this arm is a worst case by construction — no reads at all during the burst. Neither limit was manipulated: both were read at their defaults, because the run was non-root, so both arms are observed-at-default rather than driven to a configured edge. `max_user_instances` was 128 on the same host.

## A watcher contract the measurements support

Six rules, each tied to something measured above rather than to taste.

1. **Watch directories, not files.** 12 of 12 directory arms survived all four save modes; the file-path watch survived only the two modes that do not replace the inode. A directory watch is the only shape in this matrix with no failing row.
2. **Pair `IN_MOVED_FROM` and `IN_MOVED_TO` by cookie.** The rename is only complete at the second event; cookie 1229097 is what identifies the pair. Reload on the pair, not on the temp file's `IN_MODIFY`.
3. **Re-add on `IN_IGNORED`, and treat it as an alarm.** If you must watch a file, `IN_IGNORED` is the kernel telling you the subscription is over. `inotify_rm_watch` is not the only path to it, and the automatic path needs no permission from you.
4. **Treat `IN_Q_OVERFLOW` as data loss, not a lull.** One event, `wd` −1, 24,576 unreported creates behind it. The correct response is a full re-scan of the watched tree, not a wait.
5. **Prove liveness with a canary write or an `fdinfo` read, never with `inotify_add_watch`.** This one is a bug the fixture itself had: an earlier revision probed liveness by calling `inotify_add_watch` again, and that call *re-registers* the watch, silently resurrecting the dead subscription and contaminating writes 2–3 of the affected arms. The contaminated revision is preserved in `method.md` rather than deleted, because the failure is the point: a liveness probe that repairs the thing it is testing is the most expensive kind of green check. The recorded run uses the read-only `/proc/self/fdinfo` count instead.
6. **Compare inode numbers only alongside an independent check.** `unlink_create` returned the same inode number on both sides of a save that killed the watch. Equality of `st_ino` cannot establish that a subscription is intact; it can only establish that the name now points somewhere different.

## The harness rule: hash after writes, never infer from silence

A pipeline like this blog's own has a cheaper option than fixing every watcher: stop treating a silent watch as evidence. After a write phase, hash the tree and compare the digests. That is a positive observation of the bytes on disk, it costs one pass, and it cannot be fooled by an unregistered watch, an inode swap, a queue overflow or a per-UID budget that filled up between the editor starting and the save landing. "Unchanged" then means "the hashes match", which is a claim about the filesystem rather than about a descriptor.

The same reasoning scales down to a single file: if a downstream step must run only when content actually changed, hash the content. A reloader that reloads on `IN_MOVED_TO` regardless of content is merely wasteful; a reloader that reloads on nothing because its watch died is wrong, and the two are indistinguishable from the outside.

## What this does not measure

One filesystem and one kernel: `ext4` on `7.0.0-1020-oracle`. `overlayfs` (the usual container root), NFS, CIFS, 9p and FUSE were not exercised, and rename and watch semantics are exactly the kind of thing a network or union filesystem can change. The claim this article supports is that inode-replacing saves kill a file-path watch on ext4; if your workspace lives on overlayfs, that is a boundary to test, not a fact to inherit.

Both kernel limits were observed at their defaults, not configured by the fixture, so the `ENOSPC` and overflow arms describe what a default host does rather than the edge of a tuned one. No third-party watcher was run — `inotifywait`, `fswatch` and `watchman` are absent here — so nothing below should be read as a bug report against a named tool's reloader; what is measured is what the kernel delivers to any inotify-based watcher. And no editor, dev server or indexer was put in the loop: the stale-index and yesterday's-content consequences follow from the measured absence of events, not from an end-to-end run of such a tool.

For the writer-side mirror of this problem — where the descriptor keeps writing and the bytes go somewhere nobody is looking — see [Your Agent's Log Vanished at Rotation](https://baeseokjae.github.io/posts/agent-log-rotation-open-fd-2026/). For the limit that fails with the wrong errno in a different namespace, `EMFILE` on the agent's own descriptors rather than `ENOSPC` on watches, see [Too Many Open Files](https://baeseokjae.github.io/posts/agent-tool-file-descriptor-exhaustion-2026/). Both are adjacent, and neither covers a subscription the kernel removed without telling anyone.

The fixture, its method and its raw output are published with this article under `research/evidence/agent-file-watch-inode-swap-2026/`; the derived numbers used above are also collected in [`summary.json`](https://raw.githubusercontent.com/baeseokjae/baeseokjae.github.io/main/research/evidence/agent-file-watch-inode-swap-2026/summary.json).
