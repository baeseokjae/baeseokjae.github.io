#!/usr/bin/env python3
"""Restore drill: build a store, export it, rebuild it four ways, measure recall.

Scenarios are the four rebuild paths a team actually takes after a box rebuild
or a namespace rename, plus a control that should preserve recall:

  baseline  build everything, query with the same model and namespace filter
  control   export {id, namespace, text} only, then re-embed with the same model
  A         export {id, namespace, text} only and import without re-embedding
  B1        re-embed with the 384-dim model, import into the 768-dim table
  B2        re-embed with the 384-dim model, rebuild the table at 384 dims
  C         re-embed with the same model, but the export dropped namespace
  D         same tag, different model digest - reported as not testable here

Run: python3 drill.py    (writes results.json and raw/*.jsonl next to itself)
"""
import hashlib
import json
import platform
import time
from pathlib import Path

import store as st

HERE = Path(__file__).resolve().parent
RAW = HERE / "raw"
MODEL_A = "nomic-embed-text:latest"
MODEL_B = "snowflake-arctic-embed:33m"
K = 3


def load_fixture():
    return json.loads((HERE / "fixture.json").read_text())


def evaluate(store, probes, query_model, dimensions=None, namespace_filter=True,
             trace_path=None, label="scenario"):
    """Embed every probe question once, then score recall@3 and top-1."""
    questions = [p["question"] for p in probes]
    vectors, meta = st.embed(questions, query_model, dimensions, trace_path)
    per_probe = []
    for probe, vector in zip(probes, vectors):
        hits = store.search(
            vector, k=K, namespace=probe["namespace"] if namespace_filter else None
        )
        ranked = [hid for _, hid in hits]
        per_probe.append(
            {
                "probe": probe["id"],
                "namespace": probe["namespace"],
                "expected": probe["expected"],
                "kind": probe["kind"],
                "ranked": ranked,
                "top1": ranked[0] if ranked else None,
                "top1_correct": bool(ranked) and ranked[0] == probe["expected"],
                "recall_at_3": probe["expected"] in ranked,
            }
        )
    recall3 = sum(p["recall_at_3"] for p in per_probe)
    top1 = sum(p["top1_correct"] for p in per_probe)
    wrong_ns_top1 = sum(
        1
        for p in per_probe
        if p["top1"] and not p["top1"].startswith(p["namespace"][0])
    )
    return {
        "scenario": label,
        "query_model": query_model,
        "namespace_filter": namespace_filter,
        "recall_at_3": f"{recall3}/{len(probes)}",
        "recall_at_3_count": recall3,
        "top1_correct": f"{top1}/{len(probes)}",
        "top1_correct_count": top1,
        "top1_from_wrong_namespace": wrong_ns_top1,
        "query_embed_ms": meta["elapsed_ms"],
        "model_digest": meta["model_digest"],
        "per_probe": per_probe,
    }


