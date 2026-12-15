#!/usr/bin/env python3
"""Quantized agent-memory embedding recall fixture (deterministic, local-only).

Nothing here is host-specific: the evidence directory is derived from this
file's location (repo/research/evidence/<slug>/), so a fresh checkout runs as
is. Override with ROCKB_TREE (repository root) or ROCKB_EVIDENCE_DIR.
"""
import json, math, os, struct, time, urllib.request
from datetime import datetime, timezone
from pathlib import Path

SLUG = "agent-memory-embedding-quantization-recall-2026"
TREE = os.environ.get("ROCKB_TREE") or str(Path(__file__).resolve().parents[3])
EVID = os.environ.get("ROCKB_EVIDENCE_DIR") or os.path.join(TREE, "research", "evidence", SLUG)
OLLAMA = "http://127.0.0.1:11434"
MODELS = ["nomic-embed-text:latest", "all-minilm:latest", "snowflake-arctic-embed:33m"]
# Recorded metadata only. The fixture below is built from the fixed ENVS /
# COMPONENTS / ATTRS tables and the SUFFIX replicas, with no sampling, so the
# seed documents the run rather than driving generation.
SEED = 20261212


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def log(*a):
    print(*a, flush=True)


ENVS = ["staging", "production", "canary", "eu-west", "us-east", "ap-south", "preview", "qa", "beta", "on-call"]
COMPONENTS = ["ingest worker", "retrieval shard", "memory compactor", "dedupe job", "embedding sidecar",
              "citation resolver", "summary builder", "vector index", "fact extractor", "conflict resolver"]
ATTRS = [("batch size", ["512", "384", "256", "1000", "128"]),
         ("similarity floor", ["0.72", "0.68", "0.81", "0.63", "0.77"]),
         ("retention window", ["30 days", "14 days", "90 days", "7 days", "180 days"]),
         ("top-k", ["5", "8", "20", "3", "12"]),
         ("timeout", ["30 s", "90 s", "45 s", "120 s", "15 s"]),
         ("retry limit", ["3", "5", "2", "7", "1"]),
         ("max chunk tokens", ["256", "512", "1024", "192", "384"]),
         ("eviction policy", ["LRU", "FIFO", "TTL-first", "size-weighted", "manual"]),
         ("similarity metric", ["cosine", "dot product", "euclidean", "cosine", "dot product"]),
         ("write mode", ["append-only", "upsert by id", "append-only", "copy-on-write", "upsert by id"])]

facts = []
for ti, comp in enumerate(COMPONENTS):
    attr, vals = ATTRS[ti]
    for ei, env in enumerate(ENVS):
        facts.append({"id": f"F{len(facts):03d}", "topic": comp, "env": env, "attr": attr,
                      "value": vals[ei % len(vals)],
                      "text": f"In the {env} environment the {comp} is configured with {attr} {vals[ei % len(vals)]}."})
assert len(facts) == 100
base = list(facts)
SUFFIX = ["", " This is recorded in the runbook.", " The value is pinned in code.",
          " It was raised after the incident review."]
for rep in range(2):
    for f in base:
        facts.append({"id": f"F{len(facts):03d}", "topic": f["topic"], "env": f["env"], "attr": f["attr"],
                      "value": f["value"],
                      "text": f["text"] + SUFFIX[(rep * 7 + int(f["id"][1:])) % 4]})
assert len(facts) == 300, len(facts)

QUERY_TMPL = ["What {attr} does the {env} {comp} use?",
              "Which {attr} is set for the {comp} in {env}?",
              "Tell me the {attr} configured for the {env} {comp}."]
queries = []
for ci, comp in enumerate(COMPONENTS):
    attr = ATTRS[ci][0]
    for ei, env in enumerate(ENVS[:4]):
        cand = [f for f in facts if f["topic"] == comp and f["env"] == env and f["attr"] == attr]
        tgt = cand[(ci + ei) % len(cand)]
        i = len(queries)
        queries.append({"qid": f"Q{i:02d}", "text": QUERY_TMPL[i % 3].format(attr=attr, comp=comp, env=env),
                        "target": tgt["id"]})
assert len(queries) == 40, len(queries)
for q in queries:
    t = next(f for f in facts if f["id"] == q["target"])
    near = sum(1 for f in facts if f["id"] != t["id"] and f["topic"] == t["topic"]
               and f["env"] == t["env"] and f["attr"] == t["attr"])
    same = sum(1 for f in facts if f["id"] != t["id"] and f["topic"] == t["topic"]) - near
    q["band_counts"] = {"near_duplicate": near, "same_topic": same,
                        "different_topic": len(facts) - 1 - near - same}


def embed(model, texts, batch=32):
    out = []
    for i in range(0, len(texts), batch):
        body = json.dumps({"model": model, "input": texts[i:i + batch]}).encode()
        for attempt in range(3):
            try:
                req = urllib.request.Request(OLLAMA + "/api/embed", data=body,
                                             headers={"Content-Type": "application/json"})
                with urllib.request.urlopen(req, timeout=180) as r:
                    out.extend(json.loads(r.read())["embeddings"])
                break
            except Exception as e:
                if attempt == 2:
                    raise
                log(f"  retry {model} @{i}: {e}")
                time.sleep(2)
    return out


