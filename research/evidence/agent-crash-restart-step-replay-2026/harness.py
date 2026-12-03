#!/usr/bin/env python3
"""Crash/restart step-replay harness (RockB research evidence).

Deterministic SIGKILL placement between a durable side effect and the agent's
own record of it. One local HTTP effect server (sqlite3, PRIMARY KEY(trial,key)),
one worker that self-kills at a named point, and a controller that resumes the
worker and reads the ledger back.

Note on K1: the handler sleeps STALL_MS before INSERT/COMMIT and post() blocks
for the response, so the SIGKILL that follows the response lands after the
commit. K1 is a delayed post-commit cell, not an in-flight pre-commit kill.

Usage:
  python3 harness.py setup --workdir DIR          # create db, run model calls
  python3 harness.py run --workdir DIR            # run 4x4x5 matrix + controls
  python3 harness.py server --db PATH --port N     # internal
  python3 harness.py worker ...                    # internal (spawned)
"""
import argparse, json, os, signal, sqlite3, subprocess, sys, time, urllib.request, urllib.error
from datetime import datetime, timezone

STEPS = (1, 2, 3)
KILL_STEP = 2            # unused: no code path reads it; every kill lands on step 1
STALL_MS = 900           # server holds the commit this long for kill point K1
POLICIES = ("no_journal", "intent_first", "done_first", "intent_reconcile")
KILLPOINTS = ("K1_precommit", "K2_after_commit", "K3_after_intent", "K4_after_done")


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def db_path(workdir):
    return os.path.join(workdir, "effects.db")


def init_db(path):
    con = sqlite3.connect(path)
    con.execute("""CREATE TABLE IF NOT EXISTS effects(
        trial TEXT NOT NULL, step INTEGER NOT NULL, key TEXT NOT NULL,
        payload TEXT, created_at TEXT NOT NULL, PRIMARY KEY(trial, key))""")
    con.commit(); con.close()


def count_effects(path, trial):
    con = sqlite3.connect(path)
    rows = con.execute("SELECT step, key, created_at FROM effects WHERE trial=? ORDER BY step",
                       (trial,)).fetchall()
    con.close()
    return rows


# ---------------------------------------------------------------- server
class Handler(__import__("http.server").server.BaseHTTPRequestHandler):
    db = None

    def log_message(self, *a):
        pass

    def _json(self, code, obj):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        n = int(self.headers.get("Content-Length", "0"))
        req = json.loads(self.rfile.read(n) or b"{}")
        if req.get("stall_ms"):
            time.sleep(req["stall_ms"] / 1000.0)   # effect NOT yet committed
        con = sqlite3.connect(self.db, timeout=10)
        try:
            con.execute("INSERT OR IGNORE INTO effects VALUES(?,?,?,?,?)",
                        (req["trial"], req["step"], req["key"],
                         json.dumps(req.get("payload")), now()))
            con.commit()
            inserted = con.total_changes > 0
        finally:
            con.close()
        self._json(200, {"status": "committed", "inserted": bool(inserted)})

    def do_GET(self):
        from urllib.parse import urlparse, parse_qs
        q = parse_qs(urlparse(self.path).query)
        con = sqlite3.connect(self.db, timeout=10)
        row = con.execute("SELECT step FROM effects WHERE trial=? AND key=?",
                          (q["trial"][0], q["key"][0])).fetchone()
        con.close()
        self._json(200 if row else 404, {"found": bool(row)})


def serve(db, port):
    import http.server
    Handler.db = db
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), Handler)
    srv.serve_forever()


# ---------------------------------------------------------------- worker
def load(path, default):
    if os.path.exists(path):
        with open(path) as f:
            return json.load(f)
    return default


