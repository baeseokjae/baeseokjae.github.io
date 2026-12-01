#!/usr/bin/env python3
"""Measure what top-k agent-memory retrieval costs in prompt tokens.

Method (all local, no paid API, no hosted vector database):
  * embed 500 fixture entries and 50 questions with one Ollama embedding model
  * rank by cosine similarity in pure Python (deterministic, no ANN index)
  * estimate each entry's prompt-token cost from a character ratio fitted on
    exact tokenizer measurements (qwen2.5:0.5b prompt_eval_count)
  * for every (top_k, memory budget, selection rule) cell, greedily fill the
    budget and record whether the planted answer-bearing entry survived
  * verify the estimate against exact prompt_eval_count on a bounded sample of
    assembled prompts

Usage: measure.py <workdir> [--deadline-seconds N]
Outputs in <workdir>: results.jsonl, summary.csv, calibration.json, run_meta.json
"""
import argparse
import csv
import hashlib
import json
import math
import time
import urllib.error
import urllib.request
from collections import OrderedDict
from datetime import date, datetime, timezone
from pathlib import Path

OLLAMA = "http://127.0.0.1:11434"
EMBED_MODEL = "all-minilm"
COUNT_MODEL = "qwen2.5:0.5b"
TOP_K = (3, 5, 10, 20)
BUDGETS = (2000, 4000, 8000)
RULES = ("naive_topk_truncate", "score_per_token", "recency_weighted")
NOW = date(2026, 11, 6)
SYSTEM = (
    "You are an operations assistant. Answer only from the memory block. "
    "If the memory block does not contain the answer, say that you do not know."
)
HEADER = "Memory:\n"
FOOTER = "\nQuestion: {question}\nAnswer:"


def post(path, payload=None, timeout=120):
    data = None if payload is None else json.dumps(payload).encode()
    req = urllib.request.Request(
        OLLAMA + path,
        data=data,
        headers={"Content-Type": "application/json"} if data else {},
    )
    with urllib.request.urlopen(req, timeout=timeout) as response:
        return json.loads(response.read())


def prompt_tokens(text):
    """Exact token count from the answering model's own tokenizer."""
    body = post(
        "/api/generate",
        {"model": COUNT_MODEL, "prompt": text, "stream": False,
         "options": {"num_predict": 1, "temperature": 0}},
    )
    return int(body["prompt_eval_count"])


def embed(texts):
    out = []
    total = 0
    for i in range(0, len(texts), 64):
        batch = texts[i:i + 64]
        body = post("/api/embed", {"model": EMBED_MODEL, "input": batch})
        out.extend(body["embeddings"])
        total += int(body.get("prompt_eval_count") or 0)
    return out, total


def cosine(a, b):
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


def rank(order, entry_id):
    for i, item in enumerate(order):
        if item == entry_id:
            return i + 1
    return None


