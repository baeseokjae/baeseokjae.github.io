import json, os, sqlite3, sys, datetime
OUT="out"
SCOPES=["user:alice","user:bob","workspace:acme"]
ENTITIES=["Acme Corp","Berlin Office","Priya Raman","Q3 Reorg","Sable Project","Munich Lease","Datadog Renewal","Hiring Freeze"]
FK="""CREATE TABLE facts(id INTEGER PRIMARY KEY, scope TEXT NOT NULL, body TEXT NOT NULL);
CREATE TABLE edges(id INTEGER PRIMARY KEY, fact_id INTEGER REFERENCES facts(id) ON DELETE CASCADE, entity TEXT NOT NULL);"""
def fill(c):
    c.execute("BEGIN")
    for i in range(1,41):
        c.execute("INSERT INTO facts VALUES(?,?,?)",(i,SCOPES[(i-1)%3],"fact-%02d about %s"%(i,ENTITIES[i%len(ENTITIES)])))
    for e in range(1,61):
        f=(e-1)%40+1
        c.execute("INSERT INTO edges VALUES(?,?,?)",(e,f,ENTITIES[f%len(ENTITIES)]))
    c.execute("COMMIT")
def orphan(c):
    return [r[0] for r in c.execute("SELECT id FROM edges WHERE fact_id NOT IN (SELECT id FROM facts) ORDER BY id")]
res={}
# B1 corrected: schema script sets pragma; data inserted; NEW connection deletes
p="out/b1b.db"
if os.path.exists(p): os.remove(p)
c=sqlite3.connect(p,isolation_level=None); c.executescript("PRAGMA foreign_keys=ON;\n"+FK); p_script=c.execute("PRAGMA foreign_keys").fetchone()[0]; fill(c); c.close()
c=sqlite3.connect(p,isolation_level=None); p_new=c.execute("PRAGMA foreign_keys").fetchone()[0]
raised=None
try: c.execute("BEGIN");c.execute("DELETE FROM facts WHERE id=7");c.execute("COMMIT")
except Exception as e:
    raised=type(e).__name__+": "+str(e)
    try:c.execute("ROLLBACK")
    except Exception:pass
res["B1_pragma_at_top_of_schema_script"]={"pragma_in_writing_script":p_script,"pragma_on_new_connection":p_new,"raised":raised,"orphan_edges_after":orphan(c),"orphan_count_after":len(orphan(c))}
c.close()
# B5 corrected: 3 conns, pragma on 1 only; enforced writer deletes fact 7 (cascade), unenforced writer deletes fact 9 (orphans), 3rd reads
p="out/b5b.db"
if os.path.exists(p): os.remove(p)
c0=sqlite3.connect(p,isolation_level=None); c0.executescript(FK); fill(c0); c0.close()
pool=[]
for i in range(3):
    cx=sqlite3.connect(p,isolation_level=None)
    if i==0: cx.execute("PRAGMA foreign_keys=ON")
    pool.append(cx)
per=[cx.execute("PRAGMA foreign_keys").fetchone()[0] for cx in pool]
r1=None
try: pool[0].execute("BEGIN");pool[0].execute("DELETE FROM facts WHERE id=7");pool[0].execute("COMMIT")
except Exception as e:
    r1=type(e).__name__+": "+str(e)
    try:pool[0].execute("ROLLBACK")
    except Exception:pass
after_enforced=list(orphan(pool[0]))
pool[1].execute("BEGIN");pool[1].execute("DELETE FROM facts WHERE id=9");pool[1].execute("COMMIT")
after_unenf=list(orphan(pool[1]))
seen=pool[2].execute("SELECT COUNT(*) FROM edges WHERE entity='Hiring Freeze'").fetchone()[0]
res["B5_pragma_on_1_of_3_pool_connections"]={"pragma_per_connection":per,"enforced_writer_delete_fact7_raised":r1,"orphans_after_enforced_delete":len(after_enforced),"orphans_after_unenforced_delete":len(after_unenf),"orphan_edge_ids":after_unenf,"third_connection_edges_for_Hiring_Freeze_after_unenforced_delete":seen}
for cx in pool: cx.close()
# D2: three probe shapes on clean vs orphaned store
def store(pragma_on):
    p="out/d2_%s.db"%pragma_on
    if os.path.exists(p): os.remove(p)
    c=sqlite3.connect(p,isolation_level=None)
    if pragma_on: c.execute("PRAGMA foreign_keys=ON")
    c.executescript(FK); fill(c)
    c.execute("BEGIN");c.execute("DELETE FROM facts WHERE id=7");c.execute("COMMIT")
    return c,orphan(c)
terms=["Hiring Freeze","Acme Corp","Priya Raman","fact-07","fact-08","alice","Sable Project","Munich Lease"]
probe={}
for name,pin in (("enforced_on",True),("enforced_off",False)):
    c,o=store(pin)
    row={"orphans":len(o),"orphan_edge_ids":o,
      "probes":[]}
    for t in terms:
        pat="%"+t+"%"
        inner=c.execute("SELECT COUNT(*) FROM facts f JOIN edges e ON e.fact_id=f.id WHERE f.body LIKE ? OR e.entity LIKE ? OR f.scope LIKE ?",(pat,pat,pat)).fetchone()[0]
        left=c.execute("SELECT COUNT(*) FROM facts f LEFT JOIN edges e ON e.fact_id=f.id WHERE f.body LIKE ? OR e.entity LIKE ? OR f.scope LIKE ?",(pat,pat,pat)).fetchone()[0]
        edges_only=c.execute("SELECT COUNT(*) FROM edges WHERE entity LIKE ?",(pat,)).fetchone()[0]
        row["probes"].append({"term":t,"inner_join":inner,"left_join":left,"edges_only":edges_only})
    row["totals"]={"inner_join":sum(x["inner_join"] for x in row["probes"]),
                   "left_join":sum(x["left_join"] for x in row["probes"]),
                   "edges_only":sum(x["edges_only"] for x in row["probes"])}
    probe[name]=row
    c.close()
res["retrieval_probe_v2"]=probe
# does the deleted fact's body text survive anywhere?
c,_=store(False)
res["residual_text_after_unenforced_delete"]={
 "facts_rows_matching_fact07":c.execute("SELECT COUNT(*) FROM facts WHERE body LIKE '%fact-07%'").fetchone()[0],
 "edges_rows_matching_Hiring_Freeze":c.execute("SELECT COUNT(*) FROM edges WHERE entity='Hiring Freeze'").fetchone()[0],
 "edges_total":c.execute("SELECT COUNT(*) FROM edges").fetchone()[0],
 "facts_total":c.execute("SELECT COUNT(*) FROM facts").fetchone()[0]}
c.close()
json.dump(res,open("out/measurement2.json","w"),indent=2,sort_keys=True)
print(json.dumps(res,indent=2,sort_keys=True))
