#!/usr/bin/env python3
"""Check the captured CSV against an independent literal oracle."""
import csv
import json
from pathlib import Path
import sys

path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).with_name('fixture-results.csv')
with path.open(newline='', encoding='ascii') as f:
    rows = list(csv.DictReader(f))
keys = {(int(r['replaced_per_edited_file']), r['comparison'], r['mode']): r for r in rows}
assert len(rows) == len(keys) == 39
fields = ('correct_pairs', 'missing_pairs', 'wrong_pairs', 'added_lines', 'deleted_lines')
modes = ('--no-renames', '-M50%', '-M90%')
truth = {('old/alpha.txt', 'new/anchor.txt'), ('old/beta.txt', 'new/beacon.txt'),
         ('old/gamma.txt', 'new/gauge.txt')}
move = [(0, 3, 0, 300, 300), (3, 0, 0, 0, 0), (3, 0, 0, 0, 0)]
endpoints = {
    5: [(0, 3, 0, 300, 400), (3, 0, 0, 10, 110), (3, 0, 0, 10, 110)],
    25: [(0, 3, 0, 300, 400), (3, 0, 0, 50, 150), (1, 2, 0, 200, 300)],
    60: [(0, 3, 0, 300, 400), (1, 2, 1, 140, 240), (1, 2, 0, 200, 300)],
}
for (n, cmp_type, mode), row in keys.items():
    expected = set() if cmp_type == 'split-edit' else truth
    rec = [x.split('\t') for x in json.loads(row['name_status_raw'])]
    got = {tuple(x[1:]) for x in rec if x[0].startswith('R')}
    numstat = [tuple(map(int, x.split('\t')[:2])) for x in json.loads(row['numstat_raw'])]
    assert {tuple(x) for x in json.loads(row['expected_map'])} == expected
    assert int(row['expected_pairs']) == len(expected)
    counts = tuple(int(row[x]) for x in fields)
    assert counts == (len(got & expected), len(expected - got), len(got - expected),
                      sum(x[0] for x in numstat), sum(x[1] for x in numstat))
    if cmp_type in ('pure-move', 'split-move'):
        assert counts == move[modes.index(mode)]
    elif cmp_type == 'split-edit':
        assert counts == (0, 0, 0, 2*n, 100+2*n)
        assert rec == [['M', 'new/anchor.txt'], ['M', 'new/beacon.txt'], ['D', 'old/decoy.txt']]
    else:
        assert counts == endpoints[n][modes.index(mode)]
        if (n, mode) == (60, '-M50%'):
            assert ['R060', 'old/decoy.txt', 'new/anchor.txt'] in rec

for n in (5, 25, 60):
    for m in modes:
        one, final, split_move, edit = (keys[n, c, m] for c in
                                        ('one-commit', 'split-endpoints', 'split-move', 'split-edit'))
        assert one['start_commit'] == final['start_commit'] == split_move['start_commit']
        assert one['end_commit'] != final['end_commit'] == edit['end_commit']
        assert split_move['end_commit'] == edit['start_commit']
        for key in ('end_tree', 'name_status_raw', 'numstat_raw'):
            assert one[key] == final[key]
        assert split_move['end_tree'] == keys[0, 'pure-move', m]['end_tree']
print('Verified 39 rows, literal oracle, decoy pairing and equal final trees/diffs.')
