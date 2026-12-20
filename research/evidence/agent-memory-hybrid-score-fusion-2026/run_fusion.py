"""Deterministic hybrid-fusion fixture. stdlib only, no network, no model.

Runs 8 fusion arms over 40 fixed queries (20 identifier-shaped, 20 paraphrase)
on a 240-fact SQLite store with an FTS5 index, and a scale arm on one unchanged
lexical match. Writes JSON records; no printed prose claims.
"""
import hashlib, json, math, os, random, sqlite3, sys, time

OUT = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(OUT, "store.db")
SLUG = "agent-memory-hybrid-score-fusion-2026"
DIM = 32

# ---------------------------------------------------------------- fixture
MODELS = ["gpt-4o-mini-2024-07-18", "claude-3-5-sonnet-20241022",
          "qwen2.5-7b-instruct", "llama-3.1-8b-instruct", "phi-4-14b-q4",
          "mistral-nemo-2407", "deepseek-v3-0324", "gemma-2-9b-it"]
ENVVARS = ["RETRY_BACKOFF_MS", "MEMORY_WRITE_BATCH", "EMBED_CACHE_DIR",
           "FTS_TOKENIZER", "SYNC_MAX_LAG_S", "VECTOR_DIM"]
TICKETS = ["BLO-4417", "BLO-5102", "BLO-5588", "OPS-2231", "OPS-3140"]
CODES = ["SQLITE_IOERR_WRITE", "SQLITE_BUSY_SNAPSHOT", "FTS5_SYNTAX_ERROR",
         "E_EMBED_DIM_MISMATCH", "E_WAL_CHECKPOINT"]
PATHS = ["/srv/agent/state/memory.sqlite", "~/.local/share/agentmem/index",
         "/var/lib/agentmem/chroma", "/etc/agent/memory.toml"]
SYMS = ["cosine_similarity", "bm25_rank", "fuse_scores", "rebuild_index",
        "prune_stale_facts"]


def concept_vec(tag, dim=DIM):
    r = random.Random("concept:" + tag)
    v = [r.uniform(0.05, 1.0) for _ in range(dim)]
    n = math.sqrt(sum(x * x for x in v))
    return [x / n for x in v]


def fact_vec(tag, salt, dim=DIM):
    base = concept_vec(tag, dim)
    r = random.Random("fact:%s:%s" % (tag, salt))
    v = [b + r.uniform(-0.30, 0.30) for b in base]
    n = math.sqrt(sum(x * x for x in v))
    return [x / n for x in v]


def cos(a, b):
    return sum(x * y for x, y in zip(a, b))


TOPICS = ["memory write path", "retrieval ranking", "index rebuild",
          "embedding cache", "session compaction", "fact deduplication",
          "token budget", "sync scheduling"]

# 240 facts: 8 topic groups x 30. Each topic gets a set of identifier tokens.
facts = []
fid = 0
for ti, topic in enumerate(TOPICS):
    for k in range(30):
        fid += 1
        model = MODELS[(ti * 3 + k) % len(MODELS)]
        env = ENVVARS[(ti + k) % len(ENVVARS)]
        tk = TICKETS[(ti + k * 2) % len(TICKETS)]
        code = CODES[(ti + k) % len(CODES)]
        path = PATHS[(ti + k) % len(PATHS)]
        sym = SYMS[(ti + k) % len(SYMS)]
        body = (
            "Fact about the %s. The %s summariser is pinned to %s; "
            "changing it invalidates the stored vectors. Set %s to 250 "
            "milliseconds before the sync job starts. Incident %s left "
            "the worker reporting %s until a restart, and the index file "
            "at %s was rewritten by %s on the next boot." %
            (topic, topic.split()[0], model, env, tk, code, path, sym)
        )
        facts.append({"id": fid, "scope": "project:" + topic.split()[0],
                      "kind": "fact" if k % 3 else "decision",
                      "topic": topic, "body": body, "model": model,
                      "env": env, "ticket": tk, "code": code, "path": path,
                      "sym": sym})

VECTORS = {f["id"]: fact_vec(f["topic"], f["id"]) for f in facts}


def id_query(term, kind, gold_id):
    """Identifier-shaped query: AND of quoted tokens, as a parser must build."""
    import re as _re
    toks = [t for t in _re.split(r"[^0-9A-Za-z]+", term) if t]
    q = " AND ".join('"%s"' % t for t in toks)
    return {"qid": "i%d" % (len(QUERIES) + 1), "kind": "identifier",
            "text": term, "match": q, "gold": gold_id,
            "vector_query": gold_id, "vector_atten": 0.55, "id_kind": kind}