def api_show(model):
    req = urllib.request.Request(OLLAMA + "/api/show", data=json.dumps({"model": model}).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read())


def cos(a, b):
    na = math.sqrt(sum(x * x for x in a)); nb = math.sqrt(sum(x * x for x in b))
    return 0.0 if na == 0 or nb == 0 else sum(x * y for x, y in zip(a, b)) / (na * nb)


def q_int8(v):
    m = max(abs(x) for x in v) or 1.0
    return [round(x / m * 127.0) * m / 127.0 for x in v]


def q_f16(v):
    return list(struct.unpack("<%de" % len(v), struct.pack("<%de" % len(v), *v)))


def q_bin(v):
    return [1 if x >= 0 else 0 for x in v]


ids = [f["id"] for f in facts]
fact_texts = [f["text"] for f in facts]
query_texts = [q["text"] for q in queries]
t00 = time.time()

results = {"fixture": {"slug": SLUG, "seed": SEED, "n_facts": len(facts), "n_queries": len(queries),
                       "created_at": now(), "host_note": "CPU-only host, loopback Ollama /api/embed"},
           "models": {},
           "queries": [{"qid": q["qid"], "text": q["text"], "target": q["target"],
                        "band_counts": q["band_counts"]} for q in queries],
           "facts_meta": [{"id": f["id"], "topic": f["topic"], "env": f["env"], "attr": f["attr"],
                           "value": f["value"]} for f in facts]}
with urllib.request.urlopen(OLLAMA + "/api/version", timeout=10) as r:
    results["fixture"]["ollama_version"] = json.loads(r.read())["version"]

