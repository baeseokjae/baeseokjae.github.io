#!/usr/bin/env python3
"""Replay a recorded Responses API SSE stream and assert the function-call assembly rules.

Input: an SSE transcript (``event:`` / ``data:`` frames) in the wire format that
``POST /v1/responses`` with ``stream: true`` returns. The transcript ships with this
article and is SYNTHETIC: every id starts with ``synth`` and the payloads were built
from the field lists in OpenAI's streaming-event reference, not captured from a live
account. Replaying it checks parser behaviour only; it says nothing about model
behaviour, delta cadence, or account-level event availability.

Checks performed:
  1. every ``event:`` name equals the ``data.type`` field;
  2. ``sequence_number`` is strictly increasing across the whole stream;
  3. function-call argument deltas accumulate per ``item_id`` and, parsed as JSON,
     equal the ``arguments`` string carried by ``response.function_call_arguments.done``;
  4. the accumulated arguments equal the item in ``response.output_item.done`` and in
     the terminal ``response.completed`` payload;
  5. no individual delta fragment parses as complete JSON (the reason a parser must
     wait for ``.done``) - asserted on this fixture only;
  6. the stream ends with exactly one terminal event.

Usage:
  python3 parse_sse.py fixture-function-call.sse [--json report.json]
Exit code 0 means every check passed; 1 means at least one check failed.
"""

import argparse
import json
import platform
import sys
from pathlib import Path

TERMINAL = {"response.completed", "response.failed", "response.incomplete"}


def read_frames(path):
    """Yield (event_name, payload_dict) from an SSE transcript."""
    name, data = None, []
    for raw in Path(path).read_text(encoding="utf-8").splitlines():
        line = raw.rstrip("\r")
        if not line:
            if name is not None and data:
                yield name, json.loads("\n".join(data))
            name, data = None, []
        elif line.startswith("event:"):
            name = line[len("event:"):].strip()
        elif line.startswith("data:"):
            data.append(line[len("data:"):].lstrip())
    if name is not None and data:
        yield name, json.loads("\n".join(data))


def replay(path):
    frames = list(read_frames(path))
    checks = []
    failures = []

    def record(name, ok, detail):
        checks.append({"check": name, "passed": bool(ok), "detail": detail})
        if not ok:
            failures.append(name)

    record("frames_present", len(frames) > 1, f"{len(frames)} SSE frames parsed")

    mismatched = [i for i, (name, payload) in enumerate(frames) if payload.get("type") != name]
    record("event_name_matches_payload_type", not mismatched,
           "event: name equals data.type on every frame" if not mismatched
           else f"mismatched frame indexes: {mismatched}")

    seqs = [p.get("sequence_number") for _, p in frames]
    ordered = all(isinstance(a, int) and isinstance(b, int) and b > a
                  for a, b in zip(seqs, seqs[1:]))
    record("sequence_numbers_strictly_increasing", ordered, f"sequence_numbers={seqs}")

    deltas, done_events = {}, []
    for _, payload in frames:
        kind = payload.get("type")
        if kind == "response.function_call_arguments.delta":
            deltas.setdefault(payload["item_id"], []).append(payload["delta"])
        elif kind == "response.function_call_arguments.done":
            done_events.append(payload)

    record("deltas_present", bool(deltas) and bool(done_events),
           f"delta item_ids={sorted(deltas)}; done events={len(done_events)}")

    assembled = {item_id: "".join(parts) for item_id, parts in deltas.items()}
    matches = []
    for done in done_events:
        item_id = done["item_id"]
        try:
            parsed = json.loads(assembled.get(item_id, ""))
            ok = parsed == json.loads(done["arguments"])
        except json.JSONDecodeError:
            ok = False
        matches.append(ok)
        record(f"delta_assembly_matches_done[{item_id}]", ok,
               f"assembled={assembled.get(item_id)!r}; done.arguments={done['arguments']!r}")

    fragment_is_json = []
    for parts in deltas.values():
        for part in parts:
            try:
                json.loads(part)
                fragment_is_json.append(part)
            except json.JSONDecodeError:
                pass
    record("no_delta_is_standalone_json", not fragment_is_json,
           "every delta fragment is incomplete JSON; parse only after .done"
           if not fragment_is_json else f"fragments that parsed alone: {fragment_is_json}")

    item_done = [(p.get("output_index"), (p.get("item") or {})) for n, p in frames
                 if n == "response.output_item.done"]
    completed = [p for n, p in frames if n == "response.completed"]
    item_args = [item.get("arguments") for _, item in item_done]
    record("output_item_done_matches_assembly",
           bool(item_args) and all(a == assembled.get(done_events[0]["item_id"])
                                   for a in item_args if a is not None),
           f"output_item.done arguments={item_args}")

    terminal_output = (completed[0].get("response") or {}).get("output") if completed else None
    terminal_args = [o.get("arguments") for o in (terminal_output or [])
                     if o.get("type") == "function_call"]
    record("completed_payload_matches_assembly",
           bool(terminal_args) and terminal_args[0] == assembled.get(done_events[0]["item_id"]),
           f"response.completed function_call arguments={terminal_args}")

    terminal_frames = [n for n, _ in frames if n in TERMINAL]
    record("single_terminal_event", len(terminal_frames) == 1 and terminal_frames[0] == "response.completed",
           f"terminal events={terminal_frames}")

    return {
        "fixture": str(path),
        "fixture_kind": "synthetic, built from vendor-documented field lists; not a live capture",
        "python": platform.python_version(),
        "frame_count": len(frames),
        "event_names": [n for n, _ in frames],
        "assembled_arguments": assembled,
        "checks": checks,
        "failures": failures,
        "status": "pass" if not failures else "fail",
    }


def main():
    ap = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    ap.add_argument("fixture")
    ap.add_argument("--json", dest="json_path")
    args = ap.parse_args()
    report = replay(args.fixture)
    text = json.dumps(report, indent=2, ensure_ascii=False)
    if args.json_path:
        Path(args.json_path).write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0 if report["status"] == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