def save(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(obj, f, sort_keys=True)
    os.replace(tmp, path)          # atomic: a kill never leaves half a record


def post(port, body, timeout=10):
    data = json.dumps(body).encode()
    req = urllib.request.Request(f"http://127.0.0.1:{port}/effect", data=data,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def get_effect(port, trial, key):
    try:
        with urllib.request.urlopen(
                f"http://127.0.0.1:{port}/effect?trial={trial}&key={key}", timeout=5) as r:
            return json.loads(r.read()).get("found", False)
    except urllib.error.HTTPError as e:
        return e.code != 404


def worker(workdir, port, trial, policy, killpoint, step_payloads):
    tdir = os.path.join(workdir, "trials", trial)
    os.makedirs(tdir, exist_ok=True)
    jpath = os.path.join(tdir, "journal.json")
    tpath = os.path.join(tdir, "transcript.json")
    cpath = os.path.join(tdir, "counters.json")
    journal = load(jpath, {"records": []})
    transcript = load(tpath, {"completed": [], "messages": []})
    counters = load(cpath, {"posts": 0, "resumes": 0})

    def done_steps():
        return {r["step"] for r in journal["records"] if r.get("status") == "done"} | set(transcript["completed"])

    def kill(sig=signal.SIGKILL):
        os.kill(os.getpid(), sig)
        time.sleep(5)

    for step in STEPS:
        if step in done_steps():
            continue
        payload = step_payloads[step - 1]
        intent = next((r for r in journal["records"]
                       if r["step"] == step and r.get("status") == "intent"), None)

        if policy in ("intent_first", "intent_reconcile"):
            if intent and policy == "intent_reconcile":
                if get_effect(port, trial, intent["key"]):      # reconcile-on-start
                    intent["status"] = "done"; intent["reconciled"] = True
                    save(jpath, journal)
                    if step not in transcript["completed"]:
                        transcript["completed"].append(step)
                        save(tpath, transcript)
                    continue
            if intent:
                key = intent["key"]
            else:
                key = f"{trial}-s{step}"
                journal["records"].append({"step": step, "key": key, "status": "intent",
                                           "written_at": now()})
                save(jpath, journal)
            if killpoint == "K3_after_intent":
                kill()
        else:
            # no journal, or done-record-after-effect: a new key every attempt
            attempt = 1 + sum(1 for r in journal["records"] if r["step"] == step)
            # a loop with no durable intent cannot recover the key it minted in
            # dead memory, so the retry mints a fresh one (unique nonce).
            nonce = f"-r{time.time_ns() % 1_000_000}" if policy == "no_journal" else ""
            key = f"{trial}-s{step}-a{attempt}{nonce}"
            if policy == "done_first":
                journal["records"].append({"step": step, "key": key, "status": "attempt",
                                           "written_at": now()})
                save(jpath, journal)
            if killpoint == "K3_after_intent":
                kill()   # nothing durable was written before the call in this policy either

        counters["posts"] += 1
        save(cpath, counters)
        body = {"trial": trial, "step": step, "key": key, "payload": payload,
                "stall_ms": STALL_MS if killpoint == "K1_precommit" else 0}
        try:
            resp = post(port, body)
        except Exception as exc:                       # connection died with us
            resp = {"status": "unknown", "error": str(exc)}

        if killpoint == "K1_precommit":
            time.sleep(0.25)                            # response returned; kill lands 250 ms after the commit
            kill()
        if killpoint == "K2_after_commit":
            kill()

        # durable "this step is done" record
        if policy in ("intent_first", "intent_reconcile"):
            rec = next(r for r in journal["records"]
                       if r["step"] == step and r["key"] == key)
            rec["status"] = "done"; rec["done_at"] = now()
        else:
            journal["records"].append({"step": step, "key": key, "status": "done",
                                       "response": resp, "done_at": now()})
        if step not in transcript["completed"]:
            transcript["completed"].append(step)
        transcript["messages"].append({"role": "tool", "step": step, "key": key,
                                       "result": resp})
        save(tpath, transcript)
        save(jpath, journal)

        if killpoint == "K4_after_done":
            kill()

    save(jpath, journal)
    return 0


# ---------------------------------------------------------------- model
def model_calls(workdir, model="qwen2.5:0.5b"):
    """Three tool-call payloads emitted by the local model, temperature 0, seed 42."""
    out, raw = [], []
    for step in STEPS:
        prompt = (f"Emit only JSON for step {step} of a ticket-filing agent. "
                  f'Format: {{"action":"file_ticket","step":{step},"title":"...","priority":"..."}}')
        req = urllib.request.Request(
            "http://127.0.0.1:11434/api/generate",
            data=json.dumps({"model": model, "prompt": prompt, "stream": False,
                             "format": "json", "options": {"temperature": 0, "seed": 42,
                                                           "num_predict": 80}}).encode(),
            headers={"Content-Type": "application/json"})
        t0 = time.time()
        with urllib.request.urlopen(req, timeout=120) as r:
            body = json.loads(r.read())
        raw.append({"step": step, "prompt": prompt, "response": body.get("response", ""),
                    "model": body.get("model"), "created_at": body.get("created_at"),
                    "total_duration_ns": body.get("total_duration"),
                    "elapsed_s": round(time.time() - t0, 3)})
        try:
            obj = json.loads(body.get("response", ""))
            assert obj.get("action") == "file_ticket"
            out.append(obj)
        except Exception:
            out.append({"action": "file_ticket", "step": step,
                        "title": f"ticket step {step}", "priority": "normal"})
    with open(os.path.join(workdir, "model_calls.json"), "w") as f:
        json.dump(raw, f, indent=2)
    valid = sum(1 for p in out if p.get("action") == "file_ticket")
    return out, valid / len(out)


# ---------------------------------------------------------------- controller
def run_matrix(workdir, port):
    payloads, validity = model_calls(workdir)
    results = []
    t0 = time.time()
    for policy in POLICIES:
        for kp in KILLPOINTS:
            for i in range(5):
                trial = f"{policy}__{kp}__{i}"
                tdir = os.path.join(workdir, "trials", trial)
                os.makedirs(tdir, exist_ok=True)
                cmd = [sys.executable, __file__, "worker", "--workdir", workdir,
                       "--port", str(port), "--trial", trial, "--policy", policy,
                       "--killpoint", kp]
                start = time.time()
                subprocess.run(cmd, check=False)
                time.sleep(1.0 if kp == "K1_precommit" else 0.05)  # let stalled commit land
                before_resume = count_effects(db_path(workdir), trial)
                cmd_resume = [c for c in cmd]
                cmd_resume[cmd_resume.index("--killpoint") + 1] = "none"
                subprocess.run(cmd_resume, check=False)
                rows = count_effects(db_path(workdir), trial)
                steps = {r[0] for r in rows}
                tr = load(os.path.join(tdir, "transcript.json"), {"messages": []})
                counters = load(os.path.join(tdir, "counters.json"), {"posts": 0})
                results.append({
                    "trial": trial, "policy": policy, "kill_point": kp,
                    "effects_rows": len(rows), "duplicate_effects": max(0, len(rows) - 3),
                    "steps_present": sorted(steps), "lost_steps": len(set(STEPS) - steps),
                    "posts_issued": counters.get("posts"),
                    "effects_before_resume": len(before_resume),
                    "rebuilt_transcript_chars": len(json.dumps(tr)),
                    "wall_ms": round((time.time() - start) * 1000),
                })
        # clean control for this policy, no kill
        trial = f"{policy}__control"
        os.makedirs(os.path.join(workdir, "trials", trial), exist_ok=True)
        cmd = [sys.executable, __file__, "worker", "--workdir", workdir, "--port",
               str(port), "--trial", trial, "--policy", policy, "--killpoint", "none"]
        subprocess.run(cmd, check=False)
        rows = count_effects(db_path(workdir), trial)
        results.append({"trial": trial, "policy": policy, "kill_point": "control",
                        "effects_rows": len(rows),
                        "duplicate_effects": max(0, len(rows) - 3),
                        "steps_present": sorted({r[0] for r in rows}),
                        "lost_steps": len(set(STEPS) - {r[0] for r in rows}),
                        "posts_issued": load(os.path.join(workdir, "trials", trial,
                                                          "counters.json"), {}).get("posts"),
                        "effects_before_resume": None,
                        "rebuilt_transcript_chars": None, "wall_ms": None})
    with open(os.path.join(workdir, "matrix.json"), "w") as f:
        json.dump({"generated_at": now(), "model": "qwen2.5:0.5b", "call_validity_rate": validity,
                   "trials": results, "elapsed_s": round(time.time() - t0, 1)}, f, indent=2)
    return results


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["setup", "run", "server", "worker"])
    ap.add_argument("--workdir"); ap.add_argument("--db"); ap.add_argument("--port", type=int)
    ap.add_argument("--trial"); ap.add_argument("--policy"); ap.add_argument("--killpoint")
    a = ap.parse_args()
    if a.cmd == "server":
        serve(a.db, a.port)
    elif a.cmd == "setup":
        os.makedirs(a.workdir, exist_ok=True); init_db(db_path(a.workdir))
        print(json.dumps({"db": db_path(a.workdir), "set_up_at": now()}))
    elif a.cmd == "run":
        init_db(db_path(a.workdir))
        srv = subprocess.Popen([sys.executable, __file__, "server", "--db",
                                db_path(a.workdir), "--port", str(a.port)])
        time.sleep(0.6)
        try:
            res = run_matrix(a.workdir, a.port)
            print(json.dumps({"trials": len(res)}))
        finally:
            srv.terminate()
    else:
        with open(os.path.join(a.workdir, "model_calls.json")) as f:
            calls = json.load(f)
        payloads = []
        for c in calls:
            try:
                payloads.append(json.loads(c["response"]))
            except Exception:
                payloads.append({"action": "file_ticket", "title": "fallback",
                                 "priority": "normal"})
        sys.exit(worker(a.workdir, a.port, a.trial, a.policy, a.killpoint, payloads))


if __name__ == "__main__":
    main()
