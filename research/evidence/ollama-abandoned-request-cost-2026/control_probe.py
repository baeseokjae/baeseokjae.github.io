#!/usr/bin/env python3
"""Control experiment: identical long generation, but in the control arm the
client stays connected while the short retry is timed; in the treatment arm the
client disconnects after the first chunk. Same model/num_predict/host.

If the probe can detect queueing at all, the control arm must make the retry
wait; any difference between arms is the abandoned-request cost.
"""
import http.client
import json
import socket
import sys
import threading
import time

HOST, PORT = "127.0.0.1", 11434
MODEL = "qwen3:0.6b"
LONG_PROMPT = (
    "List 40 numbered facts about the history of the printing press, one short "
    "sentence each. Do not summarise; produce all 40 items."
)
SHORT_PROMPT = "Reply with exactly one word: ready"
N_LONG = 160
N_SHORT = 16


def short_request():
    conn = http.client.HTTPConnection(HOST, PORT, timeout=180)
    t0 = time.perf_counter()
    conn.request("POST", "/api/generate", body=json.dumps({
        "model": MODEL, "prompt": SHORT_PROMPT, "stream": False, "think": False,
        "options": {"temperature": 0, "num_predict": N_SHORT, "seed": 42},
    }).encode(), headers={"Content-Type": "application/json"})
    data = json.loads(conn.getresponse().read())
    wall = time.perf_counter() - t0
    conn.close()
    return {"retry_wall_s": round(wall, 3), "eval_count": data.get("eval_count"),
            "prompt_eval_count": data.get("prompt_eval_count")}


def open_long_stream():
    conn = http.client.HTTPConnection(HOST, PORT, timeout=180)
    conn.request("POST", "/api/generate", body=json.dumps({
        "model": MODEL, "prompt": LONG_PROMPT, "stream": True, "think": False,
        "options": {"temperature": 0, "num_predict": N_LONG, "seed": 7},
    }).encode(), headers={"Content-Type": "application/json"})
    resp = conn.getresponse()
    t0 = time.perf_counter()
    first = resp.readline()
    return conn, resp, time.perf_counter() - t0, first


def control_arm():
    """Live client: keep the stream open, time the short request against it."""
    conn, resp, t_first, _ = open_long_stream()
    t0 = time.perf_counter()
    r = short_request()
    waited = time.perf_counter() - t0
    try:
        conn.sock.shutdown(socket.SHUT_RDWR)
    except Exception:
        pass
    conn.close()
    return {"first_chunk_s": round(t_first, 3), "retry_wait_s": round(waited, 3), **r}


def abandoned_arm():
    """Client leaves after the first chunk, then immediately retries."""
    conn, resp, t_first, _ = open_long_stream()
    try:
        conn.sock.shutdown(socket.SHUT_RDWR)
    except Exception:
        pass
    conn.close()
    t0 = time.perf_counter()
    r = short_request()
    waited = time.perf_counter() - t0
    return {"first_chunk_s": round(t_first, 3), "retry_wait_s": round(waited, 3), **r}


def main():
    out = sys.argv[1]
    reps = int(sys.argv[2]) if len(sys.argv) > 2 else 2
    recs = []

    def emit(rec):
        recs.append(rec)
        with open(out, "a") as fh:
            fh.write(json.dumps(rec) + "\n")
        print(json.dumps(rec), flush=True)

    emit({"kind": "meta", "model": MODEL, "n_long": N_LONG, "n_short": N_SHORT,
          "started_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
    # baseline: no long request at all
    for i in range(3):
        emit({"kind": "baseline", "rep": i, **short_request()})
    for i in range(reps):
        emit({"kind": "control_live", "rep": i, **control_arm()})
    for i in range(reps + 1):
        emit({"kind": "treatment_abandoned", "rep": i, **abandoned_arm()})
    emit({"kind": "done", "finished_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})


if __name__ == "__main__":
    main()