def main():
    started = time.time()
    RAW.mkdir(parents=True, exist_ok=True)
    for stale in RAW.glob("*.jsonl"):
        stale.unlink()

    fixture = load_fixture()
    facts, probes = fixture["facts"], fixture["probes"]
    results = {
        "fixture_sha256": hashlib.sha256((HERE / "fixture.json").read_bytes()).hexdigest(),
        "fixture_facts": len(facts),
        "fixture_probes": len(probes),
        "namespaces": fixture["namespaces"],
        "top_k": K,
        "runtime": {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "ollama_endpoint": st.OLLAMA,
        },
        "scenarios": [],
        "not_testable": [],
    }

    # --- baseline: both corpora embedded with the same model tag ---
    t0 = time.time()
    base_store, base_meta = st.build_store(
        facts, MODEL_A, trace_path=RAW / "baseline-embed.jsonl"
    )
    results["baseline_build_ms"] = int((time.time() - t0) * 1000)
    results["baseline_dim"] = base_store.dim
    results["baseline_model_digest"] = base_meta["model_digest"]
    results["scenarios"].append(
        evaluate(base_store, probes, MODEL_A, label="baseline")
    )

    exported_text_only = base_store.export(include=("id", "namespace", "text"))

    # --- control: text-only export, correct same-model re-embed ---
    revectors, re_meta = st.embed(
        [r["text"] for r in exported_text_only], MODEL_A,
        trace_path=RAW / "control-reembed.jsonl",
    )
    control = st.Store(len(revectors[0]))
    for record, vector in zip(exported_text_only, revectors):
        control.insert({**record, "vector": vector, "model": MODEL_A})
    results["scenarios"].append(
        evaluate(control, probes, MODEL_A, label="control_text_reexport")
    )

    # --- A: text-only import, no re-embed ---
    naive = st.Store(base_store.dim)
    for record in exported_text_only:
        naive.insert(record)  # vector key absent -> null column, row kept
    results["scenarios"].append(
        evaluate(naive, probes, MODEL_A, label="A_text_only_no_reembed")
    )
    results["A_row_count_after_import"] = len(naive.rows)
    results["A_rows_with_vector"] = sum(1 for r in naive.rows if r.get("vector"))

    # --- B1: cross-model insert into the existing 768-dim table ---
    cross_vectors, cross_meta = st.embed(
        [f["text"] for f in facts], MODEL_B, trace_path=RAW / "b1-crossmodel-embed.jsonl"
    )
    b1_error = None
    try:
        for fact, vector in zip(facts, cross_vectors):
            base_store.insert(
                {
                    "id": fact["id"],
                    "namespace": fact["namespace"],
                    "text": fact["text"],
                    "model": MODEL_B,
                    "model_id": cross_meta["model_digest"],
                    "dim": len(vector),
                    "vector": vector,
                }
            )
    except ValueError as exc:
        b1_error = str(exc)
    results["scenarios"].append(
        {
            "scenario": "B1_crossmodel_into_768_table",
            "recall_at_3": "error",
            "recall_at_3_count": None,
            "top1_correct": "error",
            "top1_correct_count": None,
            "error": b1_error,
            "error_type": "ValueError",
            "model": MODEL_B,
            "model_dim": len(cross_vectors[0]),
            "note": "Row insert rejected at the width check; no query was run.",
        }
    )

    # --- B2: rebuild the table at 384 dims with the other model ---
    b2_store = st.Store(len(cross_vectors[0]))
    for fact, vector in zip(facts, cross_vectors):
        b2_store.insert(
            {
                "id": fact["id"],
                "namespace": fact["namespace"],
                "text": fact["text"],
                "model": MODEL_B,
                "model_id": cross_meta["model_digest"],
                "dim": len(vector),
                "vector": vector,
            }
        )
    results["scenarios"].append(
        evaluate(b2_store, probes, MODEL_B, label="B2_rebuilt_at_384_other_model")
    )

    # --- C: correct re-embed, namespace missing from the export ---
    no_ns = [{k: v for k, v in record.items() if k != "namespace"} for record in exported_text_only]
    c_store = st.Store(len(revectors[0]))
    for record, vector in zip(no_ns, revectors):
        c_store.insert({**record, "vector": vector, "model": MODEL_A})
    results["scenarios"].append(
        evaluate(
            c_store, probes, MODEL_A, namespace_filter=False,
            label="C_namespace_dropped",
        )
    )

    # --- D: same tag, different digest ---
    results["not_testable"].append(
        {
            "scenario": "D_same_tag_different_digest",
            "reason": (
                "The local runtime holds exactly one digest per embedding tag "
                f"({MODEL_A}={base_meta['model_digest']}); no second digest of the "
                "same tag exists, so digest drift was not simulated."
            ),
        }
    )

    results["wall_ms"] = int((time.time() - started) * 1000)
    results["commands"] = [
        "cd research/evidence/agent-memory-restore-drill-2026/drill",
        "python3 drill.py",
    ]
    st.save_json(HERE / "results.json", results)

    summary = [
        (s["scenario"], s["recall_at_3"], s["top1_correct"], s.get("top1_from_wrong_namespace"))
        for s in results["scenarios"]
    ]
    for row in summary:
        print(row)
    print(f"wall_ms={results['wall_ms']} dim_baseline={results['baseline_dim']}")


if __name__ == "__main__":
    main()