QUERIES = []
for kind, field, pick in [
        ("model", "model", 0), ("model", "model", 1), ("model", "model", 2),
        ("model", "model", 3), ("env", "env", 4), ("env", "env", 5),
        ("env", "env", 6), ("ticket", "ticket", 7), ("ticket", "ticket", 8),
        ("ticket", "ticket", 9), ("code", "code", 10), ("code", "code", 11),
        ("code", "code", 12), ("path", "path", 13), ("path", "path", 14),
        ("path", "path", 15), ("sym", "sym", 16), ("sym", "sym", 17),
        ("sym", "sym", 18), ("sym", "sym", 19)]:
    gold = facts[pick]
    QUERIES.append(id_query(gold[field], kind, gold["id"]))

PARAPHRASE = [
    ("where do we keep the vectors between runs", 0),
    ("which setting stops the sync from hammering the disk", 1),
    ("why did the worker restart after the crash", 2),
    ("what rewrote the index file on boot", 3),
    ("how is the model version pinned for summarising", 4),
    ("what happens to stored vectors when the encoder changes", 5),
    ("how long does a write batch wait before flushing", 6),
    ("which incident left the worker reporting an error", 7),
    ("what is the deduplication rule for repeated facts", 8),
    ("how much retrieved context fits in one prompt", 9),
    ("what breaks when two rows share a session scope", 10),
    ("where is the on-disk location of the memory store", 11),
    ("which function merges the two ranked lists", 12),
    ("why do old facts get pruned from the index", 13),
    ("what is the timeout before a job is considered stuck", 14),
    ("how do we rebuild the index after a schema change", 15),
    ("what happens when the embedding size does not match", 16),
    ("which tokeniser splits identifiers into pieces", 17),
    ("how does the agent decide a fact is still current", 18),
    ("what did the restart fix in the write path", 19),
]
for text, pi in PARAPHRASE:
    gold = facts[(pi * 11) % len(facts)]
    QUERIES.append({"qid": "p%d" % (len([q for q in QUERIES if q["kind"] == "paraphrase"]) + 1),
                    "kind": "paraphrase", "text": text,
                    "match": None, "gold": gold["id"],
                    "vector_query": gold["id"], "vector_atten": 1.0,
                    "id_kind": None})

json.dump({"facts": len(facts), "queries": QUERIES, "dim": DIM},
          open(os.path.join(OUT, "query_set.json"), "w"), indent=1)

# ---------------------------------------------------------------- database
if os.path.exists(DB):
    os.remove(DB)
con = sqlite3.connect(DB)
con.execute("PRAGMA journal_mode=DELETE")
con.execute("CREATE TABLE mem (id INTEGER PRIMARY KEY, scope TEXT, kind TEXT, body TEXT)")
con.execute("CREATE VIRTUAL TABLE mem_fts USING fts5(body, content='mem', content_rowid='id')")
con.executemany("INSERT INTO mem(id,scope,kind,body) VALUES(?,?,?,?)",
                [(f["id"], f["scope"], f["kind"], f["body"]) for f in facts])
con.execute("INSERT INTO mem_fts(mem_fts) VALUES('rebuild')")
con.commit()

SQLITE_VERSION = sqlite3.sqlite_version
BYTES = os.path.getsize(DB)


def lex_map(match, cap=60):
    rows = con.execute(
        "SELECT rowid, bm25(mem_fts) AS s FROM mem_fts WHERE mem_fts MATCH ? "
        "ORDER BY bm25(mem_fts) LIMIT ?", (match, cap)).fetchall()
    return {int(r[0]): float(r[1]) for r in rows}


def vec_map(qid_target, atten):
    target = VECTORS[qid_target]
    out = {}
    for f in facts:
        c = cos(target, VECTORS[f["id"]])
        if f["id"] == qid_target:
            c = c * atten
        out[f["id"]] = c
    return out


def ranks(scores):
    order = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))
    return {fid: i + 1 for i, (fid, _) in enumerate(order)}, order


def armpack(name, scores, gold):
    rk, order = ranks(scores)
    return {"arm": name, "gold_rank": rk[gold], "hit1": rk[gold] == 1,
            "hit5": rk[gold] <= 5, "candidates": len(scores),
            "top1": order[0][0]}


ARMS = ["A_lexical", "B_vector", "C_raw_sum", "D_sign_corrected",
        "E_minmax", "F_clamp_missing", "G_rrf60", "G_rrf10",
        "H_raw_07_03", "H_raw_03_07"]
records = []

