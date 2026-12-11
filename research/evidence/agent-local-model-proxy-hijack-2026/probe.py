"""Drive the loopback proxy matrix and write one CSV row per HTTP request.

Loopback only. Each cell: where the bytes landed (target vs proxy log delta),
the outcome class, the exact error text, and wall time.
"""
import csv
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import proxy_fixture as fx  # noqa: E402

OUT = os.path.join(os.environ["PROBE_OUT_DIR"], "matrix.csv")
PROXY_DEAD_PORT = 18898
TARGET = 18434
PROXY = 18899
TIMEOUT = 5.0

PROXY_SUFFIXES = ("HTTP_PROXY", "http_proxy", "HTTPS_PROXY", "https_proxy",
                  "ALL_PROXY", "all_proxy", "NO_PROXY", "no_proxy")

NODE_SRC = """
const url = process.argv[1];
const t0 = Date.now();
fetch(url, {signal: AbortSignal.timeout(5000)})
  .then(async (r) => {
    const b = await r.text();
    console.log(JSON.stringify({ok: true, status: r.status, body: b, ms: Date.now() - t0,
      via: process.env.NODE_USE_ENV_PROXY === "1" ? "env-proxy-enabled" : "direct"}));
  })
  .catch((e) => {
    const c = e.cause ? ` cause=${e.cause.code || e.cause.name}: ${e.cause.message}` : "";
    console.log(JSON.stringify({ok: false, err: `${e.name}: ${e.message}${c}`, ms: Date.now() - t0}));
  });
"""


def clean_env(extra):
    env = {k: v for k, v in os.environ.items() if k not in PROXY_SUFFIXES}
    env.update(extra)
    return env


def env_for(case):
    P = f"http://127.0.0.1:{PROXY}"
    D = f"http://127.0.0.1:{PROXY_DEAD_PORT}"
    table = {
        "proxy_alive_200": {"HTTP_PROXY": P, "http_proxy": P},
        "proxy_alive_502": {"HTTP_PROXY": P, "http_proxy": P},
        "proxy_dead": {"HTTP_PROXY": D, "http_proxy": D},
        "no_proxy_std": {"HTTP_PROXY": P, "http_proxy": P,
                         "NO_PROXY": "127.0.0.1,localhost", "no_proxy": "127.0.0.1,localhost"},
        "no_env": {},
        "upper_only": {"HTTP_PROXY": P},
        "lower_only": {"http_proxy": P},
        "np_127": {"HTTP_PROXY": P, "http_proxy": P, "NO_PROXY": "127.0.0.1", "no_proxy": "127.0.0.1"},
        "np_localhost": {"HTTP_PROXY": P, "http_proxy": P, "NO_PROXY": "localhost", "no_proxy": "localhost"},
        "np_dot_localhost": {"HTTP_PROXY": P, "http_proxy": P, "NO_PROXY": ".localhost", "no_proxy": ".localhost"},
        "np_cidr": {"HTTP_PROXY": P, "http_proxy": P, "NO_PROXY": "127.0.0.0/8", "no_proxy": "127.0.0.0/8"},
        "np_host_port": {"HTTP_PROXY": P, "http_proxy": P,
                         "NO_PROXY": "127.0.0.1:18434", "no_proxy": "127.0.0.1:18434"},
    }
    return table[case]


def counts():
    def n(path):
        if not os.path.exists(path):
            return 0
        with open(path, encoding="utf-8") as fh:
            return sum(1 for _ in fh)
    return n(fx.TARGET_LOG), n(fx.PROXY_LOG)


def classify(body):
    text = body.strip()
    if "qwen2.5-coder" in text:
        return "target_ollama_json"
    if text == '{"models":[]}':
        return "proxy_empty_models_200"
    if "502 Bad Gateway" in text:
        return "proxy_html_502"
    if not text:
        return "empty_body"
    return "other:" + text[:60]


