#!/usr/bin/env python3
"""Generate fixtures, embed with a local Ollama model, and score recall.

Run:  python3 run_experiment.py --out results.json [--deadline EPOCH]

Everything is exact-cosine over the returned vectors; no index library,
no approximate search, CPU only. Deterministic fixture (fixed seeds).
"""
import argparse
import json
import math
import random
import time
import urllib.request
from pathlib import Path

OLLAMA = "http://127.0.0.1:11434/api/embed"
NS = ["deploy", "billing", "support"]
ENTS = [f"{ns}-{i:02d}" for ns in NS for i in range(10)]

# (namespace, attribute key, phrasing templates for fact / probe, value list)
ATTRS = {
    "deploy": [
        ("key rotation interval", "{e} rotates its deploy key every {v} days.",
         "search_query: How many days pass before the deploy key for {e} rotates?",
         "search_query: What is the deploy-key rotation period configured for {e}?",
         list(range(10, 101, 10))),
        ("retry limit", "The maximum retry count for {e} is {v}.",
         "search_query: How many retries is {e} allowed before it gives up?",
         "search_query: What retry ceiling does {e} use?",
         list(range(1, 11))),
    ],
    "billing": [
        ("invoice day", "Invoices for {e} are issued on day {v} of each month.",
         "search_query: On which day of the month does {e} get invoiced?",
         "search_query: What is the monthly invoice date for {e}?",
         [1, 3, 5, 7, 9, 11, 13, 15, 17, 19]),
        ("dunning window", "Past-due accounts for {e} enter dunning after {v} days.",
         "search_query: How long does {e} wait before dunning a past-due account?",
         "search_query: What grace period precedes dunning for {e}?",
         list(range(2, 22, 2))),
    ],
    "support": [
        ("first response target", "The first-response target for {e} tickets is {v} minutes.",
         "search_query: What first-response time is promised for {e} tickets?",
         "search_query: How quickly must support answer a {e} ticket first?",
         list(range(5, 55, 5))),
        ("escalation window", "Tickets from {e} escalate after {v} hours without a reply.",
         "search_query: After how many hours does a {e} ticket escalate?",
         "search_query: What is the escalation deadline for {e} tickets?",
         list(range(1, 11))),
    ],
}

DOC_TEMPLATES = [
    "{e}: {attr} is {v}.",
    "For {e}, the {attr} is set to {v}.",
    "Configuration note - {e} - {attr}: {v}.",
]


def build_fixture(seed=20261125):
    rng = random.Random(seed)
    facts, probes = [], []
    for ns in NS:
        for i, e in enumerate([x for x in ENTS if x.startswith(ns + "-")]):
            for a, (attr, doc_t, q1, q2, vals) in enumerate(ATTRS[ns]):
                v = vals[i]
                fid = f"{ns}-{i:02d}-{a}"
                docs = [DOC_TEMPLATES[k].format(e=e, attr=attr, v=v) for k in range(3)]
                facts.append({"id": fid, "namespace": ns, "attribute": attr,
                              "value": str(v), "docs": docs})
    rng.seed(seed)
    for ns in NS:
        ns_facts = [f for f in facts if f["namespace"] == ns]
        for f in ns_facts[:10]:  # 10 probes per namespace, 30 total
            a = int(f["id"].split("-")[-1])
            _, _, q1, q2, _ = ATTRS[ns][a]
            e = f["id"].rsplit("-", 1)[0]
            tmpl = q1 if rng.random() < 0.5 else q2
            probes.append({"q": tmpl.format(e=e), "fact_id": f["id"]})
    return facts, probes


def embed(model, texts, batch=16):
    out, counts = [], []
    for i in range(0, len(texts), batch):
        chunk = texts[i:i + batch]
        body = json.dumps({"model": model, "input": chunk}).encode()
        req = urllib.request.Request(OLLAMA, data=body,
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=300) as r:
            d = json.loads(r.read())
        out.extend(d["embeddings"])
        counts.append(d.get("prompt_eval_count"))
    return out, counts


def dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def run_condition(model, facts, probes, doc_prefix="", query_prefix="", deadline=None):
    docs, meta = [], []
    for f in facts:
        for t in f["docs"]:
            docs.append(doc_prefix + t)
            meta.append(f["id"])
    queries = [query_prefix + p["q"] for p in probes]
    t0 = time.time()
    dv, dc = embed(model, docs)
    if deadline and time.time() > deadline:
        raise TimeoutError("deadline before query embed")
    qv, qc = embed(model, queries)
    elapsed = time.time() - t0

    rows, hits5, hits1, rr, gaps = [], 0, 0, 0.0, []
    for p, q in zip(probes, qv):
        scored = sorted(((dot(q, d), meta[i]) for i, d in enumerate(dv)), reverse=True)
        rank = next(j + 1 for j, (_, fid) in enumerate(scored) if fid == p["fact_id"])
        hits5 += rank <= 5
        hits1 += rank == 1
        rr += 1.0 / rank
        correct = next(s for s, fid in scored if fid == p["fact_id"])
        best_wrong = next(s for s, fid in scored if fid != p["fact_id"])
        gaps.append(correct - best_wrong)
        rows.append({"probe": p["q"], "fact_id": p["fact_id"], "rank": rank,
                     "top1": scored[0][1], "correct_cos": round(correct, 6),
                     "best_distractor_cos": round(best_wrong, 6),
                     "gap": round(correct - best_wrong, 6)})
    n = len(probes)
    return {
        "model": model, "doc_prefix": doc_prefix, "query_prefix": query_prefix,
        "docs": len(docs), "probes": n,
        "recall_at_1": round(hits1 / n, 4), "recall_at_5": round(hits5 / n, 4),
        "mrr": round(rr / n, 4),
        "mean_gap": round(sum(gaps) / n, 6),
        "min_gap": round(min(gaps), 6),
        "elapsed_sec": round(elapsed, 1),
        "prompt_eval_calls": {"doc_batches": dc, "query_batches": qc},
        "rows": rows,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="results.json")
    ap.add_argument("--deadline", type=float, default=None)
    args = ap.parse_args()
    facts, probes = build_fixture()
    Path("fixtures").mkdir(exist_ok=True)
    Path("fixtures/facts_60.json").write_text(json.dumps(
        {"facts": facts, "probes": probes}, indent=1))

    conditions = [
        ("nomic-embed-text:latest", "", ""),
        ("nomic-embed-text:latest", "", "search_query: "),
        ("nomic-embed-text:latest", "search_document: ", ""),
        ("nomic-embed-text:latest", "search_document: ", "search_query: "),
        ("all-minilm:latest", "", ""),
    ]
    results = {"model_digests": {}, "fixture": {"facts": len(facts),
               "docs": len(facts) * 3, "probes": len(probes)}, "conditions": []}
    for model in {c[0] for c in conditions}:
        with urllib.request.urlopen(
                urllib.request.Request("http://127.0.0.1:11434/api/tags")) as r:
            tags = json.loads(r.read())["models"]
        results["model_digests"][model] = next(
            m["digest"] for m in tags if m["name"] == model)
    for model, dp, qp in conditions:
        if args.deadline and time.time() > args.deadline - 20:
            results["aborted_before"] = f"{model}/{dp}/{qp}"
            break
        print(f"running {model} doc={dp!r} query={qp!r}", flush=True)
        try:
            res = run_condition(model, facts, probes, dp, qp, args.deadline)
        except TimeoutError as e:
            results["aborted_during"] = f"{model}/{dp}/{qp}: {e}"
            break
        results["conditions"].append(res)
        print(json.dumps({k: v for k, v in res.items() if k != "rows"}), flush=True)
        Path(args.out).write_text(json.dumps(results, indent=1))


if __name__ == "__main__":
    main()
