#!/usr/bin/env python3
"""Check the observed CSV against independently specified fixture outcomes."""
import csv
import json
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).parent
RESULTS = Path(sys.argv.pop(1)) if len(sys.argv) > 1 else HERE / 'fixture-results.csv'
VIEWS = ('default', '-b', '-w')
VISIBLE = {
    'operator': [('operator',), ('operator',), ()],
    'dedent': [('dedent',), (), ()],
    'label': [('label',), (), ()],
    'numeric': [('numeric',), ('numeric',), ('numeric',)],
    'mixed': [('dedent', 'numeric'), ('numeric',), ('numeric',)],
}
BASE = [[11, 'ready now', 3], [2, 'ready now', 3]]
OUTPUT = {
    'operator': BASE,
    'dedent': [BASE[0], [11, 'ready now', 3]],
    'label': [[11, 'ready  now', 3], [2, 'ready  now', 3]],
    'numeric': [[11, 'ready now', 4], [2, 'ready now', 4]],
    'mixed': [[11, 'ready now', 4], [11, 'ready now', 4]],
}


class Results(unittest.TestCase):
    def test_matrix(self):
        data = RESULTS.read_bytes()
        self.assertNotIn(b'\r', data)
        rows = list(csv.DictReader(data.decode('ascii').splitlines()))
        self.assertEqual([(r['case'], r['view']) for r in rows],
                         [(case, view) for case in VISIBLE for view in VIEWS])
        for row in rows:
            case, view = row['case'], row['view']
            expected = VISIBLE[case][VIEWS.index(view)]
            with self.subTest(case=case, view=view):
                self.assertEqual(row['git_version'], '2.43.0')
                self.assertEqual(row['python_version'], '3.12.3')
                self.assertEqual(row['path'], 'review_case.py')
                self.assertEqual(tuple(json.loads(row['visible_seeds'])), expected)
                self.assertEqual(int(row['hunks']), len(expected))
                self.assertEqual(int(row['added_lines']), len(expected))
                self.assertEqual(int(row['deleted_lines']), len(expected))
                self.assertEqual(int(row['changed_lines']), 2 * len(expected))
                for i, branch in enumerate(('true', 'false')):
                    self.assertEqual(json.loads(row[f'before_{branch}']), BASE[i])
                    self.assertEqual(json.loads(row[f'after_{branch}']), OUTPUT[case][i])
                    self.assertEqual(row[f'label_equal_{branch}'], str(case != 'label').lower())


if __name__ == '__main__':
    unittest.main()
