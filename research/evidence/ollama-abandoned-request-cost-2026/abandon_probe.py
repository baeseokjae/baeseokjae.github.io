#!/usr/bin/env python3
"""Measure what an abandoned (client-disconnected) Ollama streaming request
still costs the next request on the same host.

stdlib only. Writes JSONL records to the path given as argv[1].
"""
import http.client
import json
import socket
import sys
import time

HOST, PORT = "127.0.0.1", 11434
MODEL = "qwen3:0.6b"
LONG_PROMPT = (
    "List 40 numbered facts about the history of the printing press, one short "
    "sentence each. Do not summarise; produce all 40 items."
)
SHORT_PROMPT = "Reply with exactly one word: ready"
NUM_PREDICT_LONG = 48
NUM_PREDICT_SHORT = 16


def post_json(path, payload, timeout=180):
    conn = http.client.HTTPConnection(HOST, PORT, timeout=timeout)
    body = json.dumps(payload).encode()
    t0 = time.perf_counter()
    conn.request("POST", path, body=body, headers={"Content-Type": "application/json"})
    resp = conn.getresponse()
    data = resp.read()
    conn.close()
    return json.loads(data), time.perf_counter() - t0


def get_ps():
    conn = http.client.HTTPConnection(HOST, PORT, timeout=10)
    conn.request("GET", "/api/ps")
    resp = conn.getresponse()
    data = json.loads(resp.read())
    conn.close()
    return [
        {
            "name": m.get("name"),
            "size_vram": m.get("size_vram"),
            "context_length": (m.get("details") or {}).get("context_length"),
            "expires_at": m.get("expires_at"),
        }
        for m in data.get("models", [])
    ]


def timed_generate(num_predict, prompt):
    out, wall = post_json(
        "/api/generate",
        {
            "model": MODEL,
            "prompt": prompt,
            "stream": False,
            "think": False,
            "options": {"temperature": 0, "num_predict": num_predict, "seed": 42},
        },
    )
    return {
        "wall_s": round(wall, 3),
        "total_duration_ns": out.get("total_duration"),
        "load_duration_ns": out.get("load_duration"),
        "prompt_eval_count": out.get("prompt_eval_count"),
        "prompt_eval_duration_ns": out.get("prompt_eval_duration"),
        "eval_count": out.get("eval_count"),
        "eval_duration_ns": out.get("eval_duration"),
        "done_reason": out.get("done_reason"),
    }


def abandoned_then_retry(delay_s):
    """Open a streaming long generation, read the first chunk, drop the socket,
    wait delay_s, then time the identical short request."""
    conn = http.client.HTTPConnection(HOST, PORT, timeout=180)
    payload = {
        "model": MODEL,
        "prompt": LONG_PROMPT,
        "stream": True,
        "think": False,
        "options": {"temperature": 0, "num_predict": NUM_PREDICT_LONG, "seed": 7},
    }
    t0 = time.perf_counter()
    conn.request("POST", "/api/generate", body=json.dumps(payload).encode(),
                 headers={"Content-Type": "application/json"})
    resp = conn.getresponse()
    first_line = resp.readline()
    t_first = time.perf_counter() - t0
    first_obj = {}
    try:
        parsed = json.loads(first_line.decode("utf-8", "replace"))
        first_obj = parsed if isinstance(parsed, dict) else {}
    except Exception:
        pass
    try:
        conn.sock.shutdown(socket.SHUT_RDWR)
    except Exception:
        pass
    conn.close()
    t_close = time.perf_counter() - t0
    ps_at_close = get_ps()
    if delay_s:
        time.sleep(delay_s)
    retry = timed_generate(NUM_PREDICT_SHORT, SHORT_PROMPT)
    ps_after_retry = get_ps()
    return {
        "delay_s": delay_s,
        "time_to_first_chunk_s": round(t_first, 3),
        "time_at_close_s": round(t_close, 3),
        "first_chunk_done": first_obj.get("done"),
        "first_chunk_eval_count": first_obj.get("eval_count"),
        "retry": retry,
        "ps_at_close": ps_at_close,
        "ps_after_retry": ps_after_retry,
        "retry_prompt_eval_count": retry.get("prompt_eval_count"),
        "retry_eval_count": retry.get("eval_count"),
    }


def main():
    outpath = sys.argv[1]
    reps = int(sys.argv[2]) if len(sys.argv) > 2 else 3
    budget_deadline = float(sys.argv[3]) if len(sys.argv) > 3 else time.time() + 240
    records = []

    def emit(rec):
        records.append(rec)
        with open(outpath, "a") as fh:
            fh.write(json.dumps(rec) + "\n")
        print(json.dumps({k: v for k, v in rec.items() if k not in ("ps_at_close", "ps_after_retry")}), flush=True)

    meta = {
        "kind": "meta",
        "model": MODEL,
        "num_predict_long": NUM_PREDICT_LONG,
        "num_predict_short": NUM_PREDICT_SHORT,
        "long_prompt": LONG_PROMPT,
        "short_prompt": SHORT_PROMPT,
        "temperature": 0,
        "stream_abandon": "socket shutdown after first NDJSON chunk",
        "started_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    emit(meta)

    emit({"kind": "ps_before", "models": get_ps()})

    # warm-up + calibration: one full long generation, nothing abandoned
    cal = timed_generate(NUM_PREDICT_LONG, LONG_PROMPT)
    emit({"kind": "calibration_full_long", **cal})
    gen_s = (cal.get("eval_duration_ns") or 0) / 1e9
    toks = cal.get("eval_count") or 0
    decode_tps = (toks / gen_s) if gen_s > 0 else None
    emit({"kind": "calibration_decode", "eval_count": toks, "eval_s": round(gen_s, 3),
          "decode_tok_s": round(decode_tps, 2) if decode_tps else None})

    # idle baseline for the short request (the control)
    for i in range(reps):
        b = timed_generate(NUM_PREDICT_SHORT, SHORT_PROMPT)
        emit({"kind": "baseline_short", "rep": i, **b})

    cells = [0, 1, 5, int(gen_s) + 3]
    for delay in cells:
        for rep in range(reps):
            if time.time() > budget_deadline:
                emit({"kind": "aborted_for_budget", "delay_s": delay, "rep": rep})
                break
            rec = abandoned_then_retry(delay)
            emit({"kind": "abandoned_cell", "rep": rep, **rec})

    emit({"kind": "ps_end", "models": get_ps(), "finished_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})


if __name__ == "__main__":
    main()
