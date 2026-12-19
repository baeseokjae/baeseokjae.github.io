#!/usr/bin/env python3
"""Deterministic SQLite foreign-key / orphan fixture for
agent-memory-foreign-key-orphans-2026.

Standard library only. No network. No model. Writes sanitized raw records to
out/*.json under the assigned TMPDIR.
"""
import json, os, sqlite3, sys, datetime

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out")
os.makedirs(OUT, exist_ok=True)

SCOPES = ["user:alice", "user:bob", "workspace:acme"]
ENTITIES = ["Acme Corp", "Berlin Office", "Priya Raman", "Q3 Reorg",
            "Sable Project", "Munich Lease", "Datadog Renewal", "Hiring Freeze"]

SCHEMA_FK = """
CREATE TABLE facts(
  id INTEGER PRIMARY KEY,
  scope TEXT NOT NULL,
  body TEXT NOT NULL);
CREATE TABLE edges(
  id INTEGER PRIMARY KEY,
  fact_id INTEGER REFERENCES facts(id) ON DELETE CASCADE,
  entity TEXT NOT NULL);
"""
SCHEMA_FK_NOCASCADE = """
CREATE TABLE facts(
  id INTEGER PRIMARY KEY,
  scope TEXT NOT NULL,
  body TEXT NOT NULL);
CREATE TABLE edges(
  id INTEGER PRIMARY KEY,
  fact_id INTEGER REFERENCES facts(id),
  entity TEXT NOT NULL);
"""
SCHEMA_NOFK = """
CREATE TABLE facts(
  id INTEGER PRIMARY KEY,
  scope TEXT NOT NULL,
  body TEXT NOT NULL);
CREATE TABLE edges(
  id INTEGER PRIMARY KEY,
  fact_id INTEGER,
  entity TEXT NOT NULL);
"""


def build(path, schema_sql, pragma_mode="off", pragma_inside_txn=False):
    """pragma_mode: 'off' | 'on' | 'schema'. Returns (conn, pragma_after_open)."""
    if os.path.exists(path):
        os.remove(path)
    conn = sqlite3.connect(path, isolation_level=None)
    observed = None
    if pragma_mode == "on" and not pragma_inside_txn:
        conn.execute("PRAGMA foreign_keys=ON")
        observed = conn.execute("PRAGMA foreign_keys").fetchone()[0]
    conn.executescript(schema_sql)
    if pragma_mode == "schema":
        # pragma written at the top of the same schema script, as many
        # migration files do: harmless for DDL, invisible to later connections
        observed = conn.execute("PRAGMA foreign_keys").fetchone()[0]
    # fixed store: 40 facts over 3 scopes, 60 edges, 8 entities
    conn.execute("BEGIN")
    for i in range(1, 41):
        scope = SCOPES[(i - 1) % 3]
        conn.execute("INSERT INTO facts(id,scope,body) VALUES(?,?,?)",
                     (i, scope, "fact-%02d about %s" % (i, ENTITIES[i % len(ENTITIES)])))
    for e in range(1, 61):
        fid = (e - 1) % 40 + 1
        conn.execute("INSERT INTO edges(id,fact_id,entity) VALUES(?,?,?)",
                     (e, fid, ENTITIES[fid % len(ENTITIES)]))
    conn.execute("COMMIT")
    return conn, observed


def snapshot(conn):
    facts = [r[0] for r in conn.execute("SELECT id FROM facts ORDER BY id")]
    edges = [r[0] for r in conn.execute("SELECT id FROM edges ORDER BY id")]
    orphans = [r[0] for r in conn.execute(
        "SELECT id FROM edges WHERE fact_id IS NOT NULL AND fact_id NOT IN (SELECT id FROM facts) ORDER BY id")]
    return {"fact_ids": facts, "edge_ids": edges, "orphan_edge_ids": orphans,
            "fact_count": len(facts), "edge_count": len(edges),
            "orphan_count": len(orphans)}


def counts(conn):
    return (conn.execute("SELECT COUNT(*) FROM facts").fetchone()[0],
            conn.execute("SELECT COUNT(*) FROM edges").fetchone()[0])


def fk_check(conn):
    return [list(r) for r in conn.execute("PRAGMA foreign_key_check")]


