#!/usr/bin/env python3
"""Build a tiny offline Git repo; compare three hypothetical PR heads."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
OWNER_FILE = '.github/CODEOWNERS'
SOURCE = 'catalog/limit.py'
TEST = 'catalog/test_limit.py'
SAME = 'catalog/labels.json'
CROSS = 'mobile/labels.json'
VARIANTS = ('minimal', 'same_owner', 'cross_owner')
REGRESSION = '''import unittest

from catalog.limit import page_size


class PageSizeTest(unittest.TestCase):
    def test_small_request(self):
        self.assertEqual(page_size(12), 12)

    def test_at_cap(self):
        self.assertEqual(page_size(25), 25)

    def test_over_cap(self):
        self.assertEqual(page_size(30), 25)


unittest.main(verbosity=2)
'''


def make_repo(repo, git):
    git('init', '-q', '-b', 'main', '--object-format=sha1', '--template=')
    compact = '{"label":"Browse","enabled":true}\n'
    pretty = '{\n  "label": "Browse",\n  "enabled": true\n}\n'
    assert json.loads(compact) == json.loads(pretty)
    original = 'def page_size(requested):\n    return min(requested, 24)\n'
    fixed = 'def page_size(requested):\n    return min(requested, 25)\n'
    snapshots = [
        ('main', {OWNER_FILE: '/catalog/ @example/catalog\n/mobile/ @example/mobile\n',
                  SOURCE: original, SAME: compact, CROSS: compact}),
        ('minimal', {SOURCE: fixed, TEST: REGRESSION}),
        ('same_owner', {SOURCE: fixed, TEST: REGRESSION, SAME: pretty}),
        ('cross_owner', {SOURCE: fixed, TEST: REGRESSION, CROSS: pretty}),
    ]
    stream = bytearray()
    for i, (name, files) in enumerate(snapshots, 1):
        stream.extend((f'commit refs/heads/{name}\nmark :{i}\n'
                       'committer Fixture <fixture@example.invalid> 0 +0000\n'
                       'data 7\nfixture\n').encode())
        if i > 1:
            stream.extend(b'from :1\n')
        for path, text in sorted(files.items()):
            blob = text.encode()
            stream.extend(f'M 100644 inline {path}\ndata {len(blob)}\n'.encode())
            stream.extend(blob + b'\n')
        stream.extend(b'\n')
    git('fast-import', '--quiet', input=bytes(stream))
    assert git('remote') == b''


def read_rules(owner_blob):
    """Only this fixture's two root-anchored directory rules, not general CODEOWNERS."""
    rules = []
    for line in owner_blob.decode().splitlines():
        prefix, team = line.split()
        assert prefix.startswith('/') and prefix.endswith('/') and prefix.count('/') == 2
        assert prefix[1:-1].isalpha() and team.startswith('@example/')
        rules.append((prefix[1:], team))
    return rules


