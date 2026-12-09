import sqlite3,json,os
OUT=os.environ['TMPDIR']+'/exp'
P=["GPT-4o","CI/CD","C++","pgvector 0.7.4","OLLAMA_KV_CACHE_TYPE=q8_0","num_ctx","GPT-4.1","Node.js","s3://bucket","claude-3.5-sonnet"]
T=["{p} is pinned for the summariser in production.","The {p} deploy pipeline has two stages.","We compile the extension with {p} against libsqlite3.",
   "Vector search runs in {p} and rebuilds nightly.","Set num_ctx=8192 and OLLAMA_KV_CACHE_TYPE=q8_0 before calling {p}.",
   "Config for {p} lives at /srv/app/config.yaml; retry_backoff_ms is 250.","노트북의 모델 캐시는 /홈/모델 에 있고 {p} 재시작 후 다시 받는다.",
   "Le café et la mémoire vive de {p} sont mesurés en Mo.","User asked about {p} pricing last week.","{p} best practice is documented in the runbook."]
FACTS=[T[i%10].format(p=P[i%10]) for i in range(300)]
Q=["gpt4o","cicd","pgvector0.7.4","q8_0","retrybackoff","ollama_kv_cache","nodejs","s3bucket","claude3.5","4o pricing","config.yaml","fts.py"]
out={"probe":"identifier substring queries against facts written with hyphen/slash/underscore/version punctuation","queries":Q,"results":{}}
for tok in ("unicode61","trigram"):
    dbp=f"{OUT}/sub_{tok}.db"
    if os.path.exists(dbp): os.remove(dbp)
    con=sqlite3.connect(dbp); con.execute(f"CREATE VIRTUAL TABLE mem USING fts5(body, tokenize='{tok}')")
    con.executemany("INSERT INTO mem(body) VALUES (?)",[(f,) for f in FACTS]); con.commit()
    r={}
    for q in Q:
        try: n=len(con.execute("SELECT rowid FROM mem WHERE mem MATCH ? LIMIT 5",('"'+q.replace('\"','\"\"')+'"',)).fetchall()); e=None
        except sqlite3.OperationalError as ex: n=0; e=str(ex)
        r[q]={"rows":n,"error":e}
    out["results"][tok]=r; con.close()
json.dump(out,open(OUT+"/substring-probes.json","w"),indent=1)
print(json.dumps({t:{q:v["rows"] for q,v in out["results"][t].items()} for t in out["results"]},indent=1))
