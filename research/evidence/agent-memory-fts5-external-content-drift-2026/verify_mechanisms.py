#!/usr/bin/env python3
"""Re-check the mechanism claims of agent-memory-fts5-external-content-drift-2026.

This is not the original fixture harness (that script was not retained outside
the run's scratch directory). It is a smaller, standard-library-only check that
re-records, on the build it runs on, the four observations the article makes:

1. after an ordinary UPDATE on the content table, MATCH still returns the row
   and snippet()/highlight() render the CURRENT text while bracketing a token
   the query did not ask for (the snippet/query mismatch the matrix counts);
2. after an ordinary DELETE, bare MATCH returns the deleted rowid and a column
   fetch raises SQLITE_CORRUPT_VTAB (267), while both integrity checks stay
   silent;
3. ghost rowids can only be counted through a MATCH (a non-MATCH SELECT is
   passed through to the content table), and the set difference is non-zero;
4. MATCH 'anchor' matches nothing while MATCH 'anchor*' matches every indexed
   row, because unicode61 treats anchor001 as a single token.

Usage: python3 verify_mechanisms.py [output.json]
Writes the record to output.json (default: corrections-check.json beside this
script). In-memory database only; no network; deterministic; runs in under a
second.
"""
import json
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

SEED = 20261217  # recorded for provenance; the fixture below is fixed, not random


def body(i):
    return f"gamma subj{i:02d} anchor{i:03d}"


def build(n=60):
    """Store with an external-content FTS5 table and NO sync triggers."""
    db = sqlite3.connect(":memory:")
    db.executescript(
        """
        CREATE TABLE facts(
          id INTEGER PRIMARY KEY, scope TEXT, body TEXT NOT NULL, updated_at TEXT);
        CREATE VIRTUAL TABLE facts_fts USING fts5(
          body, content='facts', content_rowid='id', tokenize='unicode61');
        """
    )
    db.executemany(
        "INSERT INTO facts(id, scope, body, updated_at) VALUES(?,?,?,?)",
        [(i, "project", body(i), "2026-12-17T00:00:00Z") for i in range(1, n + 1)],
    )
    db.execute("INSERT INTO facts_fts(facts_fts) VALUES('rebuild')")
    return db


def try_sql(db, sql, params=()):
    try:
        return {"rows": db.execute(sql, params).fetchall(), "raises": False}
    except sqlite3.Error as exc:
        return {
            "raises": True,
            "exception_class": type(exc).__name__,
            "sqlite_errorcode": getattr(exc, "sqlite_errorcode", None),
            "sqlite_errorname": getattr(exc, "sqlite_errorname", None),
            "message": str(exc),
        }


