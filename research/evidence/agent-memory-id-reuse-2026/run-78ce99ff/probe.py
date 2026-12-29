"""Deterministic stdlib SQLite regression fixture; run with an assigned TMPDIR."""
import csv
import json
import os
import platform
import sqlite3
import sys
import time
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parent
N, REPS, PAGE, MAX_PAGES = 5000, 5, 4096, 256
OLD, NEW = 'platform storage policy', 'billing timeout policy'
CASES = ('S', 'A', 'R', 'RA', 'F', 'U', 'U1', 'D', 'P')


def utc():
    return datetime.now(timezone.utc).isoformat(timespec='milliseconds').replace('+00:00', 'Z')


def scalar(db, sql):
    return db.execute(sql).fetchone()[0]


def match(db, token):
    return db.execute('SELECT f.rowid, m.body FROM memory_fts f LEFT JOIN memory m '
                      'ON m.id=f.rowid WHERE memory_fts MATCH ? ORDER BY f.rowid', (token,)).fetchall()


def phantom_count(hits):
    # Dedicated ASCII whole-word token; not a generic tokenizer validator.
    return sum('platform' not in (body or '').split() for _, body in hits)


def memory_integrity_check(db):
    old_hits = match(db, 'platform')
    projected = scalar(db, 'SELECT count(*) FROM memory_fts')
    content = scalar(db, 'SELECT count(*) FROM memory')
    # rank=1 compares index postings to the external content as well as checking the index.
    try:
        db.execute("INSERT INTO memory_fts(memory_fts, rank) VALUES('integrity-check', 1)")
        code = 'ok'
    except sqlite3.DatabaseError as exc:
        if exc.sqlite_errorname != 'SQLITE_CORRUPT_VTAB':
            raise
        code = exc.sqlite_errorname
    if code == 'ok':
        assert projected == content and phantom_count(old_hits) == 0
    return dict(count_fts=projected, count_memory=content, old_hits=old_hits,
                phantoms=phantom_count(old_hits), integrity=code,
                ok=projected == content and not phantom_count(old_hits) and code == 'ok')


def cell(db, case):
    add = 'INSERT INTO memory(session_id, body) VALUES(?, ?)'
    auto = case in ('F', 'RA')
    default_recursive = scalar(db, 'PRAGMA recursive_triggers')
    if case == 'U1':
        db.execute('PRAGMA recursive_triggers=ON')
    mode = scalar(db, 'PRAGMA recursive_triggers')
    db.executescript((ROOT / 'schema.sql').read_text().format(autoincrement='AUTOINCREMENT' if auto else ''))
    db.executemany(add, (('seed', f'fact {i} topic{i % 97}') for i in range(1, N + 1)))
    is_text_update = case in ('U', 'U1', 'D', 'P')
    target = N // 2 if is_text_update else N if case in ('R', 'RA') else 2
    db.execute('UPDATE memory SET body=? WHERE id=?', (OLD, target))
    historical_ids = {x[0] for x in db.execute('SELECT id FROM memory')}
    if case == 'A':
        db.execute('INSERT INTO audit(memory_id, expected_body) SELECT id, body FROM memory WHERE id=?', (target,))
    if case in ('R', 'RA'):
        db.execute('UPDATE memory SET superseded_by=? WHERE id=4', (target,))
    if case in ('R', 'RA'):
        lookup = 'SELECT t.body FROM memory p LEFT JOIN memory t ON t.id=p.superseded_by WHERE p.id=4'
    elif case == 'A':
        lookup = 'SELECT m.body FROM audit a LEFT JOIN memory m ON m.id=a.memory_id WHERE a.seq=1'
    else:
        lookup = f'SELECT (SELECT body FROM memory WHERE id={target})'
    resolve = lambda: scalar(db, lookup)
    db.commit()
    baseline = resolve()
    assert baseline == OLD and memory_integrity_check(db)['ok']
    db.commit()
    sizes = [scalar(db, 'PRAGMA page_count') * PAGE]
    gap = None
    ids = []
    if case in ('S', 'A', 'F', 'R', 'RA', 'D'):
        if case in ('S', 'A', 'F'):
            db.execute('DELETE FROM memory')
        else:
            db.execute('DELETE FROM memory WHERE id=?', (target,))
        gap = resolve()
        assert gap is None
        if case != 'D':  # D keeps delete+insert atomic; gap there is local to writer.
            db.commit()
        sizes.append(scalar(db, 'PRAGMA page_count') * PAGE)
        for session, body in ((('alpha', 'deploy window'), ('beta', NEW)) if case in ('S', 'A', 'F') else (('beta', NEW),)):
            if case == 'D':
                db.execute('INSERT INTO memory(id, session_id, body) VALUES(?, ?, ?)', (target, session, body))
            else:
                ids.append(db.execute(add, (session, body)).lastrowid)
    else:
        statement = ('INSERT INTO memory(id, session_id, body) VALUES(?, ?, ?) '
                     'ON CONFLICT(id) DO UPDATE SET body=excluded.body' if case == 'P' else
                     'INSERT OR REPLACE INTO memory(id, session_id, body) VALUES(?, ?, ?)')
        db.execute(statement, (target, 'seed', NEW))
    db.commit()
    sizes.append(scalar(db, 'PRAGMA page_count') * PAGE)
    new_id = ids[-1] if ids else target
    after = resolve()
    before_rebuild = memory_integrity_check(db)
    new_hits = match(db, 'billing')
    absent = (new_id, NEW) not in new_hits
    started = time.perf_counter_ns()
    db.execute("INSERT INTO memory_fts(memory_fts) VALUES('rebuild')")
    db.commit()
    rebuild_us = (time.perf_counter_ns() - started) // 1000
    after_rebuild = memory_integrity_check(db)
    assert after_rebuild['ok'] and (new_id, NEW) in match(db, 'billing')
    sizes.append(scalar(db, 'PRAGMA page_count') * PAGE)
    link = case in ('R', 'RA')
    return dict(shape=case, default_recursive=default_recursive, effective_recursive=mode,
                auto_inserts=len(ids), ids_reused=sum(x in historical_ids for x in ids),
                wrong_ref=None if is_text_update else int(after not in (None, baseline)),
                missing_ref=None if is_text_update else int(after is None),
                link_gap=int(gap is None) if link else None, link_final_dangling=int(after is None) if link else None,
                projected_count=before_rebuild['count_fts'], content_count=before_rebuild['count_memory'],
                phantoms=before_rebuild['phantoms'], new_token_missing=int(absent),
                rank1=before_rebuild['integrity'], phantoms_after=after_rebuild['phantoms'],
                removed_by_rebuild=before_rebuild['phantoms']-after_rebuild['phantoms'],
                rebuild_us=rebuild_us, observed_db_bytes=max(sizes),
                trace=dict(target=target, before=baseline, after_delete=gap, final=after,
                           auto_allocated_ids=ids, retired_match=before_rebuild['old_hits'], new_match=new_hits))