for q in QUERIES:
    gold = q["gold"]
    if q["kind"] == "identifier":
        lx = lex_map(q["match"])
    else:
        # paraphrase queries still get a lexical arm, using the gold fact's
        # distinctive tokens, so the vector arm has a competitor set at all
        gf = [f for f in facts if f["id"] == gold][0]
        lx = lex_map('"%s" AND "%s"' % (gf["model"].split("-")[0], gf["sym"].split("_")[0]))
    vx = vec_map(q["vector_query"], q["vector_atten"])
    cand = sorted(set(lx) | set(x for x, _ in sorted(vx.items(), key=lambda kv: -kv[1])[:24]))
    lx_c = {f: lx[f] for f in cand if f in lx}
    vx_c = {f: vx[f] for f in cand}
    gold_lex = lx_c.get(gold)
    pos_lex = {f: -s for f, s in lx_c.items()}          # higher is better
    min_lex = min(pos_lex.values()) if pos_lex else 0.0
    max_lex = max(pos_lex.values()) if pos_lex else 0.0
    mx_v = max(vx_c.values())

    scores = {}
    scores["A_lexical"] = dict(pos_lex)                  # only matched docs
    scores["B_vector"] = dict(vx_c)
    # C: raw sum, missing lexical row contributes 0.0, bm25 as returned
    scores["C_raw_sum"] = {f: 0.5 * lx_c.get(f, 0.0) + 0.5 * vx_c[f] for f in cand}
    # D: same sum with the sign of the lexical term flipped
    scores["D_sign_corrected"] = {f: 0.5 * pos_lex.get(f, 0.0) + 0.5 * vx_c[f] for f in cand}
    # E: per-arm min-max over the candidate set, lexical direction corrected
    def mm(d):
        if not d:
            return {}
        lo, hi = min(d.values()), max(d.values())
        if hi == lo:
            return {f: 0.5 for f in d}
        return {f: (v - lo) / (hi - lo) for f, v in d.items()}
    ml, mv = mm(pos_lex), mm(vx_c)
    scores["E_minmax"] = {f: 0.5 * ml.get(f, 0.0) + 0.5 * mv[f] for f in cand}
    # F: missing lexical row clamped to the worst lexical score present
    scores["F_clamp_missing"] = {f: 0.5 * pos_lex.get(f, min_lex) + 0.5 * vx_c[f] for f in cand}
    # G: reciprocal rank fusion
    lx_order = [f for f, _ in sorted(pos_lex.items(), key=lambda kv: -kv[1])]
    vx_order = [f for f, _ in sorted(vx_c.items(), key=lambda kv: -kv[1])]
    for k in (60, 10):
        s = {}
        for lst in (lx_order, vx_order):
            for i, f in enumerate(lst):
                s[f] = s.get(f, 0.0) + 1.0 / (k + i + 1)
        scores["G_rrf%d" % k] = s
    scores["H_raw_07_03"] = {f: 0.7 * lx_c.get(f, 0.0) + 0.3 * vx_c[f] for f in cand}
    scores["H_raw_03_07"] = {f: 0.3 * lx_c.get(f, 0.0) + 0.7 * vx_c[f] for f in cand}

    unm = [f for f in cand if f not in lx_c]
    matched = [f for f in cand if f in lx_c]
    rk_c, _ = ranks(scores["C_raw_sum"])
    rk_d, _ = ranks(scores["D_sign_corrected"])
    rec = {"qid": q["qid"], "kind": q["kind"], "id_kind": q["id_kind"],
           "text": q["text"], "match": q["match"], "gold": gold,
           "gold_lex_bm25": gold_lex,
           "gold_vec_cos": vx_c[gold],
           "top_competitor_vec_cos": max([v for f, v in vx_c.items() if f != gold] or [0]),
           "candidates": len(cand), "lexical_rows": len(lx_c),
           "unmatched_rows": len(unm),
           "unmatched_outranked_matched_raw": bool(
               unm and matched and rk_c[min(unm)] < rk_c[max(matched, key=lambda f: rk_c[f])]
               and rk_c[min(unm)] < rk_c[min(matched, key=lambda f: rk_c[f])]),
           "raw_vs_corrected_identical_order": [rk_c[f] for f in cand] == [rk_d[f] for f in cand],
           "arms": {}}
    for a in ARMS:
        rec["arms"][a] = armpack(a, scores[a], gold)
    records.append(rec)

# ---------------------------------------------------------------- scale arm
SCALE = []
gold_body = ("Deploy note: the summariser is pinned to gpt-4o-mini-2024-07-18 "
             "and the eval harness must be re-run before any upgrade.")
FILLER = ("Background note about routine maintenance, log rotation, cache "
          "warmup and scheduled housekeeping of the store. ")

