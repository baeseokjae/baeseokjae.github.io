---
title: 'Invalid UTF-8 in Tool Output: The Crash, the Silent Mojibake and the 200 OK'
date: 2026-12-07 00:00:00+00:00
description: 'A tool returns bytes the harness treats as text, and three unrelated-looking failures follow: a filename with a 0xff byte becomes a surrogate-escaped string that open() accepts while json.dumps crashes later; a byte-count cap splits a UTF-8 character into U+FFFD and writes a second file; and a local ollama server answered HTTP 200 with the same prompt-token count for the invalid byte and the replacement character. The measured mechanism, a table for telling the three tracebacks apart, and a decode-at-the-boundary helper with a failing fixture.'
draft: false
schema: schema-agent-tool-output-invalid-utf8-2026
tags:
  - invalid utf-8 tool output
  - unicode decode error agent
  - surrogateescape python
  - u+fffd replacement character
  - ollama prompt_eval_count
  - tool result encoding
  - agent harness bytes vs text
  - mojibake tool output
  - json ensure_ascii surrogate
  - byte cap character boundary
cover:
  image: /images/agent-tool-output-invalid-utf8-2026-presentation.svg
  alt: 'Three measured outcomes of the same bytes-to-string boundary. Top: b(bad,0xff,name.txt) decodes to a surrogate-escaped name that open() accepts, then raises UnicodeEncodeError at .encode(utf-8). Middle: a 20-byte UTF-8 string cut at byte 9 yields eight a characters plus U+FFFD, and the corrupted path writes a second file. Bottom: the local ollama /api/chat answered HTTP 200 to a body with a raw 0xff byte and to the same body with U+FFFD, both with prompt_eval_count 59 against 58 for clean ASCII.'
  caption: 'Local fixture and one local ollama 0.20.3 server, 2026-12-07. Python 3.12.3, one host, three trials per request body; not a hosted-API result.'
  relative: false
  hidden: false
images:
- /images/agent-tool-output-invalid-utf8-2026-presentation.svg
lastmod: '2026-12-07T10:24:33+00:00'
---

An agent lists a directory, tails a log, or runs `git diff` on a binary file. The tool returns bytes. Somewhere between the tool and the model those bytes are declared to be text, and the declaration is usually implicit: `subprocess.run(..., text=True)`, a `read_text()` call, a JSON body built from whatever the subprocess printed.

When one of those bytes is not valid UTF-8, the failure does not announce itself at that line. It surfaces in one of three places, and the three look unrelated: a `UnicodeEncodeError` raised inside the HTTP client, a file that gets created next to the file the agent meant to edit, or a request that returns HTTP 200 while the model receives something other than what was sent. A traceback from the first case names your request builder as the fault, which is the opposite of where the fault is.

This article separates the three cases with a local fixture and one local model server. The measurements ran on 2026-12-07 on a single host (Linux 6.17.0-1019-oracle, Python 3.12.3, ollama 0.20.3, `qwen3:0.6b` Q4_K_M) and were reproduced a second time in a fresh scratch directory before writing; the run record is a private author verification file, and the script and helper shown below are the reproduction path. Nothing here is a claim about OpenAI, Anthropic, Google or vLLM — no hosted API was called.

## Where bytes become a string

CPython's filesystem layer decodes bytes with the `surrogateescape` error handler. The `os` documentation states that undecodable bytes "are replaced by a Unicode character U+DC*xx* on decoding, and these are again translated to the original byte on encoding" ([docs.python.org/3/library/os.html](https://docs.python.org/3/library/os.html)). The `codecs` reference gives the range: a byte is replaced with a surrogate "ranging from `U+DC80` to `U+DCFF`", and encoding with the same handler turns it back into the original byte ([docs.python.org/3/library/codecs.html](https://docs.python.org/3/library/codecs.html)).