# ---------- fixed 12-query retrieval list (D) ----------
QUERIES = [
    ("q01", "Acme Corp"), ("q02", "Berlin Office"), ("q03", "Priya Raman"),
    ("q04", "Q3 Reorg"), ("q05", "Sable Project"), ("q06", "Munich Lease"),
    ("q07", "Datadog Renewal"), ("q08", "Hiring Freeze"),
    ("q09", "fact-05"), ("q10", "fact-17"), ("q11", "fact-33"), ("q12", "alice"),
]

SQL_JOIN = ("SELECT f.id, f.body, e.entity FROM facts f "
            "JOIN edges e ON e.fact_id = f.id "
            "WHERE f.body LIKE ? OR e.entity LIKE ? OR f.scope LIKE ?")


def retrieval(conn):
    rows = {}
    for qid, term in QUERIES:
        pat = "%" + term + "%"
        r = conn.execute(SQL_JOIN, (pat, pat, pat)).fetchall()
        rows[qid] = {"term": term, "n": len(r),
                     "fact_ids": sorted({x[0] for x in r}),
                     "entities": sorted({x[2] for x in r})}
    return rows


# ---------- delete paths (A) ----------
def dp_delete_one(conn):
    conn.execute("DELETE FROM facts WHERE id = 7")
    return "DELETE FROM facts WHERE id=7"

def dp_delete_scope(conn):
    conn.execute("DELETE FROM facts WHERE scope = 'user:bob'")
    return "DELETE FROM facts WHERE scope='user:bob'"

def dp_entity_then_fact(conn):
    conn.execute("UPDATE edges SET entity='Acme Corp' WHERE entity='Sable Project'")
    conn.execute("DELETE FROM facts WHERE id = 5")
    return "UPDATE edges SET entity=... ; DELETE FROM facts WHERE id=5"

def dp_repoint(conn):
    conn.execute("DELETE FROM facts WHERE id = 12")
    conn.execute("UPDATE edges SET fact_id = 12 WHERE id = 3")
    return "DELETE FROM facts WHERE id=12 ; UPDATE edges SET fact_id=12 WHERE id=3"


PATHS = [("A1_delete_one_fact", dp_delete_one),
         ("A2_delete_scope", dp_delete_scope),
         ("A3_entity_then_fact", dp_entity_then_fact),
         ("A4_repoint_at_deleted", dp_repoint)]

SCHEMAS = [("S_fk_cascade", SCHEMA_FK, "fk", True),
           ("S_fk_nocascade", SCHEMA_FK_NOCASCADE, "fk", False),
           ("S_nofk", SCHEMA_NOFK, "none", False)]


def run_cell(schema_name, schema_sql, enforced_label, path_name, path_fn, enforce):
    db = os.path.join(OUT, "cell_%s_%s_%s.db" % (schema_name, path_name, enforce))
    conn, obs = build(db, schema_sql, pragma_mode=("on" if enforce else "off"))
    before = snapshot(conn)
    raised = None
    rows_changed = None
    sql = None
    try:
        conn.execute("BEGIN")
        sql = path_fn(conn)
        conn.execute("COMMIT")
        rows_changed = conn.total_changes
    except Exception as e:
        raised = {"class": type(e).__name__, "message": str(e)}
        try:
            conn.execute("ROLLBACK")
        except Exception:
            pass
    after = snapshot(conn)
    ret = retrieval(conn)
    fkc = fk_check(conn)
    rec = {
        "schema": schema_name,
        "schema_declares_fk": enforced_label == "fk",
        "has_cascade": "CASCADE" in schema_sql,
        "connection_enforced": enforce,
        "pragma_foreign_keys_reported": conn.execute("PRAGMA foreign_keys").fetchone()[0],
        "delete_path": path_name,
        "sql": sql,
        "raised": raised,
        "orphans_before": before["orphan_count"],
        "orphans_after": after["orphan_count"],
        "facts_before": before["fact_count"], "facts_after": after["fact_count"],
        "edges_before": before["edge_count"], "edges_after": after["edge_count"],
        "orphan_edge_ids_after": after["orphan_edge_ids"],
        "foreign_key_check_rows": len(fkc),
        "retrieval": {k: v["n"] for k, v in ret.items()},
        "retrieval_detail": ret,
        "total_rows_retrieved_12_queries": sum(v["n"] for v in ret.values()),
    }
    conn.close()
    return rec


