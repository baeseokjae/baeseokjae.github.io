#!/usr/bin/env python3
"""Replay synthetic native Ollama chat bodies; no server or dependencies."""

import json
from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class Verdict:
    terminal_seen: bool
    stop_reason: str | None
    result: str
    action: str
    provisional_text: str


def classify(chunks):
    """Strict LF framing; decode UTF-8 only after a full record is buffered."""
    pending = bytearray()
    text = []
    terminal = False
    reason = None

    def verdict(result, action="discard"):
        return Verdict(terminal, reason, result, action, "".join(text))

    for chunk in chunks:
        pending.extend(chunk)
        while (end := pending.find(b"\n")) != -1:
            line = bytes(pending[:end])
            del pending[:end + 1]
            try:
                record = json.loads(line.decode("utf-8", errors="strict"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                return verdict("malformed_record")
            if not isinstance(record, dict):
                return verdict("malformed_record")
            if "error" in record:
                return verdict("stream_error")
            if terminal:
                return verdict("record_after_terminal")
            done = record.get("done")
            message = record.get("message")
            if not isinstance(done, bool) or not isinstance(message, dict):
                return verdict("unexpected_record")
            content = message.get("content")
            if not isinstance(content, str):
                return verdict("unexpected_record")
            text.append(content)
            if done:
                terminal = True
                value = record.get("done_reason")
                reason = value if isinstance(value, str) else None

    if pending:
        return verdict("unterminated_record")
    if not terminal:
        return verdict("eof_before_done")
    if reason == "stop":
        return verdict("normal_stop", "save")
    if reason == "length":
        return verdict("length_limit", "flag")
    return verdict("other_or_missing_reason", "flag")


def chat(done, content, **extra):
    return {
        "model": "synthetic-local-model",
        "created_at": "2026-01-01T00:00:00Z",
        "message": {"role": "assistant", "content": content},
        "done": done,
        **extra,
    }


def ndjson(record):
    return (json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")


def fixtures():
    prefix = ndjson(chat(False, "Café"))
    return {
        "normal_stop": prefix + ndjson(chat(True, ".", done_reason="stop")),
        "length_limit": prefix + ndjson(chat(True, "", done_reason="length")),
        "error_after_text": prefix + ndjson({"error": "synthetic generation error"}),
        "clean_eof_before_done": prefix,
        "torn_final_record": prefix + ndjson(chat(True, "", done_reason="stop"))[:-2],
    }


def replay():
    expected = {
        "normal_stop": Verdict(True, "stop", "normal_stop", "save", "Café."),
        "length_limit": Verdict(True, "length", "length_limit", "flag", "Café"),
        "error_after_text": Verdict(False, None, "stream_error", "discard", "Café"),
        "clean_eof_before_done": Verdict(False, None, "eof_before_done", "discard", "Café"),
        "torn_final_record": Verdict(False, None, "unterminated_record", "discard", "Café"),
    }
    for name, body in fixtures().items():
        split = body.index("é".encode("utf-8")) + 1
        variants = {"whole": (body,), "split_inside_utf8": (body[:split], body[split:])}
        for mode, chunks in variants.items():
            if b"".join(chunks) != body:
                raise AssertionError((name, mode, "bytes changed"))
            actual = classify(chunks)
            if actual != expected[name]:
                raise AssertionError((name, mode, actual, expected[name]))
            status = 200  # fixture metadata, not a live HTTP response
            yield {
                "fixture": name,
                "mode": mode,
                "http_status": status,
                "body_bytes": len(body),
                "chunk_bytes": list(map(len, chunks)),
                "body_hex": body.hex(),
                "status_only_action": "save" if status == 200 else "discard",
                **asdict(actual),
            }
        # Stronger check: the verdict (including exact text) survives every
        # possible two-piece split of the same body, not just the printed split.
        for i in range(1, len(body)):
            if classify((body[:i], body[i:])) != expected[name]:
                raise AssertionError((name, "two-piece split", i))


if __name__ == "__main__":
    for row in replay():
        print(json.dumps(row, ensure_ascii=False))