That round trip is the point of the handler: paths that exist on disk keep working even when their names are not valid UTF-8. It is also why the corruption is invisible at the tool boundary. On this host, `os.fsdecode(b"bad\xffname.txt")` returned the string `'bad\\udcffname.txt'` — a Python `str` with a lone surrogate at position 4 — and `open()` on the resulting path created the file successfully. Nothing raised. The tool result was a perfectly ordinary string by Python's rules.

It stops being ordinary when it has to leave the process. `json.dumps(payload, ensure_ascii=False)` keeps the lone surrogate in the output string, and `.encode("utf-8")` with the default strict handler raised `UnicodeEncodeError: 'utf-8' codec can't encode character '\udcff' in position 13: surrogates not allowed`. The failing call is in the request builder, several frames away from the tool that produced the bytes, which is exactly why the traceback reads as an HTTP-client bug.

`ensure_ascii=True` does not fix it; it moves it. With that flag the body was `{"path": "bad\udcffname.txt"}`, a JSON escape that leaves the process and asks the server to interpret an unpaired surrogate. RFC 8259 requires JSON text exchanged between systems to be encoded in UTF-8 and notes that such sequences "may cause interoperability problems", while Python's serializer accepts and emits them by default ([rfc-editor.org/rfc/rfc8259.txt](https://www.rfc-editor.org/rfc/rfc8259.txt); [docs.python.org/3/library/json.html](https://docs.python.org/3/library/json.html)). Whether a particular server tolerates the escape is server-specific, and this run tested one.

## Failure 1: the crash that names the wrong frame

The crash case has a signature worth memorising: the tool call succeeded, a file was created or a listing was returned, and the exception is a `UnicodeEncodeError` raised while serialising or sending. If the traceback's innermost frames are `json.dumps`, `urlopen` or an HTTP library, the fault is upstream, in whatever produced the string.

The fix is not to switch to `ensure_ascii=True`, which merely defers the problem to a server that may or may not accept a lone surrogate. It is to refuse the value at the boundary: decode tool output with an explicit encoding and a strict handler, and let a dedicated error type say which tool returned bytes that are not text. The decision is per tool, not global, because a tool that legitimately returns cp1252 needs `encoding="cp1252"`, not a lenient UTF-8 decode.

## Failure 2: the cap that invents a character

The second case is a byte-count cap, the kind applied to keep a tool result under 20,000 units before it reaches the model. A cap in bytes is not character-safe. A 20-byte UTF-8 string of eight `a` characters followed by four Hangul syllables was cut at byte 9: strict decoding raised `UnicodeDecodeError: 'utf-8' codec can't decode byte 0xea in position 8: unexpected end of data`, while `errors="replace"` returned eight `a` characters plus U+FFFD. Decoding first and then taking nine characters returned `aaaaaaaa가` — nine characters, eleven bytes.

The replace path is the dangerous one because it succeeds. The replacement character is valid text, so the model receives a path, a symbol name or a URL with U+FFFD where a character used to be, and nothing in the request marks the substitution. On this fixture, after creating `notes.txt`, opening `notes\ufffd.txt` for writing created a second file and left the original untouched: the original still read `original`, the second file read `written through corrupted path`. That is the path-level mechanism behind "the agent created a second file instead of editing the first", and it is the same class of failure the truncation measurement covers from the size side — [which line survives a cap](/posts/agent-tool-result-truncation-loss-2026/) — with validity as the variable instead of position.

An older service's log line shows the same split without any cap involved. A cp1252 sentence decoded as strict UTF-8 failed at byte `0xe9` ("invalid continuation byte"); `errors="replace"` produced `caf� d�j� vu � r�sum�`, six replacement characters; decoding the same bytes as cp1252 produced the intended `café déjà vu – résumé`. The bytes were never wrong. The declared encoding was.

Lenient decoding is a documented policy, not an accident. The WHATWG Encoding Standard defines `replacement` and `fatal` error modes and records a 2011 case in which a legacy-encoding byte pair decoded to U+FFFD and thereby changed a JSON document's interpretation, because U+0022 (the quote delimiter) has a different role from the character it replaced ([encoding.spec.whatwg.org](https://encoding.spec.whatwg.org/)). The standard's security section describes the silent-data-loss consequence of the lenient mode directly.