def run_curl(url, env, bodyfile):
    proc = subprocess.run(
        ["curl", "-sS", "-m", str(int(TIMEOUT)), "-o", bodyfile,
         "-w", "%{http_code}", url],
        capture_output=True, text=True, env=env, timeout=TIMEOUT + 8,
    )
    body = ""
    if os.path.exists(bodyfile):
        body = open(bodyfile, encoding="utf-8", errors="replace").read()
    return {"exit": proc.returncode, "code": proc.stdout.strip(),
            "body": body, "err": proc.stderr.strip()[:300], "ms": None}


def run_urllib(url, env, _bodyfile):
    saved = {k: os.environ.get(k) for k in PROXY_SUFFIXES}
    for k in PROXY_SUFFIXES:
        os.environ.pop(k, None)
    os.environ.update(env)
    t0 = time.time()
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler())
        with opener.open(url, timeout=TIMEOUT) as resp:
            body = resp.read().decode("utf-8", "replace")
            return {"exit": 0, "code": str(resp.status), "body": body, "err": "",
                    "ms": int((time.time() - t0) * 1000)}
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", "replace")
        return {"exit": 0, "code": str(exc.code), "body": body, "err": f"HTTPError {exc.code}",
                "ms": int((time.time() - t0) * 1000)}
    except Exception as exc:  # noqa: BLE001
        reason = getattr(exc, "reason", None)
        return {"exit": 1, "code": "000",
                "body": "", "err": f"{type(exc).__name__}: {exc}"
                                   + (f" (reason={reason})" if reason else ""),
                "ms": int((time.time() - t0) * 1000)}
    finally:
        for k in PROXY_SUFFIXES:
            os.environ.pop(k, None)
        for k, v in saved.items():
            if v is not None:
                os.environ[k] = v


def run_requests(url, env, _bodyfile):
    import requests
    saved = {k: os.environ.get(k) for k in PROXY_SUFFIXES}
    for k in PROXY_SUFFIXES:
        os.environ.pop(k, None)
    os.environ.update(env)
    t0 = time.time()
    try:
        resp = requests.get(url, timeout=TIMEOUT)
        return {"exit": 0, "code": str(resp.status_code), "body": resp.text, "err": "",
                "ms": int((time.time() - t0) * 1000)}
    except Exception as exc:  # noqa: BLE001
        msg = f"{type(exc).__name__}: {exc}"
        inner = getattr(exc, "args", None)
        if inner and isinstance(inner[0], BaseException):
            msg = f"{type(exc).__name__}: {inner[0]}"
        return {"exit": 1, "code": "000", "body": "", "err": msg[:300],
                "ms": int((time.time() - t0) * 1000)}
    finally:
        for k in PROXY_SUFFIXES:
            os.environ.pop(k, None)
        for k, v in saved.items():
            if v is not None:
                os.environ[k] = v


def run_node(url, env, _bodyfile):
    if not env.get("NODE_USE_ENV_PROXY"):
        env = dict(env)
        env.pop("NODE_USE_ENV_PROXY", None)
    proc = subprocess.run(["node", "-e", NODE_SRC, url], capture_output=True,
                          text=True, env=env, timeout=TIMEOUT + 10)
    try:
        payload = json.loads(proc.stdout.strip().splitlines()[-1])
    except Exception:  # noqa: BLE001
        return {"exit": proc.returncode, "code": "000", "body": "",
                "err": (proc.stderr.strip() or proc.stdout.strip())[:300], "ms": None}
    if payload.get("ok"):
        return {"exit": 0, "code": str(payload["status"]), "body": payload["body"],
                "err": "", "ms": payload["ms"]}
    return {"exit": 1, "code": "000", "body": "", "err": payload["err"][:300],
            "ms": payload.get("ms")}


CLIENTS = {
    "curl": run_curl,
    "urllib": run_urllib,
    "requests": run_requests,
    "node_fetch": run_node,
    "node_fetch_envproxy": run_node,
}