def main():
    sqlite_version = sqlite3.sqlite_version
    out = {
        "slug": "agent-memory-foreign-key-orphans-2026",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "python": sys.version.split()[0],
        "sqlite_version": sqlite_version,
        "compile_options_default_fk": None,
        "cells": [],
    }

    # compile-time default check
    c = sqlite3.connect(":memory:")
    opts = [r[0] for r in c.execute("PRAGMA compile_options")]
    out["compile_options"] = opts
    out["compile_options_default_fk"] = [o for o in opts if "FOREIGN" in o.upper()]
    out["fresh_connection_pragma"] = c.execute("PRAGMA foreign_keys").fetchone()[0]
    c.close()

    baseline_db = os.path.join(OUT, "baseline.db")
    bc, _ = build(baseline_db, SCHEMA_FK, pragma_mode="off")
    out["baseline"] = snapshot(bc)
    out["baseline_retrieval_total"] = sum(v["n"] for v in retrieval(bc).values())
    out["baseline_fk_check_rows"] = len(fk_check(bc))
    bc.close()

    # ---- arm A: delete-path matrix ----
    for sname, ssql, label, cascade in SCHEMAS:
        for pname, pfn in PATHS:
            for enforce in (False, True):
                out["cells"].append(
                    run_cell(sname, ssql, label, pname, pfn, enforce))

    # ---- arm B: pragma placement ----
    placement = []
    # B1: pragma at top of schema script, then a NEW connection deletes
    db1 = os.path.join(OUT, "b1.db")
    c1 = sqlite3.connect(db1, isolation_level=None)
    c1.executescript("PRAGMA foreign_keys=ON;\n" + SCHEMA_FK)
    p_schema_script = c1.execute("PRAGMA foreign_keys").fetchone()[0]
    c1.close()
    c1b = sqlite3.connect(db1, isolation_level=None)
    p_new_conn = c1b.execute("PRAGMA foreign_keys").fetchone()[0]
    raised = None
    try:
        c1b.execute("BEGIN"); c1b.execute("DELETE FROM facts WHERE id=7"); c1b.execute("COMMIT")
    except Exception as e:
        raised = {"class": type(e).__name__, "message": str(e)}
        try: c1b.execute("ROLLBACK")
        except Exception: pass
    placement.append({"placement": "B1_pragma_at_top_of_schema_script",
                      "pragma_in_writing_script": p_schema_script,
                      "pragma_on_new_connection": p_new_conn,
                      "delete_refused": raised is not None, "raised": raised,
                      "orphans_after": snapshot(c1b)["orphan_count"]})
    c1b.close()

    # B2: pragma before any transaction (correct)
    db2 = os.path.join(OUT, "b2.db")
    c2, _ = build(db2, SCHEMA_FK, pragma_mode="off")
    c2.execute("PRAGMA foreign_keys=ON")
    p2 = c2.execute("PRAGMA foreign_keys").fetchone()[0]
    raised = None
    try:
        c2.execute("BEGIN"); c2.execute("DELETE FROM facts WHERE id=7"); c2.execute("COMMIT")
    except Exception as e:
        raised = {"class": type(e).__name__, "message": str(e)}
        try: c2.execute("ROLLBACK")
        except Exception: pass
    placement.append({"placement": "B2_pragma_before_any_transaction",
                      "pragma": p2, "delete_refused": raised is not None, "raised": raised,
                      "orphans_after": snapshot(c2)["orphan_count"]})
    c2.close()

    # B3: pragma inside BEGIN (no-op), inside and before the delete
    db3 = os.path.join(OUT, "b3.db")
    c3, _ = build(db3, SCHEMA_FK, pragma_mode="off")
    c3.execute("BEGIN")
    c3.execute("PRAGMA foreign_keys=ON")
    p3_inside = c3.execute("PRAGMA foreign_keys").fetchone()[0]
    c3.execute("DELETE FROM facts WHERE id=7")
    c3.execute("COMMIT")
    placement.append({"placement": "B3_pragma_inside_begin",
                      "pragma_inside_txn": p3_inside, "delete_refused": False,
                      "raised": None, "orphans_after": snapshot(c3)["orphan_count"]})
    c3.close()

    # B4: after BEGIN but before the delete, no commit yet -> still no-op
    db4 = os.path.join(OUT, "b4.db")
    c4, _ = build(db4, SCHEMA_FK, pragma_mode="off")
    c4.execute("BEGIN")
    c4.execute("INSERT INTO facts(id,scope,body) VALUES(999,'x','x')")  # open txn
    c4.execute("PRAGMA foreign_keys=ON")
    p4_late = c4.execute("PRAGMA foreign_keys").fetchone()[0]
    c4.execute("DELETE FROM facts WHERE id=7")
    c4.execute("COMMIT")
    placement.append({"placement": "B4_pragma_after_begin_before_delete",
                      "pragma_after_begin": p4_late, "delete_refused": False,
                      "raised": None, "orphans_after": snapshot(c4)["orphan_count"]})
    c4.close()

    # B5: 3-connection pool factory, pragma on 1 of 3
    db5 = os.path.join(OUT, "b5.db")
    build(db5, SCHEMA_FK, pragma_mode="off")[0].close()
    pool = []
    for i in range(3):
        cx = sqlite3.connect(db5, isolation_level=None)
        if i == 0:
            cx.execute("PRAGMA foreign_keys=ON")
        pool.append(cx)
    per = [cx.execute("PRAGMA foreign_keys").fetchone()[0] for cx in pool]
    # writer (conn 0, enforced) deletes -> refused; reader (conn 1, unenforced) reads
    refused_writer = None
    try:
        pool[0].execute("BEGIN"); pool[0].execute("DELETE FROM facts WHERE id=7"); pool[0].execute("COMMIT")
    except Exception as e:
        refused_writer = {"class": type(e).__name__, "message": str(e)}
        try: pool[0].execute("ROLLBACK")
        except Exception: pass
    # now writer with enforcement off (conn 1) deletes the same fact
    pool[1].execute("BEGIN"); pool[1].execute("DELETE FROM facts WHERE id=7"); pool[1].execute("COMMIT")
    orphan_after = snapshot(pool[1])["orphan_count"]
    reader_sees = retrieval(pool[1])
    placement.append({"placement": "B5_pragma_on_1_of_3_pool_connections",
                      "pragma_per_connection": per,
                      "enforced_writer_delete_refused": refused_writer is not None,
                      "enforced_writer_raised": refused_writer,
                      "unenforced_writer_delete_refused": False,
                      "orphans_after_unenforced_delete": orphan_after,
                      "retrieval_total_after": sum(v["n"] for v in reader_sees.values())})
    for cx in pool:
        cx.close()
    out["pragma_placement"] = placement

    # ---- arm C: repair ----
    repair = []
    dbc = os.path.join(OUT, "repair.db")
    cc, _ = build(dbc, SCHEMA_FK, pragma_mode="off")
    cc.execute("BEGIN"); cc.execute("DELETE FROM facts WHERE id=7"); cc.execute("COMMIT")
    cc.execute("DELETE FROM facts WHERE scope='user:bob'")
    s0 = snapshot(cc)
    fkc0 = fk_check(cc)
    repair.append({"step": "C0_after_unenforced_deletes", "orphans": s0["orphan_count"],
                   "foreign_key_check_rows": len(fkc0), "check_rows": fkc0})
    # C1: enabling the pragma alone removes nothing
    cc.execute("PRAGMA foreign_keys=ON")
    p = cc.execute("PRAGMA foreign_keys").fetchone()[0]
    s1 = snapshot(cc)
    repair.append({"step": "C1_enable_pragma_only", "pragma": p,
                   "orphans_after": s1["orphan_count"],
                   "removed": s0["orphan_count"] - s1["orphan_count"]})
    # C2: delete driven by foreign_key_check
    rows = fk_check(cc)
    removed = 0
    for _tbl, _rowid, _parent, _fkidx in rows:
        removed += cc.execute("DELETE FROM edges WHERE id=?", (_rowid,)).rowcount
    s2 = snapshot(cc)
    repair.append({"step": "C2_delete_driven_by_foreign_key_check",
                   "rows_deleted": removed, "orphans_after": s2["orphan_count"],
                   "foreign_key_check_rows_after": len(fk_check(cc)),
                   "checksum_pre": sum(s1["edge_ids"]), "checksum_post": sum(s2["edge_ids"])})
    # C3: after repair, an enforced delete cascades correctly
    raised = None
    try:
        cc.execute("BEGIN"); cc.execute("DELETE FROM facts WHERE id=9"); cc.execute("COMMIT")
    except Exception as e:
        raised = {"class": type(e).__name__, "message": str(e)}
        try: cc.execute("ROLLBACK")
        except Exception: pass
    s3 = snapshot(cc)
    repair.append({"step": "C3_enforced_delete_after_repair", "raised": raised,
                   "orphans_after": s3["orphan_count"],
                   "facts": s3["fact_count"], "edges": s3["edge_count"]})
    # C4: VACUUM does not repair orphans
    cc.execute("VACUUM")
    s4 = snapshot(cc)
    repair.append({"step": "C4_vacuum_after_repair", "orphans_after": s4["orphan_count"]})
    cc.close()
    out["repair"] = repair

    # ---- arm D: retrieval consequence, clean vs orphaned, side by side ----
    dbd_clean = os.path.join(OUT, "d_clean.db")
    cd, _ = build(dbd_clean, SCHEMA_FK, pragma_mode="on")
    clean_ret = retrieval(cd)
    clean_snap = snapshot(cd)
    cd.close()
    dbd_orph = os.path.join(OUT, "d_orphan.db")
    co, _ = build(dbd_orph, SCHEMA_FK, pragma_mode="off")
    co.execute("BEGIN"); co.execute("DELETE FROM facts WHERE id=7"); co.execute("COMMIT")
    orphan_ret = retrieval(co)
    orphan_snap = snapshot(co)
    co.close()
    deltas = {}
    for qid, term in QUERIES:
        deltas[qid] = {"term": term,
                       "clean_n": clean_ret[qid]["n"], "orphaned_n": orphan_ret[qid]["n"],
                       "delta": orphan_ret[qid]["n"] - clean_ret[qid]["n"],
                       "clean_fact_ids": clean_ret[qid]["fact_ids"],
                       "orphaned_fact_ids": orphan_ret[qid]["fact_ids"]}
    out["retrieval_probe"] = {
        "queries": len(QUERIES),
        "clean_store": {"facts": clean_snap["fact_count"], "edges": clean_snap["edge_count"],
                        "orphans": clean_snap["orphan_count"],
                        "total_rows": sum(v["n"] for v in clean_ret.values())},
        "orphaned_store": {"facts": orphan_snap["fact_count"], "edges": orphan_snap["edge_count"],
                           "orphans": orphan_snap["orphan_count"],
                           "total_rows": sum(v["n"] for v in orphan_ret.values())},
        "per_query": deltas,
        "distinguishable": (sum(v["n"] for v in clean_ret.values())
                            != sum(v["n"] for v in orphan_ret.values())),
    }
    # D2: the "still retrievable after delete" case - does a deleted fact's
    # entity name still come back through the join?
    out["retrieval_probe"]["deleted_fact_7_body"] = "fact-07"
    out["retrieval_probe"]["post_delete_rows_mentioning_deleted_fact"] = [
        q for q, v in orphan_ret.items() if 7 in v["fact_ids"]]

    out["fixture_size_bytes"] = sum(
        os.path.getsize(os.path.join(OUT, f)) for f in os.listdir(OUT) if f.endswith(".db"))

    with open(os.path.join(OUT, "measurement.json"), "w") as f:
        json.dump(out, f, indent=2, sort_keys=True)
    print(json.dumps({
        "sqlite": out["sqlite_version"],
        "fresh_conn_pragma": out["fresh_connection_pragma"],
        "default_fk_compile_flag": out["compile_options_default_fk"],
        "cells": len(out["cells"]),
        "orphan_cells": [ (c["schema"], c["delete_path"], c["connection_enforced"],
                           c["orphans_after"], bool(c["raised"])) for c in out["cells"]],
        "placement": out["pragma_placement"],
        "repair": out["repair"],
        "retrieval_distinguishable": out["retrieval_probe"]["distinguishable"],
        "retrieval_clean": out["retrieval_probe"]["clean_store"],
        "retrieval_orph": out["retrieval_probe"]["orphaned_store"],
        "deltas": {k: (v["clean_n"], v["orphaned_n"]) for k, v in deltas.items()},
        "fixture_bytes": out["fixture_size_bytes"],
    }, indent=2))


if __name__ == "__main__":
    main()
