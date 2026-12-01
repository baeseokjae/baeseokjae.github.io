#!/usr/bin/env python3
"""Collapse audit: does a monolingual embedder retrieve the right non-English fact?

Stdlib only (urllib + math). Exact cosine over full vectors, no ANN index.

    python3 run_embedding_collapse.py                  # full matrix, writes results/
    python3 run_embedding_collapse.py --audit myvectors.json   # geometry check only

The experiment embeds 20 operational facts in three language namespaces (en, ko, ja)
with the same encoder, then embeds 20 labelled queries per language and asks whether
the matching fact ranks first. Nothing is trained, tuned or re-ranked afterwards.

Audit mode reads a JSON file of {"namespace": {"id": [floats...]}} and prints, per
namespace, the mean/min/max pairwise cosine, the number of vector pairs at
cosine >= 0.999 and the same-query top-1 margin. Use it on your own store before
trusting a similarity gate.
"""
import argparse
import json
import math
import os
import statistics
import sys
import time
import urllib.request
from pathlib import Path

HOST = os.environ.get("OLLAMA_HOST", "http://localhost:11434").replace("127.0.0.1", "localhost")
HERE = Path(__file__).resolve().parent
FIXTURE = HERE / "fixture.json"
RESULTS = HERE / "results"
LANGS = ("en", "ko", "ja")
ENCODERS = [
    "snowflake-arctic-embed:33m",
    "all-minilm:latest",
    "nomic-embed-text:latest",
    "bge-m3:latest",
]