for model in MODELS:
    mt = time.time()
    show = api_show(model)
    digest = show.get("digest", "")
    info = show.get("model_info", {})
    fv = embed(model, fact_texts)
    qv = embed(model, query_texts)
    w = len(fv[0])
    assert all(len(v) == w for v in fv)

    reps = embed(model, [fact_texts[0]] * 3)
    det = max(max(abs(a - b) for a, b in zip(reps[0], reps[1])),
              max(abs(a - b) for a, b in zip(reps[0], reps[2])))
    ident = reps[0] == reps[1] == reps[2]
    norms = [round(math.sqrt(sum(x * x for x in v)), 4) for v in fv[:3]]
    log(f"[{model}] w={w} digest={digest[:12]} det={det!r} identical={ident} norms={norms}")

    arms_f32 = {"float32": (fv, 4 * w), "int8": ([q_int8(v) for v in fv], w), "float16": ([q_f16(v) for v in fv], 2 * w)}
    qvecs = {"float32": qv, "int8": [q_int8(v) for v in qv], "float16": [q_f16(v) for v in qv]}
    per = {}
    base_top1 = base_rank = base_scores = None

    for arm, (vecs, bpv) in arms_f32.items():
        r1 = r5 = 0; ranks = []; top1 = {}; mrows = []
        for q, qvec in zip(queries, qvecs[arm]):
            sc = {fid: cos(qvec, v) for fid, v in zip(ids, vecs)}
            order = sorted(ids, key=lambda f: (-sc[f], f))
            rank_of = {fid: i + 1 for i, fid in enumerate(order)}
            r = rank_of[q["target"]]; ranks.append(r); top1[q["qid"]] = order[0]
            r1 += r == 1; r5 += r <= 5
            bd = max((f for f in ids if f != q["target"]), key=lambda f: sc[f])
            mrows.append({"qid": q["qid"], "target": q["target"],
                          "arm_margin": round(sc[q["target"]] - sc[bd], 6),
                          "arm_best_distractor": bd,
                          "arm_target_score": round(sc[q["target"]], 6),
                          "arm_best_distractor_score": round(sc[bd], 6),
                          "arm_target_rank": r})
        # float32 reference scores per query for margin of flips
        if arm == "float32":
            base_top1 = dict(top1)
            base_rank = {m["qid"]: m["arm_target_rank"] for m in mrows}
            base_scores = {(m["qid"]): {"target_score": m["arm_target_score"],
                                        "best_distractor": m["arm_best_distractor"],
                                        "best_distractor_score": m["arm_best_distractor_score"],
                                        "margin": m["arm_margin"]} for m in mrows}
        flips = []
        if base_top1 is not None and arm != "float32":
            for qid in [q["qid"] for q in queries]:
                if top1[qid] != base_top1[qid]:
                    b = base_scores[qid]
                    row = next(m for m in mrows if m["qid"] == qid)
                    flips.append({"qid": qid, "float32_top1": base_top1[qid], "arm_top1": top1[qid],
                                  "float32_target_rank": base_rank[qid],
                                  "float32_margin": b["margin"],
                                  "float32_target_score": b["target_score"],
                                  "float32_best_distractor": b["best_distractor"],
                                  "float32_best_distractor_score": b["best_distractor_score"],
                                  "arm_target_rank": row["arm_target_rank"],
                                  "arm_target_score": row["arm_target_score"],
                                  "arm_best_distractor": row["arm_best_distractor"],
                                  "arm_best_distractor_score": row["arm_best_distractor_score"],
                                  "arm_margin": row["arm_margin"]})
        per[arm] = {"recall_at_1": r1 / len(queries), "recall_at_5": r5 / len(queries),
                    "recall_at_1_count": r1, "recall_at_5_count": r5,
                    "mean_target_rank": round(sum(ranks) / len(ranks), 4), "max_target_rank": max(ranks),
                    "bytes_per_vector": bpv, "store_bytes": bpv * len(facts),
                    "top1_flips_vs_float32": len(flips), "flips": flips, "per_query": mrows}

    # binary + optional exact rerank
    bins = [q_bin(v) for v in fv]
    qbins = [q_bin(v) for v in qv]
    bin_bpv = math.ceil(w / 8)
    for mode, rerank in (("binary", False), ("binary_rerank20", True)):
        r1 = r5 = 0; ranks = []; top1 = {}; mrows = []
        for q, qs in zip(queries, qbins):
            ham = sorted(((sum(1 for a, b in zip(s, qs) if a != b), fid) for fid, s in zip(ids, bins)),
                         key=lambda t: (t[0], t[1]))
            if rerank:
                cand = [fid for _, fid in ham[:20]]
                exact = sorted(((cos(qv[queries.index(q)], v), fid) for fid, v in zip(ids, fv) if fid in cand),
                               key=lambda t: (-t[0], t[1]))
                rest = [fid for _, fid in ham[20:]]
                order = [fid for _, fid in exact] + rest
            else:
                order = [fid for _, fid in ham]
            rank_of = {fid: i + 1 for i, fid in enumerate(order)}
            r = rank_of[q["target"]]; ranks.append(r); top1[q["qid"]] = order[0]
            r1 += r == 1; r5 += r <= 5
            sc = {fid: cos(qv[queries.index(q)], v) for fid, v in zip(ids, fv)}
            bd = max((f for f in ids if f != q["target"]), key=lambda f: sc[f])
            mrows.append({"qid": q["qid"], "target": q["target"],
                          "arm_margin": round(sc[q["target"]] - sc[bd], 6),
                          "arm_best_distractor": bd,
                          "arm_target_score": round(sc[q["target"]], 6),
                          "arm_best_distractor_score": round(sc[bd], 6),
                          "arm_target_rank": r})
        flips = [{"qid": qid, "float32_top1": base_top1[qid], "arm_top1": top1[qid],
                  "float32_target_rank": base_rank[qid],
                  "float32_margin": base_scores[qid]["margin"],
                  "float32_target_score": base_scores[qid]["target_score"],
                  "float32_best_distractor": base_scores[qid]["best_distractor"],
                  "float32_best_distractor_score": base_scores[qid]["best_distractor_score"],
                  "arm_target_rank": next(m["arm_target_rank"] for m in mrows if m["qid"] == qid),
                  "arm_margin": next(m["arm_margin"] for m in mrows if m["qid"] == qid)}
                 for qid in [q["qid"] for q in queries] if top1[qid] != base_top1[qid]]
        per[mode] = {"recall_at_1": r1 / len(queries), "recall_at_5": r5 / len(queries),
                     "recall_at_1_count": r1, "recall_at_5_count": r5,
                     "mean_target_rank": round(sum(ranks) / len(ranks), 4), "max_target_rank": max(ranks),
                     "bytes_per_vector": bin_bpv, "store_bytes": bin_bpv * len(facts),
                     "top1_flips_vs_float32": len(flips), "flips": flips, "per_query": mrows}

    results["models"][model] = {
        "digest": digest, "vector_width": w,
        "model_info": {k: v for k, v in info.items() if k.endswith(("embedding_length", "context_length"))},
        "determinism": {"repeats": 3, "text": fact_texts[0], "max_abs_diff": det, "byte_identical": ident,
                        "vector_norms_first3": norms},
        "arms": per, "elapsed_s": round(time.time() - mt, 2)}
    log(f"[{model}] f32 R@1/R@5={per['float32']['recall_at_1']}/{per['float32']['recall_at_5']} "
        f"int8 flips={per['int8']['top1_flips_vs_float32']} R@5={per['int8']['recall_at_5']} "
        f"f16 flips={per['float16']['top1_flips_vs_float32']} R@5={per['float16']['recall_at_5']} "
        f"bin R@5={per['binary']['recall_at_5']} binRerank R@5={per['binary_rerank20']['recall_at_5']} "
        f"| {time.time()-mt:.1f}s")

results["total_elapsed_s"] = round(time.time() - t00, 2)
results["finished_at"] = now()
os.makedirs(EVID, exist_ok=True)
with open(os.path.join(EVID, "results.json"), "w") as fh:
    json.dump(results, fh, indent=1)
log("WROTE results.json in", results["total_elapsed_s"], "s")