## Failure 3: the 200 OK

The third case is the one that leaves no traceback at all. Six JSON bodies were posted to the local ollama `/api/chat` endpoint, each carrying the same 311-character prompt, `num_predict: 4`, `temperature: 0`, `stream: false`, three trials per body. All six returned HTTP 200 with `done_reason: length` and `eval_count: 4`.

| Request body | HTTP | `prompt_eval_count` |
|---|---|---|
| clean ASCII JSON | 200 | 58 |
| Hangul, `ensure_ascii=True` | 200 | 60 |
| Hangul, `ensure_ascii=False` (raw UTF-8 bytes) | 200 | 60 |
| raw `0xff` byte injected inside the JSON string | 200 | 59 |
| U+FFFD in the same position (valid UTF-8) | 200 | 59 |
| JSON `\udcff` escape | 200 | 59 |

`prompt_eval_count` is documented as the "Number of tokens in the prompt" ([docs.ollama.com/api/chat](https://docs.ollama.com/api/chat)). The raw invalid byte and the explicit replacement character produced the same count, 59, one token above the clean ASCII baseline; the two valid Hangul bodies produced 60. Equal counts for `0xff` and U+FFFD are consistent with the server normalising the invalid byte to a replacement-character equivalent before tokenisation — it accepted the body and did not reject it — but they are indirect evidence. The count includes chat-template and special tokens, absolute values are model-specific, and a 0.6B model at a four-token cap is not an echo oracle, so this article reports status and counts, not what the model understood. It also does not prove the exact byte-level step inside ollama.

What the table does establish is that an HTTP 200 is not evidence that the server received what the client meant to send. The client sent three different byte sequences; the server tokenised two of them identically. A harness that logs only the status code and the response text has no signal here at all.

## Telling them apart

| Symptom | Where it is raised | File side effect | Diagnosis |
|---|---|---|---|
| `UnicodeEncodeError` mentioning surrogates | request builder, serializer, HTTP client | the tool's file operation already succeeded | invalid bytes entered through `os.fsdecode` or a filesystem API |
| `UnicodeDecodeError` at a byte offset | the decode call itself, if strict | none | bytes cut or encoded differently than assumed |
| No error; U+FFFD in a path or name | nowhere | a second file, or a wrong-target edit | a lenient decode or a byte-count cap |
| HTTP 200 with a prompt-token count that does not match the sent text | nowhere | none | the server normalised or substituted input |

The first row is the one that misleads, because the exception is real and loud while the cause is quiet and earlier. The third row is the one that survives a run and corrupts data, because every layer reports success. Both are answered by the same discipline: make the boundary explicit and make it fail.

## The discipline: decode once, count characters, fail loudly

The helper below is the whole rule in about twenty lines: an explicit encoding, a strict decode that raises a named error, a cap applied to characters after decoding, and a serializer that refuses lone surrogates instead of escaping them into a request. It is ordinary Python, not a framework.

```python
import json

class ToolOutputError(ValueError):
    """A tool returned bytes that are not valid text."""

def decode(raw, encoding="utf-8", limit=20_000):
    if not isinstance(raw, bytes):
        raise TypeError(f"tool output must be bytes, got {type(raw).__name__}")
    try:
        text = raw.decode(encoding, "strict")
    except UnicodeDecodeError as exc:
        raise ToolOutputError(f"tool output is not valid {encoding}: {exc}") from exc
    if len(text) > limit:            # characters, after decoding
        text = text[:limit]
    return text

def to_json_bytes(obj):
    try:
        return json.dumps(obj, ensure_ascii=False).encode("utf-8", "strict")
    except UnicodeEncodeError as exc:
        raise ToolOutputError(f"string is not encodable as UTF-8: {exc}") from exc
```

Three fixture assertions pin the behaviour, so a regression is a red test rather than a corrupted run. They are written for pytest:

```python
def test_invalid_byte_fails_loudly():
    with pytest.raises(ToolOutputError, match="not valid utf-8"):
        decode(b"log: caf\xe9 service\n")

def test_cap_counts_characters_not_bytes():
    raw = "aaaaaaaa\uac00\uac00\uac00\uac00".encode("utf-8")
    assert len(raw) == 20
    assert decode(raw, limit=9) == "aaaaaaaa\uac00"

def test_surrogate_never_reaches_the_request():
    path = os.fsdecode(b"bad\xffname.txt")
    with pytest.raises(ToolOutputError, match="not encodable"):
        to_json_bytes({"path": path})
```

All three assertions passed on this host against the helper as shown. pytest is not installed in the interpreter used for the run, so the assertions were executed through a small `pytest.raises` shim that checks the exception type and message; the test bodies are unchanged, and a normal pytest run exercises the same three calls. The shim exists because the check had to be run, not because the fixture needs it.

Two consequences follow. First, a cap expressed in bytes must be replaced by a cap expressed in characters, or by a cap on the encoded bytes that backs off to the previous complete character. Second, "the tool returned a string" is not a guarantee that the string is text: `os.fsdecode` and `read_text()` can hand back strings containing surrogates, and the only safe moment to reject them is before they are stored, compared or sent. A corrupted path that becomes a stored fact is the provenance failure described in [the tool-source provenance test](/posts/agent-memory-provenance-tool-source-test-2026/), and a U+FFFD in a path is one way the same call twice targets two different files, as [repeatability](/posts/agent-tool-call-repeatability-2026/) depends on.

## What this is not

Four neighbouring problems are deliberately out of scope. An empty response from a token cap is a different symptom with its own cause — [the empty tool call after a token cap](/posts/ollama-empty-tool-call-token-cap-2026/) — and this article excludes thinking and token-cap cases. A token-level clamp inside the server is also not a byte-level loss: [silent context truncation](/posts/ollama-silent-context-truncation-2026/) measures what the server drops before the model sees the prompt, while this piece is about bytes that were never valid text. Hidden Unicode used as an injection vector — [the prompt-injection scanner](/posts/promptshield-repo-prompt-injection-scanner-2026/) — is the opposite question: characters that are invisible but meaningful, not bytes that are not characters at all. And the risk-table row that names `UnicodeDecodeError` in [code quality risks](/posts/ai-coding-code-quality-risks-2026/) is the summary this article expands.

## Limits and reproduction

The measurements come from one host on 2026-12-07: Linux 6.17.0-1019-oracle, Python 3.12.3, ollama 0.20.3, `qwen3:0.6b` Q4_K_M, one 311-character prompt and `num_predict=4`. No hosted API was called, so the 200 OK result must not be generalised to OpenAI, Anthropic, Google or any other server; each would need its own recorded test. The wrong-file outcome was produced with a direct `open()` on a corrupted name, not observed end to end inside an agent loop, and the equal token counts for `0xff` and U+FFFD are strong but indirect evidence about the prompt the server built. The pre-check numbers in the planning record (a 360-character prompt, 91/93/92/92) differ from the figures here because the prompts differ; the direction is the same in both runs, and only this run's numbers are reported.

To reproduce the client probes, run the same four checks in any scratch directory: decode `b"bad\xffname.txt"` with `os.fsdecode`, open the result, then serialise it with `ensure_ascii=False` and encode; cut a multi-byte UTF-8 string at a boundary inside a character and decode it strict and with `errors="replace"`; decode a cp1252 line as UTF-8; and open a path containing U+FFFD beside the original. The server cell requires ollama with the same model and a `POST` to `/api/chat` with the six bodies; the raw request and response records behind every number above stay private author verification files rather than a published dataset, and the helper and fixture in this article are the code path that prevents the failure.