def post(path, payload=None, timeout=600):
    data = None if payload is None else json.dumps(payload).encode()
    req = urllib.request.Request(
        HOST + path,
        data=data,
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as response:
        return json.loads(response.read().decode())


def embed(model, texts, batch=40):
    """Return one vector per text. Batches keep the request small on a 2-vCPU host."""
    vectors = []
    for start in range(0, len(texts), batch):
        chunk = texts[start:start + batch]
        payload = post("/api/embed", {"model": model, "input": chunk})
        got = payload.get("embeddings") or []
        if len(got) != len(chunk):
            raise RuntimeError(f"{model}: asked for {len(chunk)} embeddings, got {len(got)}")
        vectors.extend(got)
    return vectors


def cosine(a, b):
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


def geometry(vectors):
    """Within-namespace geometry: the signature that says whether a gate can work."""
    pairs = [cosine(vectors[i], vectors[j])
             for i in range(len(vectors)) for j in range(i + 1, len(vectors))]
    return {
        "pairs": len(pairs),
        "mean_pairwise_cosine": round(statistics.fmean(pairs), 6),
        "min_pairwise_cosine": round(min(pairs), 6),
        "max_pairwise_cosine": round(max(pairs), 6),
        "pairs_at_or_above_0.999": sum(1 for p in pairs if p >= 0.999),
        "pairs_at_or_above_0.95": sum(1 for p in pairs if p >= 0.95),
    }


def rank_cell(store, queries, gold, k=3):
    rows = []
    for index, query in enumerate(queries):
        scored = sorted(((cosine(query, doc), doc_index) for doc_index, doc in enumerate(store)),
                        reverse=True)
        best = scored[0]
        second = scored[1][0] if len(scored) > 1 else 0.0
        top_k = [doc_index for _, doc_index in scored[:k]]
        rows.append({
            "query_index": index,
            "gold_index": gold[index],
            "top1_index": best[1],
            "top1_score": round(best[0], 6),
            "top2_score": round(second, 6),
            "margin": round(best[0] - second, 6),
            "gold_score": round(next(s for s, i in scored if i == gold[index]), 6),
            "hit1": best[1] == gold[index],
            "hit3": gold[index] in top_k,
        })
    return rows


def summarise(rows):
    margins = [r["margin"] for r in rows]
    return {
        "n_queries": len(rows),
        "top1": sum(r["hit1"] for r in rows),
        "top3": sum(r["hit3"] for r in rows),
        "top1_rate": round(sum(r["hit1"] for r in rows) / len(rows), 4),
        "top3_rate": round(sum(r["hit3"] for r in rows) / len(rows), 4),
        "mean_top1_score": round(statistics.fmean(r["top1_score"] for r in rows), 6),
        "mean_margin": round(statistics.fmean(margins), 6),
        "min_margin": round(min(margins), 6),
        "max_margin": round(max(margins), 6),
        "wrong_fact_above_0.95": sum(1 for r in rows if not r["hit1"] and r["top1_score"] >= 0.95),
    }


def token_counts(model, fixture):
    """prompt_eval_count per fact, to test the byte-fallback explanation instead of assuming it."""
    counts = {}
    for lang in LANGS:
        sample = fixture["encoders"][lang][:6]
        per_text = []
        for text in sample:
            payload = post("/api/embed", {"model": model, "input": [text]})
            per_text.append(payload.get("prompt_eval_count"))
        counts[lang] = {
            "sample_facts": 6,
            "prompt_eval_counts": per_text,
            "mean": round(statistics.fmean(per_text), 2) if all(per_text) else None,
            "chars_per_token": round(
                statistics.fmean(len(t) for t in sample) / statistics.fmean(per_text), 2
            ) if all(per_text) else None,
            "mean_chars": round(statistics.fmean(len(t) for t in sample), 1),
        }
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--audit", type=Path, help="skip the experiment; audit this vector file")
    parser.add_argument("--query", type=Path, help="with --audit: queries as {namespace: [[floats]]}")
    parser.add_argument("--encoders", default=",".join(ENCODERS))
    args = parser.parse_args()

    if args.audit:
        namespaces = json.loads(args.audit.read_text())
        out = {}
        for name, items in namespaces.items():
            vectors = list(items.values()) if isinstance(items, dict) else list(items)
            out[name] = geometry(vectors)
        if args.query:
            queries = json.loads(args.query.read_text())
            for name, vectors in queries.items():
                gold = list(range(len(vectors)))
                out[name]["ranking"] = summarise(rank_cell(namespaces[name].values(), vectors, gold)
                                                 if isinstance(namespaces[name], dict) else [])
        print(json.dumps(out, indent=2))
        return 0

    fixture = json.loads(FIXTURE.read_text())
    RESULTS.mkdir(exist_ok=True)
    summary = {
        "slug": fixture["slug"],
        "host": {"cpus": os.cpu_count(), "ollama": post("/api/version")["version"]},
        "fixture": {"facts_per_namespace": {k: len(v) for k, v in fixture["encoders"].items()},
                    "queries_per_namespace": {k: len(v) for k, v in fixture["queries"].items()}},
        "started_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "cells": [],
        "geometry": {},
        "tokenisation": {},
        "errors": [],
    }
    for model in [m.strip() for m in args.encoders.split(",") if m.strip()]:
        try:
            started = time.time()
            store = {lang: embed(model, fixture["encoders"][lang]) for lang in LANGS}
            query = {lang: embed(model, fixture["queries"][lang]) for lang in LANGS}
            if len(store["en"]) != len(query["en"]):
                raise RuntimeError("fixture mismatch")
            dim = len(store["en"][0])
            (RESULTS / f"vectors-{model.replace(':', '-')}.json").write_text(
                json.dumps({lang: {str(i): v for i, v in enumerate(store[lang])} for lang in LANGS},
                           ensure_ascii=False))
            summary["geometry"][model] = {"dim": dim, **{lang: geometry(store[lang]) for lang in LANGS}}
            for store_lang in LANGS:
                for query_lang in LANGS:
                    rows = rank_cell(store[store_lang], query[query_lang],
                                     list(range(len(query[query_lang]))))
                    cell = {"encoder": model, "dim": dim, "store": store_lang, "query": query_lang,
                            "same_language": store_lang == query_lang, **summarise(rows), "rows": rows}
                    summary["cells"].append(cell)
                    (RESULTS / f"raw-{model.replace(':', '-')}-{store_lang}-{query_lang}.json").write_text(
                        json.dumps(cell, ensure_ascii=False, indent=1))
            summary["tokenisation"][model] = token_counts(model, fixture)
            summary.setdefault("elapsed_seconds", {})[model] = round(time.time() - started, 1)
            print(f"{model}: done in {summary['elapsed_seconds'][model]}s", file=sys.stderr)
        except Exception as exc:  # a pull that failed is a finding, not a crash
            summary["errors"].append({"encoder": model, "error": f"{type(exc).__name__}: {exc}"})
            print(f"{model}: {exc}", file=sys.stderr)
    summary["finished_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    (RESULTS / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1))
    print(json.dumps({k: v for k, v in summary.items() if k != "cells"}, indent=1))
    for cell in summary["cells"]:
        print(f"{cell['encoder']:28} {cell['store']}->{cell['query']} top1 {cell['top1']:2}/{cell['n_queries']}"
              f" top3 {cell['top3']:2} margin {cell['mean_margin']:+.3f} wrong>=0.95 {cell['wrong_fact_above_0.95']:2}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
