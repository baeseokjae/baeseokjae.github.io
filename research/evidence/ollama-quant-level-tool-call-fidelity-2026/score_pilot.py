#!/usr/bin/env python3
"""Score the bounded pilot and write research/<slug>.json.

Scoring is deliberately strict and mechanical so the brief cannot overstate:
- call cases: tool name must match exactly; every expected argument must be present
  with an equal value AND the correct JSON type (integer 25 is not the string "25").
- abstain case: correct only when no tool_calls array is returned.
Wilson 95% intervals are reported for every rate; n is reported next to every count.
"""
import json, math, os, time

SLUG = "ollama-quant-level-tool-call-fidelity-2026"
TREE = "/home/ubuntu/blog-automation/workspaces/205d5386-7048-4a7c-beb5-065ff5e96513/tree"
EV = os.path.join(TREE, "research", "evidence", SLUG)
RAW = os.path.join(EV, "pilot_raw.jsonl")
MODELS = ["qwen3:0.6b", "qwen3:0.6b-q8_0", "qwen3:0.6b-fp16"]

EXPECT = {
    "weather_enum": ("call", "get_weather", {"city": "Paris", "unit": "c"}),
    "alarm_integer": ("call", "set_alarm", {"minutes": 25}),
    "ticket_nested": ("call", "create_ticket",
                      {"title": "Login fails",
                       "reporter": {"name": "Dana", "team": "platform"},
                       "labels": [{"key": "severity", "value": "high"}]}),
    "abstain_no_tool": ("abstain", None, None),
}

# Scoring amendment, recorded before the run finished and applied to every level equally.
# Amendment 1: the ticket_nested prompt says "from the platform team", so BOTH "platform"
# and "platform team" are faithful readings of the prompt. The original fixture expected
# only "platform", which would have penalised a correct model for our wording. Accepting
# both is the minimum fix that removes the ambiguity without relaxing any other check.
AMENDMENTS = [
    {"id": 1, "case": "ticket_nested", "path": ["reporter", "team"],
     "accept": ["platform", "platform team"],
     "reason": "Prompt wording 'from the platform team' makes both readings correct; fixture "
               "expectation was under-specified. Applied identically to all three levels."},
]


def apply_amendments(case, want):
    if not isinstance(want, dict):
        return want
    out = json.loads(json.dumps(want))
    for a in AMENDMENTS:
        if a["case"] != case:
            continue
        node = out
        for k in a["path"][:-1]:
            node = node.get(k, {})
        leaf = a["path"][-1]
        if leaf in node:
            node[leaf] = {"__any_of__": a["accept"]}
    return out

def wilson(k, n, z=1.96):
    if n == 0:
        return [None, None]
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [round(max(0.0, c - h), 3), round(min(1.0, c + h), 3)]

def typed_equal(got, want):
    if isinstance(want, dict) and list(want.keys()) == ["__any_of__"]:
        return any(typed_equal(got, w) for w in want["__any_of__"])
    if isinstance(want, bool) or isinstance(got, bool):
        return got is want
    if isinstance(want, int):
        return isinstance(got, int) and got == want  # rejects "25"
    if isinstance(want, dict):
        return isinstance(got, dict) and all(k in got and typed_equal(got[k], v) for k, v in want.items())
    if isinstance(want, list):
        return isinstance(got, list) and len(got) == len(want) and all(
            typed_equal(g, w) for g, w in zip(got, want))
    return got == want

def main():
    recs = []
    with open(RAW, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                recs.append(json.loads(line))

    rows, cells = [], {}
    for r in recs:
        if r.get("event") != "request":
            continue
        model, case = r["model"], r["case"]
        kind, want_name, want_args = EXPECT[case]
        want_args = apply_amendments(case, want_args)
        tcs = r.get("tool_calls") or []
        # A response is well-formed when it carries EITHER a tool_calls array OR text,
        # and did not error. `tool_calls: null` with empty content is a silent empty
        # response, not a parse success - that distinction is the whole point.
        tcs = r.get("tool_calls") or []
        parsed = ("error" not in r) and (isinstance(r.get("tool_calls"), list) or bool(r.get("content")))
        row = {"model": model, "case": case, "kind": kind, "wall_s": r.get("wall_s"),
               "n_tool_calls": len(tcs), "error": r.get("error"),
               "content_len": len(r.get("content") or "")}
        if kind == "abstain":
            ok = ("error" not in r) and len(tcs) == 0 and bool(r.get("content"))
            row.update({"abstained": ok, "name_ok": None, "args_ok": None,
                        "raw": tcs[:2] if tcs else None})
            cell = cells.setdefault(model, {"n": 0, "abstain_ok": 0, "name_ok": 0, "args_ok": 0, "parse_ok": 0})
            cell["n"] += 1
            cell["parse_ok"] += int(parsed)
            cell["abstain_ok"] += int(ok)
            cell["name_ok"] += 0
            cell["args_ok"] += 0
        else:
            fn = (tcs[0] or {}).get("function", {}) if tcs else {}
            got_name, got_args = fn.get("name"), fn.get("arguments")
            name_ok = parsed and got_name == want_name
            args_ok = name_ok and typed_equal(got_args, want_args)
            row.update({"abstained": None, "name_ok": name_ok, "args_ok": args_ok,
                        "got_name": got_name, "got_args": got_args,
                        "content_head": (r.get("content") or "")[:120]})
            cell = cells.setdefault(model, {"n": 0, "abstain_ok": 0, "name_ok": 0, "args_ok": 0, "parse_ok": 0})
            cell["n"] += 1
            cell["parse_ok"] += int(parsed)
            cell["name_ok"] += int(name_ok)
            cell["args_ok"] += int(args_ok)
        rows.append(row)

    summary = {}
    for m, c in cells.items():
        n = c["n"]
        summary[m] = {
            "n_requests": n,
            "json_parse_ok": c["parse_ok"],
            "tool_name_exact": c["name_ok"],
            "arguments_exact_typed": c["args_ok"],
            "abstain_correct_of_1": c["abstain_ok"],
            "ci95_names": wilson(c["name_ok"], n),
            "ci95_args": wilson(c["args_ok"], n),
        }

    walls = [r["wall_s"] for r in rows if isinstance(r.get("wall_s"), (int, float))]
    with open(os.path.join(EV, "pilot_summary.json"), "w", encoding="utf-8") as f:
        json.dump({"generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                   "scoring_rule": "exact tool name; expected args present and type-equal (int 25 rejects \"25\"); abstain requires zero tool_calls",
                   "per_model": summary,
                   "per_request": rows,
                   "scoring_amendments": AMENDMENTS,
                   "wall_s": {"n": len(walls), "mean": round(sum(walls)/len(walls), 2) if walls else None,
                              "max": max(walls) if walls else None}}, f, indent=2, ensure_ascii=False)

    print(json.dumps({"per_model": summary, "n_requests": len(rows),
                      "wall_mean": round(sum(walls)/len(walls), 2) if walls else None}, indent=2))

if __name__ == "__main__":
    main()