def measure(root):
    repo = root / 'fixture'
    repo.mkdir()
    harness = root / 'harness'
    harness.mkdir()
    env = {'PATH': os.environ['PATH'], 'HOME': str(root), 'TMPDIR': str(root),
           'LC_ALL': 'C', 'GIT_CONFIG_GLOBAL': os.devnull, 'GIT_CONFIG_NOSYSTEM': '1',
           'GIT_CONFIG_COUNT': '0', 'PYTHONDONTWRITEBYTECODE': '1'}

    def git(*args, input=None):
        return subprocess.run(['git', *args], cwd=repo, env=env, input=input,
                              check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE).stdout

    make_repo(repo, git)
    base = git('rev-parse', 'main').decode().strip()
    rules_blob = git('show', f'main:{OWNER_FILE}')
    rules = read_rules(rules_blob)
    test_bytes = git('show', f'minimal:{TEST}')

    def run_tests(revision):
        pkg = harness / 'catalog'
        pkg.mkdir(exist_ok=True)
        (pkg / 'limit.py').write_bytes(git('show', f'{revision}:{SOURCE}'))
        proc = subprocess.run([sys.executable, '-B', '-'], cwd=harness, env=env,
                              input=test_bytes, capture_output=True, timeout=10)
        log = proc.stderr.decode().splitlines()
        # Wall-time in unittest's output is not an observation in this fixture.
        log = [row if not row.startswith('Ran 3 tests in ') else 'Ran 3 tests' for row in log]
        assert 'Ran 3 tests' in log and not any(row.startswith(('ERROR:', 'skipped')) for row in log)
        return {'exit_code': proc.returncode, 'stdout': proc.stdout.decode(), 'unittest_stderr': log}

    control = run_tests('main')
    failures = [line for line in control['unittest_stderr'] if line.startswith('FAIL:')]
    assert control['exit_code'] == 1 and len(failures) == 2
    assert {line.split()[1] for line in failures} == {'test_at_cap', 'test_over_cap'}
    manifest = json.loads((HERE / 'manifest.json').read_text(encoding='utf-8'))
    variants = {}
    functional_diff = git('diff', base, 'minimal', '--', SOURCE, TEST)
    for name in VARIANTS:
        assert git('merge-base', 'main', name).decode().strip() == base
        assert git('show', f'{name}:{OWNER_FILE}') == rules_blob
        names = sorted(p.decode() for p in git('diff', '--name-only', '-z', base, name, '--').split(b'\0') if p)
        matches = {p: [team for prefix, team in rules if p.startswith(prefix)] for p in names}
        assert all(len(items) == 1 for items in matches.values()), matches
        teams = sorted({team for items in matches.values() for team in items})
        numstat = git('diff', '--numstat', base, name, '--').decode().splitlines()
        sizes = [row.split('\t', maxsplit=2) for row in numstat]
        summary = {'paths': names, 'teams': teams, 'added_lines': sum(int(row[0]) for row in sizes),
                   'deleted_lines': sum(int(row[1]) for row in sizes)}
        assert {'paths': names, 'teams': teams} == manifest[name], (name, summary, manifest[name])
        assert git('diff', base, name, '--', SOURCE, TEST) == functional_diff
        assert git('show', f'{name}:{TEST}') == test_bytes
        incidental = [p for p in names if p not in {SOURCE, TEST}]
        for path in incidental:
            assert json.loads(git('show', f'main:{path}')) == json.loads(git('show', f'{name}:{path}'))
        tests = run_tests(name)
        assert tests['exit_code'] == 0 and 'OK' in tests['unittest_stderr'], tests
        variants[name] = dict(summary, head=git('rev-parse', name).decode().strip(),
                              path_owner={p: hits[0] for p, hits in matches.items()},
                              raw_numstat=numstat, regression=tests)
    assert base == git('rev-parse', 'main').decode().strip()
    assert variants['same_owner']['regression'] == variants['cross_owner']['regression'] == variants['minimal']['regression']
    for key, delta in (('added_lines', 4), ('deleted_lines', 1)):
        assert variants['same_owner'][key] == variants['cross_owner'][key] == variants['minimal'][key] + delta
    return {'git_version': git('--version').decode().strip(), 'python_version': sys.version.split()[0],
            'base_ref': 'main', 'base_commit': base, 'base_codeowners': rules_blob.decode(),
            'suite_blob': git('rev-parse', f'minimal:{TEST}').decode().strip(),
            'base_control': control, 'functional_diff': functional_diff.decode(), 'variants': variants}


if __name__ == '__main__':
    assigned = Path(os.environ['TMPDIR']).resolve(strict=True)
    with tempfile.TemporaryDirectory(prefix='owner-fixture-', dir=assigned) as scratch:
        result = measure(Path(scratch))
        result['scratch_file_bytes'] = sum(p.stat().st_size for p in Path(scratch).rglob('*') if p.is_file())
    print(json.dumps(result, indent=2))
