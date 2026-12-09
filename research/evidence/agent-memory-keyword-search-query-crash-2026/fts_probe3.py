import sqlite3, json, os, time, statistics, hashlib
OUT=os.environ['TMPDIR']+'/exp'
P=["GPT-4o","CI/CD","C++","pgvector 0.7.4","OLLAMA_KV_CACHE_TYPE=q8_0","num_ctx","GPT-4.1","Node.js","s3://bucket","claude-3.5-sonnet"]
CFG=["/srv/app/config.yaml","~/.ollama/models","src/retrieval/fts.py"]
T=["{p} is pinned for the summariser in production.","The {p} deploy pipeline has two stages.","We compile the extension with {p} against libsqlite3.",
   "Vector search runs in {p} and rebuilds nightly.","Set num_ctx=8192 and OLLAMA_KV_CACHE_TYPE=q8_0 before calling {p}.",
   "Config for {p} lives at {c}; retry_backoff_ms is 250.","노트북의 모델 캐시는 /홈/모델 에 있고 {p} 재시작 후 다시 받는다.",
   "Le café et la mémoire vive de {p} sont mesurés en Mo.","User asked about {p} pricing last week.","{p} best practice is documented in the runbook."]
FACTS=[T[i%len(T)].format(p=P[i%10],c=CFG[i%3]) for i in range(300)]
IDQ=[("GPT-4o","GPT-4o"),("CI/CD","CI/CD"),("C++","C++"),("pgvector 0.7.4","pgvector 0.7.4"),("OLLAMA_KV_CACHE_TYPE=q8_0","OLLAMA_KV_CACHE_TYPE=q8_0"),
     ("num_ctx","num_ctx"),("GPT-4.1","GPT-4.1"),("Node.js","Node.js"),("s3://bucket","s3://bucket"),("claude-3.5-sonnet","claude-3.5-sonnet"),
     ("gpt-4o pricing","GPT-4o pricing"),("ci/cd best practice","CI/CD best practice"),("c++ bindings","C++ against libsqlite3"),
     ("vector search pgvector","Vector search runs in pgvector 0.7.4"),("q8_0 cache type","OLLAMA_KV_CACHE_TYPE=q8_0"),
     ("retry_backoff_ms","retry_backoff_ms"),("/srv/app/config.yaml","/srv/app/config.yaml"),("src/retrieval/fts.py","src/retrieval/fts.py"),
     ("노트북 모델 캐시","노트북의 모델 캐시"),("café mémoire","café et la mémoire")]
CONV=["how do we deploy the summariser","what did the user ask about pricing","where is the config loaded from","which model is pinned in production",
      "tell me about nightly rebuild","what happens on restart","how many megabytes","best practice for two stage build","what is the embedding dimension",
      "how is backoff configured","who owns the pipeline","what is the retry setting","summarise the vector store setup","what token limit do we use",
      "is the cache quantised","explain the build stages","what version is pinned","where do models live","how do we handle reboots","what did we discuss last week",
      "deploy","pipeline","restart","pricing","cache","config","version","embeddings","summarise","vector","how","when","where","why","what","which","who","does","do we","can we"]
QUERIES=[q for q,_ in IDQ]+CONV
def ph(t): return '"'+t.replace('"','""')+'"'
def norm(s): return s.lower().replace('-','').replace('/','').replace(' ','').replace('_','').replace('.','')
targets=[]
for q,a in IDQ:
    na=norm(a); targets.append(next((i+1 for i,f in enumerate(FACTS) if na in norm(f)),None))
res={"corpus_facts":len(FACTS),"queries":len(QUERIES),"identifier_queries":len(IDQ),"targets_found":sum(1 for t in targets if t),"configs":{}}
for tok in ("unicode61","porter","trigram"):
  for b in ("raw","phrase","trigram"):
    dbp=f"{OUT}/v3_{tok}_{b}.db"
    if os.path.exists(dbp): os.remove(dbp)
    con=sqlite3.connect(dbp); con.execute(f"CREATE VIRTUAL TABLE mem USING fts5(body, tokenize='{tok}')")
    con.executemany("INSERT INTO mem(body) VALUES (?)",[(f,) for f in FACTS]); con.commit()
    errs=[]; hit=0; rows=[]
    for qi,q in enumerate(QUERIES):
        mq=q if b=="raw" else ph(q)
        try: r=[x[0] for x in con.execute("SELECT rowid FROM mem WHERE mem MATCH ? ORDER BY rank LIMIT 5",(mq,))]
        except sqlite3.OperationalError as e: r=[]; errs.append({"query":q,"error":str(e)})
        if qi<len(IDQ) and targets[qi] in r: hit+=1
        rows.append({"query":q,"returned":len(r)})
    lat=[]
    for _ in range(10):
        for q in QUERIES[:20]:
            t0=time.perf_counter()
            try: con.execute("SELECT rowid FROM mem WHERE mem MATCH ? ORDER BY rank LIMIT 5",(q if b=="raw" else ph(q),)).fetchall()
            except sqlite3.OperationalError: pass
            lat.append((time.perf_counter()-t0)*1000)
    con.close()
    res["configs"][tok+"|"+b]={"tokenizer":tok,"builder":b,"error_count":len(errs),"error_rate":round(len(errs)/len(QUERIES),4),
      "errors":errs,"identifier_recall_at_5":f"{hit}/{len(IDQ)}","index_bytes":os.path.getsize(dbp),
      "latency_p50_ms":round(statistics.median(lat),3),"latency_p95_ms":round(sorted(lat)[int(len(lat)*0.95)-1],3),"rows":rows}
# multi-word split
for tok in ("unicode61",):
  for b in ("raw","phrase"):
    c=res["configs"][tok+"|"+b]; zeros=[r["query"] for r in c["rows"][:20] if r["returned"]==0]
    print(tok,b,"zero:",zeros)
json.dump(res,open(OUT+"/raw-records-v3.json","w"),indent=1,ensure_ascii=False)
print(f"{'cfg':22}{'err':>4}{'err%':>7}{'recall':>8}{'bytes':>8}{'p50':>7}{'p95':>7}")
for k,c in res["configs"].items():
    print(f"{k:22}{c['error_count']:4d}{c['error_rate']*100:7.1f}{c['identifier_recall_at_5']:>8}{c['index_bytes']:8d}{c['latency_p50_ms']:7.3f}{c['latency_p95_ms']:7.3f}")
print("targets_found",res["targets_found"],"sha",hashlib.sha256(open(OUT+"/raw-records-v3.json",'rb').read()).hexdigest())