def main():
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).with_name("corrections-check.json")
    record = {
        "script": "verify_mechanisms.py",
        "purpose": "correction-round re-check of the article's mechanism claims; NOT the original harness",
        "sqlite_version": sqlite3.sqlite_version,
        "python_version": sys.version.split()[0],
        "seed": SEED,
        "checked_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "fixture": "60 facts, ids 1..60, bodies 'gamma subj<NN> anchor<NNN>', external-content FTS5 table, no triggers",
    }

    # 1. update: index keeps the old token, snippet renders the new text
    db = build()
    db.executemany(
        "UPDATE facts SET body=?, updated_at='2026-12-19T00:00:00Z' WHERE id=?",
        [(f"gamma rot1x{i} anchor{i:03d}", i) for i in range(11, 21)],
    )
    match = db.execute(
        "SELECT rowid FROM facts_fts WHERE facts_fts MATCH ? ORDER BY rowid", ("subj11",)
    ).fetchall()
    snip = db.execute(
        "SELECT rowid, snippet(facts_fts,0,'[',']','...',8) FROM facts_fts WHERE facts_fts MATCH ?",
        ("subj11",),
    ).fetchall()
    current = db.execute("SELECT body FROM facts WHERE id=11").fetchone()[0]
    snippet_text = snip[0][1] if snip else None
    record["check_1_update_snippet"] = {
        "content_text_after_update": current,
        "match_old_term_rowids": [r[0] for r in match],
        "snippet_rowid": snip[0][0] if snip else None,
        "snippet_text": snippet_text,
        "snippet_contains_searched_term": bool(snippet_text and "subj11" in snippet_text),
        "bracketed_token": (
            snippet_text[snippet_text.find("[") + 1 : snippet_text.find("]")] if snippet_text and "[" in snippet_text else None
        ),
        "note": (
            "MATCH still answers with the pre-update token; the column fetch returns the current "
            "content-table text with the highlight offsets of the stale index, so the brackets sit on a "
            "token the query never asked for and the searched term is absent from the snippet."
        ),
    }
    record["check_1_update_snippet"]["stale_hits_for_the_probe_query"] = len(match)

    # 2. delete: bare MATCH returns the rowid, column fetch raises 267
    db.execute("DELETE FROM facts WHERE id=7")
    deleted_match = try_sql(db, "SELECT rowid FROM facts_fts WHERE facts_fts MATCH ?", ("subj07",))
    deleted_snip = try_sql(
        db, "SELECT rowid, snippet(facts_fts,0,'[',']','...',8) FROM facts_fts WHERE facts_fts MATCH ?", ("subj07",)
    )
    deleted_hi = try_sql(db, "SELECT highlight(facts_fts,0,'[',']') FROM facts_fts WHERE facts_fts MATCH ?", ("subj07",))
    record["check_2_delete_column_fetch"] = {
        "bare_match": deleted_match,
        "snippet": deleted_snip,
        "highlight": deleted_hi,
        "integrity_check_pragma": try_sql(db, "PRAGMA integrity_check"),
        "integrity_check_fts5": try_sql(db, "INSERT INTO facts_fts(facts_fts) VALUES('integrity-check')"),
        "count_star_fts_table": db.execute("SELECT count(*) FROM facts_fts").fetchone()[0],
        "count_star_content_table": db.execute("SELECT count(*) FROM facts").fetchone()[0],
        "note": "non-MATCH SELECT is passed through to the content table, so the count is the content count",
    }

    # 3. ghost derivation, and the pass-through trap
    index_ids = [r[0] for r in db.execute("SELECT rowid FROM facts_fts WHERE facts_fts MATCH ?", ("anchor*",)).fetchall()]
    content_ids = [r[0] for r in db.execute("SELECT id FROM facts").fetchall()]
    ghost_ids = sorted(set(index_ids) - set(content_ids))
    missing_ids = sorted(set(content_ids) - set(index_ids))
    record["check_3_ghost_derivation"] = {
        "match_anchor_star_rowids": len(index_ids),
        "content_ids": len(content_ids),
        "ghost_rowids": len(ghost_ids),
        "ghost_sample": ghost_ids[:5],
        "missing_ids": len(missing_ids),
        "select_rowid_without_match": len(db.execute("SELECT rowid FROM facts_fts").fetchall()),
        "note": "ghosts are the set difference between MATCH-returned rowids and content ids; a plain SELECT rowid FROM facts_fts returns the content table's rows",
    }

    # 4. prefix behaviour of unicode61 tokenisation
    record["check_4_prefix_token"] = {
        "match_anchor_star": len(index_ids),
        "match_anchor_bare": len(
            db.execute("SELECT rowid FROM facts_fts WHERE facts_fts MATCH ?", ("anchor",)).fetchall()
        ),
        "note": "unicode61 keeps digits as token characters, so anchor001 is one token and the bare stem matches nothing",
    }

    # 5. why fts5vocab was not used for the ghost count
    try:
        db.execute("CREATE VIRTUAL TABLE facts_vocab USING fts5vocab(facts_fts,'row')")
        vocab = {
            "rows": db.execute("SELECT count(*) FROM facts_vocab").fetchone()[0],
            "distinct_doc_values": db.execute("SELECT count(DISTINCT doc) FROM facts_vocab").fetchone()[0],
            "columns": [d[0] for d in db.execute("SELECT * FROM facts_vocab LIMIT 1").description],
            "doc_sample": [r[0] for r in db.execute("SELECT DISTINCT doc FROM facts_vocab LIMIT 5").fetchall()],
        }
    except sqlite3.Error as exc:
        vocab = {"raises": True, "exception_class": type(exc).__name__, "message": str(exc)}
    record["check_5_fts5vocab_row"] = {
        **vocab,
        "note": "in this build fts5vocab(row) does not expose one row per indexed document, so it cannot enumerate index docs; the MATCH-anchor set difference is used instead",
    }

    out.write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps(record, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
