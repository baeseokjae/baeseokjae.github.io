"""Compare the same retry while A has an open write. Run with Python 3.12."""
import json
import sqlite3
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

SQL = "INSERT INTO memory(fact) VALUES ('f00')"


def retry(conn):
    try:
        conn.execute(SQL)
        conn.commit()
    except sqlite3.Error as exc:
        conn.rollback()
        return [type(exc).__name__, exc.sqlite_errorname, str(exc)]
    raise AssertionError('unexpected retry success')


def peer(path, shared):
    if shared is not None:
        return retry(shared)
    with closing(sqlite3.connect(path, timeout=0)) as own:
        return retry(own)


def trial(shared, number):
    with tempfile.TemporaryDirectory() as root, ThreadPoolExecutor(1) as pool:
        path = Path(root) / 'test.db'
        with closing(sqlite3.connect(path, timeout=0, check_same_thread=False)) as a:
            a.execute('CREATE TABLE memory(fact TEXT UNIQUE)')
            a.execute(SQL)
            error = pool.submit(peer, path, a if shared else None).result(timeout=5)
            pending = a.in_transaction
            a.commit()
            saved = 'f00'
        with closing(sqlite3.connect(path)) as reader:
            facts = [row[0] for row in reader.execute('SELECT fact FROM memory')]
        return dict(trial=number, shared=shared, peer_error=error,
                    pending_before_commit=pending, acknowledged=saved, stored=facts,
                    python=sys.version.split()[0], sqlite=sqlite3.sqlite_version, ts=time.time())


if __name__ == '__main__':
    for i in range(10):
        for shared in (True, False):
            print(json.dumps(trial(shared, i)), flush=True)
