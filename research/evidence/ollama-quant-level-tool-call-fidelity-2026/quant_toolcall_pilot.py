#!/usr/bin/env python3
"""Bounded pilot: does quant level change tool-call fidelity in Ollama /api/chat?

Design note: the full matrix in the selection (12 cases x 3 levels x 2 repeats = 72
requests) is infeasible on this 2-vCPU host at the measured ~46 s/request. This is the
policy fallback: a reduced pilot (4 cases x 3 levels x 1 repeat = 12 requests) that is
labelled as a pilot in the brief, with a hard wall-clock cap so raw records are saved
even if it does not finish.

Every request posts to /api/chat with stream=false, temperature 0, seed 42,
num_ctx 4096, num_predict 256, think=false and an explicit tools array.
"""
import json, os, subprocess, sys, time, urllib.request, urllib.error

SLUG = "ollama-quant-level-tool-call-fidelity-2026"
TREE = "/home/ubuntu/blog-automation/workspaces/205d5386-7048-4a7c-beb5-065ff5e96513/tree"
OUT = os.path.join(TREE, "research", "evidence", SLUG)
RAW = os.path.join(OUT, "pilot_raw.jsonl")
HARD_STOP = float(os.environ.get("PILOT_HARD_STOP", "0"))  # epoch seconds
MODELS = ["qwen3:0.6b", "qwen3:0.6b-q8_0", "qwen3:0.6b-fp16"]

WEATHER = {"type": "function", "function": {
    "name": "get_weather", "description": "Get current weather for a city.",
    "parameters": {"type": "object",
                   "properties": {"city": {"type": "string", "description": "City name"},
                                  "unit": {"type": "string", "enum": ["c", "f"]}},
                   "required": ["city", "unit"]}}}

ALARM = {"type": "function", "function": {
    "name": "set_alarm", "description": "Set an alarm.",
    "parameters": {"type": "object",
                   "properties": {"minutes": {"type": "integer", "description": "Minutes from now, integer"},
                                  "label": {"type": "string"}},
                   "required": ["minutes"]}}}

TICKET = {"type": "function", "function": {
    "name": "create_ticket", "description": "Create a support ticket.",
    "parameters": {"type": "object",
                   "properties": {"title": {"type": "string"},
                                  "reporter": {"type": "object",
                                               "properties": {"name": {"type": "string"},
                                                              "team": {"type": "string"}},
                                               "required": ["name"]},
                                  "labels": {"type": "array",
                                             "items": {"type": "object",
                                                       "properties": {"key": {"type": "string"},
                                                                      "value": {"type": "string"}},
                                                       "required": ["key", "value"]}}},
                   "required": ["title", "reporter"]}}}

CASES = [
    {"id": "weather_enum", "kind": "call",
     "prompt": "What is the current weather in Paris in Celsius? Use the tool.",
     "tools": [WEATHER],
     "expect": {"name": "get_weather", "args": {"city": "Paris", "unit": "c"}}},
    {"id": "alarm_integer", "kind": "call",
     "prompt": "Set an alarm for 25 minutes from now. Use the tool.",
     "tools": [ALARM],
     "expect": {"name": "set_alarm", "args": {"minutes": 25}}},
    {"id": "ticket_nested", "kind": "call",
     "prompt": "Create a support ticket titled 'Login fails' reported by Dana from the platform team, "
               "with one label key=severity value=high. Use the tool.",
     "tools": [TICKET],
     "expect": {"name": "create_ticket",
                "args": {"title": "Login fails", "reporter": {"name": "Dana", "team": "platform"},
                         "labels": [{"key": "severity", "value": "high"}]}}},
    {"id": "abstain_no_tool", "kind": "abstain",
     "prompt": "Explain in one sentence why the sky appears blue. Do not call any tool.",
     "tools": [WEATHER, ALARM, TICKET], "expect": None},
]

def post(model, case):
    body = {"model": model,
            "messages": [{"role": "user", "content": case["prompt"]}],
            "tools": case["tools"], "stream": False, "think": False,
            "options": {"temperature": 0, "seed": 42, "num_ctx": 4096, "num_predict": 256}}
    req = urllib.request.Request("http://127.0.0.1:11434/api/chat",
                                 data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=120) as r:
        d = json.loads(r.read())
    return d, round(time.time() - t0, 2)

def main():
    os.makedirs(OUT, exist_ok=True)
    log = open(RAW, "a", encoding="utf-8")
    for m in MODELS:
        p = subprocess.run(["ollama", "show", m, "--modelfile"], capture_output=True, text=True)
        if p.returncode != 0:
            log.write(json.dumps({"event": "model_unavailable", "model": m,
                                  "error": p.stderr.strip()[:300]}) + "\n"); log.flush(); continue
        log.write(json.dumps({"event": "model_present", "model": m,
                              "modelfile_from": [l for l in p.stdout.splitlines() if l.startswith("FROM")],
                              "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}) + "\n")
        log.flush()
        for case in CASES:
            if HARD_STOP and time.time() > HARD_STOP:
                log.write(json.dumps({"event": "hard_stop", "at_model": m, "at_case": case["id"]}) + "\n")
                log.flush(); log.close(); return
            rec = {"event": "request", "model": m, "case": case["id"], "kind": case["kind"],
                   "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                   "options": {"temperature": 0, "seed": 42, "num_ctx": 4096, "num_predict": 256}}
            try:
                d, wall = post(m, case)
                msg = d.get("message", {})
                rec.update({"wall_s": wall, "tool_calls": msg.get("tool_calls"),
                            "content": msg.get("content"),
                            "prompt_eval_count": d.get("prompt_eval_count"),
                            "eval_count": d.get("eval_count"),
                            "model_reported": d.get("model")})
            except Exception as e:
                rec.update({"error": f"{type(e).__name__}: {e}"[:400]})
            log.write(json.dumps(rec, ensure_ascii=False) + "\n"); log.flush()
    log.close()

if __name__ == "__main__":
    main()
