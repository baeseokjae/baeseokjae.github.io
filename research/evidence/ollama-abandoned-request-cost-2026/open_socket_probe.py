#!/usr/bin/env python3
"""Socket-left-open arm for the abandoned-request measurement.

Exact procedure this file implements (the only arm it runs):
  1. warm-up: one full long generation, nothing abandoned, to load the model;
  2. per repetition: open a streaming long generation, read the first NDJSON
     line (prompt evaluated, decode started), then STOP READING and KEEP THE
     SOCKET OPEN -- no shutdown(), no close();
  3. while that connection stays open and unread, time the identical short
     request on a second connection (this is the retry a harness would send);
  4. record /api/ps before and after, then shut the long connection down.

Recorded parameters match the historical run kept in open_socket.jsonl
(2026-11-22T16:46Z): model qwen3:0.6b, num_predict 96 on the long prompt,
temperature 0, seed 7, stream true; short request num_predict 16, seed 42.
The meta record below repeats those values so the JSONL is self-describing.

stdlib only, no credentials, talks to 127.0.0.1:11434.

Usage: python3 open_socket_probe.py out.jsonl [reps] [epoch_deadline]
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
NUM_PREDICT_LONG = 96
NUM_PREDICT_SHORT = 16
SEED_LONG = 7
SEED_SHORT = 42


def get_ps():
    conn = http.client.HTTPConnection(HOST, PORT, timeout=10)
    conn.request("GET", "/api/ps")
    data = json.loads(conn.getresponse().read())
    conn.close()
    return [
        {
            "name": m.get("name"),
            "size_vram": m.get("size_vram"),
            "expires_at": m.get("expires_at"),
        }
        for m in data.get("models", [])
    ]


def short_request():
    conn = http.client.HTTPConnection(HOST, PORT, timeout=180)
    t0 = time.perf_counter()
    conn.request(
        "POST",
        "/api/generate",
        body=json.dumps(
            {
                "model": MODEL,
                "prompt": SHORT_PROMPT,
                "stream": False,
                "think": False,
                "options": {"temperature": 0, "num_predict": NUM_PREDICT_SHORT, "seed": SEED_SHORT},
            }
        ).encode(),
        headers={"Content-Type": "application/json"},
    )
    data = json.loads(conn.getresponse().read())
    wall = time.perf_counter() - t0
    conn.close()
    return {
        "retry_wall_s": round(wall, 3),
        "load_duration_s": round((data.get("load_duration") or 0) / 1e9, 3),
        "eval_count": data.get("eval_count"),
        "prompt_eval_count": data.get("prompt_eval_count"),
        "done_reason": data.get("done_reason"),
    }


def socket_left_open_then_retry(rep):
    """Stream a 96-token generation, read one line, stop reading, retry while open."""
    conn = http.client.HTTPConnection(HOST, PORT, timeout=180)
    payload = {
        "model": MODEL,
        "prompt": LONG_PROMPT,
        "stream": True,
        "think": False,
        "options": {"temperature": 0, "num_predict": NUM_PREDICT_LONG, "seed": SEED_LONG},
    }
    t0 = time.perf_counter()
    conn.request("POST", "/api/generate", body=json.dumps(payload).encode(),
                 headers={"Content-Type": "application/json"})
    resp = conn.getresponse()
    first_line = resp.readline()  # one chunk only; the rest is deliberately unread
    first_chunk_s = round(time.perf_counter() - t0, 3)
    first_eval_count = None
    try:
        parsed = json.loads(first_line.decode("utf-8", "replace"))
        if isinstance(parsed, dict):
            first_eval_count = parsed.get("eval_count")
    except Exception:
        pass
    ps_at_retry = get_ps()
    t_retry = time.perf_counter()
    retry = short_request()
    retry_wait_s = round(time.perf_counter() - t_retry, 3)
    ps_after_retry = get_ps()
    # hygiene only: the arm is over, tear the long connection down without reading
    try:
        conn.sock.shutdown(socket.SHUT_RDWR)
    except Exception:
        pass
    conn.close()
    return {
        "kind": "treatment_socket_left_open",
        "rep": rep,
        "num_predict_long": NUM_PREDICT_LONG,
        "kept_open": True,
        "first_chunk_s": first_chunk_s,
        "first_chunk_eval_count": first_eval_count,
        "retry_wait_s": retry_wait_s,
        **retry,
        "ps_at_retry": ps_at_retry,
        "ps_after_retry": ps_after_retry,
    }


def main():
    outpath = sys.argv[1]
    reps = int(sys.argv[2]) if len(sys.argv) > 2 else 2
    deadline = float(sys.argv[3]) if len(sys.argv) > 3 else time.time() + 150

    def emit(rec):
        with open(outpath, "a") as fh:
            fh.write(json.dumps(rec) + "\n")
        print(json.dumps({k: v for k, v in rec.items()
                          if k not in ("ps_at_retry", "ps_after_retry")}), flush=True)

    emit({
        "kind": "meta",
        "model": MODEL,
        "num_predict_long": NUM_PREDICT_LONG,
        "num_predict_short": NUM_PREDICT_SHORT,
        "long_prompt": LONG_PROMPT,
        "short_prompt": SHORT_PROMPT,
        "temperature": 0,
        "seed_long": SEED_LONG,
        "seed_short": SEED_SHORT,
        "arm": "socket_left_open: read first NDJSON line, stop reading, keep socket open, time short retry",
        "started_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    })
    emit({"kind": "ps_before", "models": get_ps()})

    # warm-up: one full long generation so the retry does not pay a model load
    conn = http.client.HTTPConnection(HOST, PORT, timeout=180)
    t0 = time.perf_counter()
    conn.request("POST", "/api/generate", body=json.dumps({
        "model": MODEL, "prompt": LONG_PROMPT, "stream": False, "think": False,
        "options": {"temperature": 0, "num_predict": NUM_PREDICT_LONG, "seed": SEED_LONG},
    }).encode(), headers={"Content-Type": "application/json"})
    warm = json.loads(conn.getresponse().read())
    conn.close()
    emit({
        "kind": "warmup_full_long",
        "wall_s": round(time.perf_counter() - t0, 3),
        "eval_count": warm.get("eval_count"),
        "eval_duration_s": round((warm.get("eval_duration") or 0) / 1e9, 3),
        "load_duration_s": round((warm.get("load_duration") or 0) / 1e9, 3),
        "done_reason": warm.get("done_reason"),
    })

    for rep in range(reps):
        if time.time() > deadline:
            emit({"kind": "aborted_for_budget", "rep": rep})
            break
        emit(socket_left_open_then_retry(rep))

    emit({"kind": "ps_end", "models": get_ps(),
          "finished_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})


if __name__ == "__main__":
    main()
