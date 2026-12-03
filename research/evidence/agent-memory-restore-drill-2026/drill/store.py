#!/usr/bin/env python3
"""Minimal vector-memory store with a persisted export format.

Exact brute-force cosine over vectors returned by Ollama's POST /api/embed,
so index-approximation effects cannot confound a before/after restore
comparison. Every stored record keeps the fields a rebuild depends on:
id, namespace, text, model tag, model digest, dimension and vector.

Nothing here is vendor code; it is the reference implementation used by
drill.py, and the export format it writes is the format the drill restores.
"""
import json
import math
import time
import urllib.request
from pathlib import Path

OLLAMA = "http://127.0.0.1:11434"
DEFAULT_TIMEOUT = 120


def embed(texts, model, dimensions=None, trace_path=None, keep_alive="10m"):
    """POST /api/embed with an input array; return vectors in input order.

    Returns (vectors, meta) where meta carries model digest and elapsed ms.
    When trace_path is given, the raw request and response body are appended
    as one JSON line so a failing scenario keeps its wire evidence.
    """
    payload = {"model": model, "input": list(texts), "keep_alive": keep_alive}
    if dimensions is not None:
        payload["dimensions"] = dimensions
    body = json.dumps(payload).encode()
    req = urllib.request.Request(
        f"{OLLAMA}/api/embed", data=body, headers={"Content-Type": "application/json"}
    )
    started = time.time()
    with urllib.request.urlopen(req, timeout=DEFAULT_TIMEOUT) as resp:
        raw = resp.read()
    elapsed_ms = int((time.time() - started) * 1000)
    parsed = json.loads(raw)
    vectors = parsed["embeddings"]
    if len(vectors) != len(texts):
        raise RuntimeError(f"vector count {len(vectors)} != input count {len(texts)}")
    meta = {
        "model": model,
        "model_digest": parsed.get("model", ""),
        "elapsed_ms": elapsed_ms,
        "total_duration_ns": parsed.get("total_duration"),
        "prompt_eval_count": parsed.get("prompt_eval_count"),
    }
    if trace_path:
        with open(trace_path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"request": payload, "response": parsed}, ensure_ascii=False) + "\n")
    return vectors, meta


def cosine(a, b):
    if len(a) != len(b):
        raise ValueError(
            f"dimension mismatch: query has {len(a)} floats, record has {len(b)}"
        )
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0 or nb == 0:
        return 0.0
    return dot / (na * nb)


class Store:
    """Fixed-width table of records. Width is set once, like a real column."""

    def __init__(self, dim):
        self.dim = dim
        self.rows = []

    def insert(self, record):
        vector = record.get("vector")
        if vector is None:
            # A plain INSERT of a null vector: the row lands, but is unusable.
            self.rows.append(dict(record))
            return
        if len(vector) != self.dim:
            raise ValueError(
                f"dimension mismatch: table is {self.dim}-dim, record {record['id']} "
                f"provides {len(vector)} floats"
            )
        self.rows.append(dict(record))

    def export(self, include=("id", "namespace", "text", "model", "model_id", "dim", "vector")):
        return [{k: row.get(k) for k in include} for row in self.rows]

    def search(self, query_vector, k=3, namespace=None):
        scored = []
        for row in self.rows:
            if row.get("vector") is None:
                # Rows without vectors are skipped, not raised on. This is the
                # silent branch a text-only import falls into.
                continue
            if namespace is not None and row.get("namespace") != namespace:
                continue
            scored.append((cosine(query_vector, row["vector"]), row["id"]))
        scored.sort(key=lambda pair: (-pair[0], pair[1]))
        return scored[:k]


def build_store(facts, model, dimensions=None, trace_path=None):
    vectors, meta = embed([f["text"] for f in facts], model, dimensions, trace_path)
    dim = len(vectors[0])
    store = Store(dim)
    for fact, vector in zip(facts, vectors):
        store.insert(
            {
                "id": fact["id"],
                "namespace": fact["namespace"],
                "text": fact["text"],
                "model": model,
                "model_id": meta["model_digest"],
                "dim": dim,
                "vector": vector,
            }
        )
    return store, meta


def save_json(path, data):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    return path