def fill(entries_by_id, ranked_ids, budget, tokens_of):
    """Greedy fill in the given order; the entry that does not fit is skipped."""
    kept, used = [], 0
    for entry_id in ranked_ids:
        cost = tokens_of[entry_id]
        if used + cost <= budget:
            kept.append(entry_id)
            used += cost
    return kept, used


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("workdir", type=Path)
    parser.add_argument("--deadline-seconds", type=int, default=150)
    args = parser.parse_args()
    work = args.workdir
    started = time.time()

    def remaining():
        return args.deadline_seconds - (time.time() - started)

    fixture_doc = json.loads((work / "fixture.json").read_text())
    question_doc = json.loads((work / "questions.json").read_text())
    entries = fixture_doc["entries"]
    questions = question_doc["questions"]
    entries_by_id = {e["id"]: e for e in entries}

    meta = {
        "started_utc": datetime.now(timezone.utc).isoformat(),
        "embed_model": EMBED_MODEL,
        "count_model": COUNT_MODEL,
        "fixture_sha256": hashlib.sha256((work / "fixture.json").read_bytes()).hexdigest(),
        "questions_sha256": hashlib.sha256((work / "questions.json").read_bytes()).hexdigest(),
        "entries": len(entries),
        "questions": len(questions),
    }
    tags = post("/api/tags")["models"]
    for name in (EMBED_MODEL, COUNT_MODEL):
        for model in tags:
            if model["name"].split(":")[0] == name.split(":")[0]:
                meta.setdefault("model_digests", {})[model["name"]] = model["digest"]

    # 1. embeddings (cached: on this host the 500-entry sweep costs ~7 minutes)
    cache = work / "embeddings.json"
    t0 = time.time()
    if cache.is_file():
        saved = json.loads(cache.read_text())
        entry_vectors = saved["entries"]
        question_vectors = saved["questions"]
        entry_tokens_reported = saved["entry_tokens_reported"]
        question_tokens_reported = saved["question_tokens_reported"]
    else:
        entry_vectors, entry_tokens_reported = embed([e["text"] for e in entries])
        question_vectors, question_tokens_reported = embed([q["text"] for q in questions])
        cache.write_text(json.dumps({"entries": entry_vectors, "questions": question_vectors,
                                     "entry_tokens_reported": entry_tokens_reported,
                                     "question_tokens_reported": question_tokens_reported,
                                     "model": EMBED_MODEL, "fixture_sha256": meta["fixture_sha256"]}))
    meta["embed_seconds"] = round(time.time() - t0, 2)
    meta["embedding_dim"] = len(entry_vectors[0])
    meta["embed_prompt_eval_count"] = {"entries": entry_tokens_reported, "questions": question_tokens_reported}

    # 2. token calibration on a bounded sample (exact tokenizer calls)
    sample = [entries[i] for i in range(0, 250, 25)] + [entries[i] for i in range(250, 500, 25)]
    sample_counts = []
    for entry in sample:
        line = "- " + entry["text"]
        sample_counts.append({"id": entry["id"], "family": entry["family"],
                              "chars": len(line), "tokens": prompt_tokens(line)})
    total_chars = sum(x["chars"] for x in sample_counts)
    total_tokens = sum(x["tokens"] for x in sample_counts)
    ratio = total_chars / total_tokens
    residuals = [abs(x["chars"] / ratio - x["tokens"]) / x["tokens"] for x in sample_counts]
    by_family = {}
    for item in sample_counts:
        fam = by_family.setdefault(item["family"], [0, 0])
        fam[0] += item["chars"]
        fam[1] += item["tokens"]

    def estimate(text):
        return max(1, int(round(len("- " + text) / ratio + 0.5)))

    tokens_of = {e["id"]: estimate(e["text"]) for e in entries}
    calibration = {
        "method": "exact prompt_eval_count of the answering model on a fixed sample; character ratio fitted on the sample and applied to every entry",
        "sample_size": len(sample_counts),
        "chars_per_token": round(ratio, 4),
        "by_family_chars_per_token": {k: round(v[0] / v[1], 4) for k, v in by_family.items()},
        "sample_max_relative_error": round(max(residuals), 4),
        "sample_mean_relative_error": round(sum(residuals) / len(residuals), 4),
        "samples": sample_counts,
        "estimated_tokens_per_entry": {
            fam: {
                "n": sum(1 for e in entries if e["family"] == fam),
                "median": sorted(tokens_of[e["id"]] for e in entries if e["family"] == fam)[sum(1 for e in entries if e["family"] == fam) // 2],
                "min": min(tokens_of[e["id"]] for e in entries if e["family"] == fam),
                "max": max(tokens_of[e["id"]] for e in entries if e["family"] == fam),
            }
            for fam in ("distilled_fact", "session_summary")
        },
    }

    # 3. ranking + cells
    results = []
    rankings = {}
    for question in questions:
        qv = question_vectors[questions.index(question)]
        scored = [(cosine(qv, entry_vectors[i]), entries[i]) for i in range(len(entries))]
        scored.sort(key=lambda x: (-x[0], x[1]["id"]))
        rankings[question["id"]] = [(s, e["id"]) for s, e in scored]

    for question in questions:
        qid = question["id"]
        ranked = rankings[qid]
        base = {eid: i for i, (_, eid) in enumerate(ranked)}
        answer_rank = base[question["answer_id"]] + 1
        answer_score = ranked[answer_rank - 1][0]
        for top_k in TOP_K:
            retrieved = [eid for _, eid in ranked[:top_k]]
            retrieved_score = {eid: score for score, eid in ranked[:top_k]}
            orders = {
                "naive_topk_truncate": retrieved,
                "score_per_token": sorted(retrieved, key=lambda eid: (-(retrieved_score[eid] / tokens_of[eid]), eid)),
                "recency_weighted": sorted(
                    retrieved,
                    key=lambda eid: (
                        -retrieved_score[eid] * 0.5 ** ((NOW - date.fromisoformat(entries_by_id[eid]["recorded"])).days / 90.0),
                        eid,
                    ),
                ),
            }
            for budget in BUDGETS:
                for rule in RULES:
                    kept, used = fill(entries_by_id, orders[rule], budget, tokens_of)
                    block = HEADER + "".join("- " + entries_by_id[eid]["text"] + "\n" for eid in kept)
                    results.append({
                        "question": qid,
                        "topic": question["topic"],
                        "family": question["family"],
                        "top_k": top_k,
                        "budget": budget,
                        "rule": rule,
                        "answer_rank": answer_rank,
                        "answer_score": round(answer_score, 6),
                        "answer_retrieved": answer_rank <= top_k,
                        "answer_tokens": tokens_of[question["answer_id"]],
                        "retrieved_count": len(retrieved),
                        "kept_count": len(kept),
                        "memory_tokens": used,
                        "answer_in_prompt": question["answer_id"] in kept,
                        "answer_value_in_block": question["answer_value"] in block,
                        "kept_contains_answer": question["answer_id"] in kept,
                        "distractors_above": answer_rank - 1,
                    })

    with (work / "results.jsonl").open("w") as handle:
        for row in results:
            handle.write(json.dumps(row, sort_keys=True) + "\n")

    # 4. cell aggregates
    cells = OrderedDict()
    for row in results:
        key = (row["family"], row["top_k"], row["budget"], row["rule"])
        cell = cells.setdefault(key, {"n": 0, "retrieved": 0, "in_prompt": 0, "tokens": 0, "kept": 0, "overshoot": 0,
                                      "ranks": [], "value": 0})
        cell["n"] += 1
        cell["retrieved"] += int(row["answer_retrieved"])
        cell["in_prompt"] += int(row["answer_in_prompt"])
        cell["value"] += int(row["answer_value_in_block"])
        cell["tokens"] += row["memory_tokens"]
        cell["kept"] += row["kept_count"]
        cell["ranks"].append(row["answer_rank"])
    with (work / "summary.csv").open("w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["family", "top_k", "budget", "rule", "n", "retrieval_recall", "prompt_recall",
                         "value_in_block", "mean_memory_tokens", "mean_kept_entries", "mean_answer_rank"])
        for key, cell in cells.items():
            writer.writerow([*key, cell["n"],
                             round(cell["retrieved"] / cell["n"], 4),
                             round(cell["in_prompt"] / cell["n"], 4),
                             round(cell["value"] / cell["n"], 4),
                             round(cell["tokens"] / cell["n"], 1),
                             round(cell["kept"] / cell["n"], 2),
                             round(sum(cell["ranks"]) / cell["n"], 2)])

    # 5. exact verification on a bounded sample of assembled prompts
    verification = []
    picks = [(questions[0], 10, 2000, "naive_topk_truncate"),
             (questions[1], 10, 2000, "naive_topk_truncate"),
             (questions[26], 10, 2000, "naive_topk_truncate"),
             (questions[27], 20, 2000, "naive_topk_truncate"),
             (questions[30], 10, 4000, "score_per_token"),
             (questions[31], 20, 4000, "score_per_token"),
             (questions[35], 5, 2000, "recency_weighted"),
             (questions[40], 10, 8000, "recency_weighted")]
    for question, top_k, budget, rule in picks:
        if remaining() < 25:
            break
        row = next(r for r in results
                   if r["question"] == question["id"] and r["top_k"] == top_k
                   and r["budget"] == budget and r["rule"] == rule)
        ranked = rankings[question["id"]]
        retrieved = [eid for _, eid in ranked[:top_k]]
        score = {eid: s for s, eid in ranked[:top_k]}
        if rule == "naive_topk_truncate":
            order = retrieved
        elif rule == "score_per_token":
            order = sorted(retrieved, key=lambda eid: (-(score[eid] / tokens_of[eid]), eid))
        else:
            order = sorted(retrieved, key=lambda eid: (-score[eid] * 0.5 ** ((NOW - date.fromisoformat(entries_by_id[eid]["recorded"])).days / 90.0), eid))
        kept, _ = fill(entries_by_id, order, budget, tokens_of)
        block = HEADER + "".join("- " + entries_by_id[eid]["text"] + "\n" for eid in kept)
        prompt = SYSTEM + "\n\n" + block + FOOTER.format(question=question["text"])
        exact = prompt_tokens(prompt)
        overhead_text = SYSTEM + "\n\n" + FOOTER.format(question=question["text"])
        overhead = prompt_tokens(overhead_text)
        verification.append({
            "question": question["id"], "top_k": top_k, "budget": budget, "rule": rule,
            "estimated_entry_tokens": sum(tokens_of[eid] for eid in kept),
            "estimated_overhead_tokens": estimate(overhead_text),
            "exact_prompt_tokens": exact,
            "exact_overhead_tokens": overhead,
            "estimated_total": sum(tokens_of[eid] for eid in kept) + estimate(overhead_text),
            "relative_error": round(abs((sum(tokens_of[eid] for eid in kept) + estimate(overhead_text)) - exact) / exact, 4),
        })
    calibration["assembled_prompt_verification"] = verification
    calibration["assembled_prompt_max_relative_error"] = round(max((v["relative_error"] for v in verification), default=0), 4)

    # 6. headline facts used by the article
    headline = {
        "answer_rank_distribution": {
            "top1": sum(1 for q in questions if ranked_rank(rankings, q) == 1),
            "top3": sum(1 for q in questions if ranked_rank(rankings, q) <= 3),
            "top5": sum(1 for q in questions if ranked_rank(rankings, q) <= 5),
            "top10": sum(1 for q in questions if ranked_rank(rankings, q) <= 10),
            "beyond10": sum(1 for q in questions if ranked_rank(rankings, q) > 10),
            "median": sorted(ranked_rank(rankings, q) for q in questions)[25],
            "max": max(ranked_rank(rankings, q) for q in questions),
        },
        "ten_entries_tokens": {
            fam: {
                "worst": sum(sorted((tokens_of[e["id"]] for e in entries if e["family"] == fam), reverse=True)[:10]),
                "median_ten": sum(sorted((tokens_of[e["id"]] for e in entries if e["family"] == fam))[len([e for e in entries if e["family"] == fam]) // 2 - 5:len([e for e in entries if e["family"] == fam]) // 2 + 5]),
            }
            for fam in ("distilled_fact", "session_summary")
        },
        "worst_case_ten_share_of_budget": {},
    }
    for budget in BUDGETS:
        headline["worst_case_ten_share_of_budget"][str(budget)] = {
            fam: round(headline["ten_entries_tokens"][fam]["worst"] / budget, 4) for fam in headline["ten_entries_tokens"]
        }
    calibration["headline"] = headline
    calibration["elapsed_seconds"] = round(time.time() - started, 1)
    (work / "calibration.json").write_text(json.dumps(calibration, indent=2, sort_keys=True) + "\n")
    meta["elapsed_seconds"] = round(time.time() - started, 1)
    meta["finished_utc"] = datetime.now(timezone.utc).isoformat()
    (work / "run_meta.json").write_text(json.dumps(meta, indent=2, sort_keys=True) + "\n")
    print(json.dumps({"rows": len(results), "cells": len(cells),
                      "chars_per_token": calibration["chars_per_token"],
                      "assembled_max_rel_error": calibration["assembled_prompt_max_relative_error"],
                      "headline": headline, "elapsed": meta["elapsed_seconds"]}, indent=2))


def ranked_rank(rankings, question):
    for i, (_, eid) in enumerate(rankings[question["id"]]):
        if eid == question["answer_id"]:
            return i + 1
    return None


if __name__ == "__main__":
    main()
