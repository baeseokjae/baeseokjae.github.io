import json,sqlite3,unicodedata,hashlib,platform,datetime
E=[
 ("José Álvarez","Jose\u0301 A\u0301lvarez","Ｊｏｓｅ\u0301 Ａ\u0301ｌｖａｒｅｚ","Jose Alvarez"),
 ("Jose Alvarez","Jose Alvarez","Ｊｏｓｅ Ａｌｖａｒｅｚ","jose alvarez"),
 ("İlker Yılmaz","I\u0307lker Yılmaz","Ｉ\u0307ｌｋｅｒ Ｙıｌｍａｚ","ilker yilmaz"),
 ("Müller","Mu\u0308ller","Ｍｕ\u0308ｌｌｅｒ","Muller"),
 ("Straße GmbH","Stra\u00dfe GmbH","Ｓｔｒａ\u00dfｅ ＧｍｂＨ","Strasse GmbH"),
 ("ÅNGSTRÖM Labs","A\u030angstro\u0308m Labs","Ａ\u030aＮＧＳＴＲＯ\u0308Ｍ Ｌａｂｓ","Angstrom Labs"),
 ("한국어","\u1112\u1161\u11ab\u1100\u116e\u11a8\u110b\u1165","한국어","Korean"),
 ("ﬁ Ligature Co","\ufb01 Ligature Co","ﬁ Ｌｉｇａｔｕｒｅ Ｃｏ","fi Ligature Co"),
 ("Qwen Local","Qwen Local","Ｑｗｅｎ Ｌｏｃａｌ","qwen local"),
 ("Zoe Park","Zoe Park","Ｚｏｅ Ｐａｒｋ","Zoe Park"),
 ("Nguyễn Thị Hoa","Nguye\u0302\u0303n Thi\u0323 Hoa","Ｎｇｕｙễｎ Ｔｈị Ｈｏａ","Nguyen Thi Hoa"),
]
P={"raw":lambda s:s,"nfc":lambda s:unicodedata.normalize("NFC",s),"nfkc_casefold":lambda s:unicodedata.normalize("NFKC",s).casefold()}
out={"env":{"python":platform.python_version(),"sqlite":sqlite3.sqlite_version,"at":datetime.datetime.now(datetime.UTC).isoformat().replace("+00:00","Z"),"entities":len(E),"surface_forms":4,"inserts":44}}
for pn,fn in P.items():
    # A: same person through four surfaces into one UNIQUE(key) table
    c=sqlite3.connect(":memory:"); c.execute("CREATE TABLE e(id INTEGER PRIMARY KEY,name TEXT,key TEXT UNIQUE)")
    ins=col=0
    for ent in E:
        for form in ent:
            try: c.execute("INSERT INTO e(name,key) VALUES(?,?)",(form,fn(form))); ins+=1
            except sqlite3.IntegrityError: col+=1
    rows=c.execute("SELECT key,COUNT(*) FROM e GROUP BY key").fetchall()
    keymap={}
    for ent in E: keymap.setdefault(fn(ent[0]),set()).add(ent[0])
    merges={k:sorted(v) for k,v in keymap.items() if len(v)>1}
    # B: store only canonical, query all four surfaces
    c2=sqlite3.connect(":memory:"); c2.execute("CREATE TABLE e(id INTEGER PRIMARY KEY,key TEXT UNIQUE)")
    for ent in E:
        try: c2.execute("INSERT INTO e(key) VALUES(?)",(fn(ent[0]),))
        except sqlite3.IntegrityError: pass
    hits=miss=0; missed=[]
    for ent in E:
        for form in ent:
            k=fn(form)
            if c2.execute("SELECT 1 FROM e WHERE key=?",(k,)).fetchone(): hits+=1
            else: miss+=1; missed.append(form)
    out[pn]={"unique_collisions":col,"rows_after_44_inserts":len(rows),"rows_over_1_for_one_entity":sum(1 for k,n in rows if False) or sum(1 for ent in E if len({fn(f) for f in ent})>1),
             "entities_split":{ent[0]:len({fn(f) for f in ent}) for ent in E if len({fn(f) for f in ent})>1},
             "distinct_people_merged":merges,
             "single_form_lookup":{"hit_of_44":hits,"miss_of_44":miss,"missed_forms":missed}}
out["sqlite_folding"]={"lower(ÉCOLE)":sqlite3.connect(":memory:").execute("SELECT lower('ÉCOLE')").fetchone()[0],
 "lower(İSTANBUL)":sqlite3.connect(":memory:").execute("SELECT lower('İSTANBUL')").fetchone()[0],
 "upper(straße)":sqlite3.connect(":memory:").execute("SELECT upper('straße')").fetchone()[0],
 "nocase:José=Jose":bool(sqlite3.connect(":memory:").execute("SELECT 'José'='Jose' COLLATE NOCASE").fetchone()[0]),
 "nocase:İlker=ilker":bool(sqlite3.connect(":memory:").execute("SELECT 'İlker'='ilker' COLLATE NOCASE").fetchone()[0])}
for rd in (1,0):
    c=sqlite3.connect(":memory:"); c.execute(f"CREATE VIRTUAL TABLE t USING fts5(name, tokenize=\"unicode61 remove_diacritics {rd}\")")
    for i,ent in enumerate(E): c.execute("INSERT INTO t(rowid,name) VALUES(?,?)",(i+1,ent[0]))
    out[f"fts5_remove_diacritics_{rd}"]={q:[r[0] for r in c.execute("SELECT name FROM t WHERE t MATCH ? ORDER BY rowid",(f'"{q}"',))] for q in ("jose","José","muller","strasse","qwen local")}
out["python_casefold"]={s:unicodedata.normalize("NFKC",s).casefold() for s in ("Straße","İlker","ﬁ","Ｑｗｅｎ")}
out["casefold_İlker"]=[hex(ord(x)) for x in "İlker".casefold()]
print(json.dumps(out,ensure_ascii=False,indent=1))