def one(batch, client, host, case, rep, env_extra, rows):
    target_before, proxy_before = counts()
    url = f"http://{host}:{TARGET}/api/tags"
    env = clean_env(env_extra)
    bodyfile = os.path.join(os.environ["PROBE_OUT_DIR"], "body.tmp")
    if os.path.exists(bodyfile):
        os.remove(bodyfile)
    t0 = time.time()
    try:
        res = CLIENTS[client](url, env, bodyfile)
    except subprocess.TimeoutExpired:
        res = {"exit": 124, "code": "000", "body": "", "err": "client hard timeout", "ms": None}
    wall = int((time.time() - t0) * 1000)
    target_after, proxy_after = counts()
    landed = []
    if target_after > target_before:
        landed.append("target")
    if proxy_after > proxy_before:
        landed.append("proxy")
    kind = classify(res["body"])
    if res["exit"] != 0 and res["code"] in ("000", ""):
        outcome = "error"
    elif kind == "target_ollama_json":
        outcome = "ok_target_body"
    elif kind == "proxy_empty_models_200":
        outcome = "silent_proxy_200"
    elif kind == "proxy_html_502":
        outcome = "proxy_502"
    else:
        outcome = "other_http_" + str(res["code"])
    rows.append({
        "batch": batch, "client": client, "host": host, "env_case": case, "rep": rep,
        "target_hits": target_after - target_before,
        "proxy_hits": proxy_after - proxy_before,
        "landed_on": "+".join(landed) or "none",
        "env_summary": ";".join(f"{k}={v}" for k, v in sorted(env_extra.items())),
        "http_code": res["code"], "exit_code": res["exit"],
        "outcome": outcome, "body_kind": kind,
        "error_text": (res["err"] or "").replace("\n", " ")[:260],
        "wall_ms": res["ms"] if res["ms"] is not None else wall,
    })


def main():
    fx.start()
    os.environ.update(clean_env({}))
    for k in PROXY_SUFFIXES:
        os.environ.pop(k, None)
    rows = []
    main_cases = ["proxy_alive_200", "proxy_alive_502", "proxy_dead", "no_proxy_std", "no_env"]
    for client in CLIENTS:
        for host in ("127.0.0.1", "localhost"):
            for case in main_cases:
                if case == "no_proxy_std" and client != "curl" and client != "node_fetch_envproxy":
                    if client != "requests":
                        pass
                extra = env_for(case)
                if client == "node_fetch_envproxy":
                    extra = dict(extra, NODE_USE_ENV_PROXY="1")
                fx.ProxyHandler.mode = "bad" if case == "proxy_alive_502" else "ok"
                for rep in (1, 2, 3):
                    one("main", client, host, case, rep, extra, rows)
    grammar = ["np_127", "np_localhost", "np_dot_localhost", "np_cidr", "np_host_port"]
    for client in ("curl", "urllib", "requests", "node_fetch_envproxy"):
        for host in ("127.0.0.1", "localhost"):
            for case in grammar:
                extra = env_for(case)
                if client == "node_fetch_envproxy":
                    extra = dict(extra, NODE_USE_ENV_PROXY="1")
                fx.ProxyHandler.mode = "ok"
                for rep in (1, 2):
                    one("grammar", client, host, case, rep, extra, rows)
    for client in ("curl", "urllib", "requests", "node_fetch_envproxy"):
        for host in ("127.0.0.1", "localhost"):
            for case in ("upper_only", "lower_only"):
                extra = env_for(case)
                if client == "node_fetch_envproxy":
                    extra = dict(extra, NODE_USE_ENV_PROXY="1")
                fx.ProxyHandler.mode = "ok"
                for rep in (1, 2):
                    one("case", client, host, case, rep, extra, rows)
    with open(OUT, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    print(f"rows={len(rows)} csv={OUT}")
    summary = {}
    for r in rows:
        summary.setdefault((r["batch"], r["client"], r["host"], r["env_case"]), set()).add(
            (r["landed_on"], r["outcome"]))
    for key in sorted(summary):
        print(key, "->", sorted(summary[key]))


if __name__ == "__main__":
    main()