def main():
    out = Path(sys.argv[1]).resolve()
    start, t0 = utc(), time.monotonic()
    rows, traces = [], []
    with TemporaryDirectory(prefix='memory-id-', dir=os.environ['TMPDIR']) as tmp:
        for rep in range(1, REPS + 1):
            for case in CASES:
                path = Path(tmp) / 'fixture.sqlite'
                with closing(sqlite3.connect(path)) as db:
                    db.execute(f'PRAGMA page_size={PAGE}')
                    assert scalar(db, f'PRAGMA max_page_count={MAX_PAGES}') == MAX_PAGES
                    assert scalar(db, 'PRAGMA journal_mode=MEMORY') == 'memory'
                    db.execute('PRAGMA temp_store=MEMORY')
                    db.execute('PRAGMA foreign_keys=OFF')
                    assert scalar(db, 'PRAGMA foreign_keys') == 0
                    row = dict(rep=rep, **cell(db, case))
                assert list(Path(tmp).iterdir()) == [path]
                path.unlink()
                traces.append(dict(rep=rep, shape=case, **row.pop('trace')))
                rows.append(row)
    assert len(rows) == len(CASES) * REPS
    with (out / 'probe_results.csv').open('x', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    (out / 'traces.json').write_text(json.dumps(traces, indent=2) + '\n')
    env = dict(started_at=start, ended_at=utc(),
               elapsed_seconds=round(time.monotonic() - t0, 3), python=platform.python_version(),
               sqlite=sqlite3.sqlite_version, os=platform.system(), arch=platform.machine(),
               seed_rows_per_cell=N, cells=len(rows), replications=REPS, page_size=PAGE,
               db_page_cap=MAX_PAGES, cumulative_db_upper_bound_bytes=len(rows)*MAX_PAGES*PAGE,
               cumulative_observed_sampled_bytes=sum(r['observed_db_bytes'] for r in rows),
               peak_observed_sampled_bytes=max(r['observed_db_bytes'] for r in rows),
               journal_mode='MEMORY (no WAL or on-disk journal)', network='none (stdlib local fixture)')
    (out / 'fixture_run.json').write_text(json.dumps(env, indent=2) + '\n')
    print(json.dumps(env))


if __name__ == '__main__':
    main()
