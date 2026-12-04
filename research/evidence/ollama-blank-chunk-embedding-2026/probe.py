import json, math, time, urllib.request, hashlib, os, sys

BASE = "http://127.0.0.1:11434"
SLUG = "ollama-blank-chunk-embedding-2026"
OUT = os.path.join("research", "evidence", SLUG)

BLANKS = {"empty": "", "spaces": "   ", "newline": "\n", "tab": "\t", "space_newline": "  \n "}
FACTS = [
 "The staging database replica is read-only and refreshes every six hours.",
 "Deploys to production require approval from the on-call engineer.",
 "The billing API rate limit is 120 requests per minute per tenant.",
 "Backups are retained for 35 days in the eu-west-1 region.",
 "The nightly ETL job starts at 02:15 UTC and takes about 40 minutes.",
 "Customer PII must be encrypted at rest using AES-256.",
 "The legacy auth service is deprecated and removed in Q3 2027.",
 "Feature flags are evaluated per user with a 30 second cache.",
 "The analytics pipeline drops events older than 90 days.",
 "Support tickets are triaged within 4 business hours.",
 "The mobile app stores a local cache capped at 200 MB.",
 "Incident reviews are due within five working days of resolution.",
]

def post(path, body, timeout=180):
    req = urllib.request.Request(BASE + path, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = json.load(r)
        return r.status, data, round(time.time() - t0, 2)

def vecs(data, path):
    if path == "/api/embed":
        return [list(map(float, v)) for v in data["embeddings"]]
    return [list(map(float, d["embedding"])) for d in data["data"]]

def cos(a, b):
    na = math.sqrt(sum(x*x for x in a)); nb = math.sqrt(sum(x*x for x in b))
    return sum(x*y for x, y in zip(a, b)) / (na * nb)

def norm(a):
    return math.sqrt(sum(x*x for x in a))

def probe(model, path):
    rec = {"model": model, "endpoint": path, "calls": {}}
    texts = list(BLANKS.values()) + FACTS
    status, data, secs = post(path, {"model": model, "input": texts})
    emb = vecs(data, path)
    rec["calls"]["batch_17_mixed"] = {
        "status": status, "input_count": len(texts), "returned": len(emb),
        "dims": len(emb[0]) if emb else 0, "seconds": secs,
        "alignment_holds": len(emb) == len(texts)}
    bl = emb[:5]; fa = emb[5:]
    rec["blank_pairwise_cosine"] = {f"{a}|{b}": round(cos(bl[i], bl[j]), 6)
        for i, a in enumerate(BLANKS) for j, b in enumerate(BLANKS) if i < j}
    rec["blank_norms"] = {k: round(norm(v), 6) for k, v in zip(BLANKS, bl)}
    rec["blank_vs_fact"] = {
        "min": round(min(cos(v, f) for v in bl for f in fa), 6),
        "max": round(max(cos(v, f) for v in bl for f in fa), 6)}
    ff = [cos(fa[i], fa[j]) for i in range(len(fa)) for j in range(i+1, len(fa))]
    rec["fact_fact"] = {"mean": round(sum(ff)/len(ff), 6), "min": round(min(ff), 6),
                        "max": round(max(ff), 6)}
    # single blank alone
    s2, d2, sec2 = post(path, {"model": model, "input": [""]})
    e2 = vecs(d2, path)
    rec["calls"]["single_empty"] = {"status": s2, "returned": len(e2),
        "dims": len(e2[0]) if e2 else 0, "norm": round(norm(e2[0]), 6) if e2 else None,
        "seconds": sec2}
    # empty list
    try:
        s3, d3, sec3 = post(path, {"model": model, "input": []})
        rec["calls"]["empty_list"] = {"status": s3, "returned": len(vecs(d3, path)),
                                      "seconds": sec3}
    except Exception as e:
        rec["calls"]["empty_list"] = {"error": f"{type(e).__name__}: {e}"}
    # blank repeated 3x in a batch with facts interleaved (position fidelity)
    mix = [FACTS[0], "", FACTS[1], "   ", FACTS[2]]
    s4, d4, sec4 = post(path, {"model": model, "input": mix})
    e4 = vecs(d4, path)
    rec["calls"]["interleaved_5"] = {"status": s4, "returned": len(e4), "dims": len(e4[0]),
        "seconds": sec4,
        "blank_slots_equal_other_blanks": bool(len(e4) == 5 and abs(cos(e4[1], e4[3]) - 1.0) < 1e-6)}
    return rec

models = ["nomic-embed-text", "snowflake-arctic-embed:33m", "all-minilm"]
results = {"slug": SLUG, "collected_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
           "ollama_version": json.load(urllib.request.urlopen(BASE + "/api/version"))["version"],
           "host": "CPU only, no GPU", "fixture": {"blanks": BLANKS, "facts": FACTS},
           "conditions": []}
for m in models:
    for p in ("/api/embed", "/v1/embeddings"):
        try:
            results["conditions"].append(probe(m, p))
            print("ok", m, p, flush=True)
        except Exception as e:
            results["conditions"].append({"model": m, "endpoint": p,
                                          "error": f"{type(e).__name__}: {e}"})
            print("fail", m, p, e, flush=True)

os.makedirs(OUT, exist_ok=True)
raw = json.dumps(results, indent=1, sort_keys=True)
open(os.path.join(OUT, "blank_probe_raw.json"), "w").write(raw + "\n")
print(raw[:2200])