for n_filler in (240, 1000, 10000, 100000):
    p = os.path.join(OUT, "scale_%d.db" % n_filler)
    if os.path.exists(p):
        os.remove(p)
    c2 = sqlite3.connect(p)
    c2.execute("PRAGMA journal_mode=DELETE")
    c2.execute("CREATE TABLE mem (id INTEGER PRIMARY KEY, body TEXT)")
    c2.execute("CREATE VIRTUAL TABLE mem_fts USING fts5(body, content='mem', content_rowid='id')")
    rows = [(1, gold_body)]
    r = random.Random(7)
    for i in range(2, n_filler + 2):
        rows.append((i, FILLER * r.randint(1, 3) + " note %d" % i))
    c2.executemany("INSERT INTO mem(id,body) VALUES(?,?)", rows)
    c2.execute("INSERT INTO mem_fts(mem_fts) VALUES('rebuild')")
    c2.commit()
    m = ' AND '.join('"%s"' % t for t in
                     ["gpt", "4o", "mini", "2024", "07", "18"])
    runs = []
    for _ in range(3):
        t0 = time.perf_counter()
        row = c2.execute("SELECT rowid, bm25(mem_fts) FROM mem_fts WHERE mem_fts MATCH ? "
                         "ORDER BY bm25(mem_fts)", (m,)).fetchone()
        ms = (time.perf_counter() - t0) * 1000
        total = c2.execute("SELECT count(*) FROM mem").fetchone()[0]
        runs.append({"gold_rowid": row[0], "bm25": row[1], "total_rows": total,
                     "query_ms": round(ms, 2)})
    size = os.path.getsize(p)
    c2.close()
    SCALE.append({"total_facts": n_filler + 1, "db_bytes": size, "runs": runs})

out = {"slug": SLUG, "sqlite_version": SQLITE_VERSION,
       "python": sys.version.split()[0], "fixture_db_bytes": BYTES,
       "fact_count": len(facts), "k1": 1.2, "b": 0.75,
       "arm_definitions": {
           "A_lexical": "bm25(mem_fts) as returned (negative); rank ascending",
           "B_vector": "cosine over shipped vectors, higher better",
           "C_raw_sum": "0.5*bm25_as_returned + 0.5*cos; missing lexical row = 0.0",
           "D_sign_corrected": "0.5*(-bm25) + 0.5*cos",
           "E_minmax": "per-arm min-max over candidate set, lexical negated first",
           "F_clamp_missing": "0.5*lex + 0.5*cos, missing row = worst present lexical score",
           "G_rrf60": "RRF k=60 over the two candidate orderings",
           "G_rrf10": "RRF k=10",
           "H_raw_07_03": "0.7*bm25_as_returned + 0.3*cos",
           "H_raw_03_07": "0.3*bm25_as_returned + 0.7*cos"},
       "queries": records, "scale": SCALE}
json.dump(out, open(os.path.join(OUT, "measurements.json"), "w"), indent=1)

# ---------------------------------------------------------------- summary
def agg(kind, arm):
    rs = [r["arms"][arm] for r in records if r["kind"] == kind]
    return {"n": len(rs), "hit1": sum(x["hit1"] for x in rs),
            "hit5": sum(x["hit5"] for x in rs),
            "mean_gold_rank": round(sum(x["gold_rank"] for x in rs) / len(rs), 2),
            "worst_gold_rank": max(x["gold_rank"] for x in rs)}

table = {"identifier": {}, "paraphrase": {}, "all": {}}
for arm in ARMS:
    for k in table:
        table[k][arm] = agg(k, arm) if k != "all" else agg("identifier", arm)  # placeholder
for arm in ARMS:
    rs = [r["arms"][arm] for r in records]
    table["all"][arm] = {"n": len(rs), "hit1": sum(x["hit1"] for x in rs),
                         "hit5": sum(x["hit5"] for x in rs),
                         "mean_gold_rank": round(sum(x["gold_rank"] for x in rs) / len(rs), 2),
                         "worst_gold_rank": max(x["gold_rank"] for x in rs)}
summary = {
    "arms": table,
    "lexical_negative_rows": sum(1 for r in records if r["gold_lex_bm25"] is not None and r["gold_lex_bm25"] < 0),
    "queries_with_gold_lexical": sum(1 for r in records if r["gold_lex_bm25"] is not None),
    "unmatched_outranked_matched_raw_count":
        sum(1 for r in records if r["unmatched_outranked_matched_raw"]),
    "raw_vs_corrected_identical_order_count":
        sum(1 for r in records if r["raw_vs_corrected_identical_order"]),
    "raw_arm_gold_last_or_worse_than_unmatched":
        sum(1 for r in records if r["arms"]["C_raw_sum"]["gold_rank"] >
            r["arms"]["C_raw_sum"]["candidates"] - r["lexical_rows"]),
}
json.dump(summary, open(os.path.join(OUT, "summary.json"), "w"), indent=1)
print(json.dumps(summary, indent=1))
print("SCALE", json.dumps([{"total": s["total_facts"], "bytes": s["db_bytes"],
                            "bm25": [r["bm25"] for r in s["runs"]]} for s in SCALE]))
