# Producer of partial-substring-probes.json (run from any dir; stdlib only)
import sqlite3, json, os
P=["GPT-4o","CI/CD","C++","pgvector 0.7.4","OLLAMA_KV_CACHE_TYPE=q8_0","num_ctx","GPT-4.1","Node.js","s3://bucket","claude-3.5-sonnet"]
T=["{p} is pinned for the summariser in production.","The {p} deploy pipeline has two stages.","We compile the extension with {p} against libsqlite3.",
   "Vector search runs in {p} and rebuilds nightly.","Set num_ctx=8192 and OLLAMA_KV_CACHE_TYPE=q8_0 before calling {p}.",
   "Config for {p} lives at /srv/app/config.yaml; retry_backoff_ms is 250.","노트북의 모델 캐시는 /홈/모델 에 있고 {p} 재시작 후 다시 받는다.",
   "Le café et la mémoire vive de {p} sont mesurés en Mo.","User asked about {p} pricing last week.","{p} best practice is documented in the runbook."]
FACTS=[T[i%10].format(p=P[i%10]) for i in range(300)]
Q=["gpt-4","ci/","0.7.4","q8_0","retrieval/fts","café et la m","모델 캐시"]
out={"note":"partial-substring probes where query is a contiguous substring of the stored text","queries":Q,"rows":{}}
for tok in ("unicode61","trigram"):
    db="part_%s.db"%tok
    if os.path.exists(db): os.remove(db)
    con=sqlite3.connect(db); con.execute("CREATE VIRTUAL TABLE mem USING fts5(body, tokenize='%s')"%tok)
    con.executemany("INSERT INTO mem(body) VALUES (?)",[(f,) for f in FACTS]); con.commit()
    out["rows"][tok]={}
    for q in Q:
        try: out["rows"][tok][q]=len(con.execute("SELECT rowid FROM mem WHERE mem MATCH ? LIMIT 5",('"'+q+'"',)).fetchall())
        except sqlite3.OperationalError as e: out["rows"][tok][q]="ERR:"+str(e)
    con.close()
json.dump(out,open("partial-substring-probes.json","w"),indent=1,ensure_ascii=False)
print(json.dumps(out["rows"],indent=1,ensure_ascii=False))
