#!/usr/bin/env python3
"""Offline, read-only to the caller's repo. Git 2.43.0; CSV to stdout."""
import csv
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

MOVES = {f'old/{x}.txt': f'new/{y}.txt' for x, y in
         [('alpha', 'anchor'), ('beta', 'beacon'), ('gamma', 'gauge')]}
DECOY = 'old/decoy.txt'
LEVELS = (0, 5, 25, 60)
OPTIONS = ('--no-renames', '-M50%', '-M90%')
DIFF = ('--no-color', '--no-ext-diff', '--no-textconv', '--diff-algorithm=myers',
        '--no-indent-heuristic', '--no-rename-empty', '-l0')
# Clean process environment: no injected GIT_* config, attrs, paths or hooks.
ENV = {**{k: os.environ[k] for k in ('PATH', 'SYSTEMROOT') if k in os.environ},
       'LC_ALL': 'C', 'TZ': 'UTC', 'GIT_CONFIG_NOSYSTEM': '1',
       'GIT_ATTR_NOSYSTEM': '1', 'GIT_CONFIG_GLOBAL': os.devnull,
       'GIT_AUTHOR_DATE': '2026-01-01T00:00:00Z',
       'GIT_COMMITTER_DATE': '2026-01-01T00:00:00Z'}


def git(repo, *args):
    return subprocess.check_output(['git', '-c', f'core.attributesFile={os.devnull}',
                                    '-c', 'core.autocrlf=false', '-c', 'core.fileMode=false',
                                    '-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid',
                                    '-c', 'gc.auto=0', *args], cwd=repo, env=ENV,
                                   encoding='ascii')


def write(repo, path, flavors):
    (repo / path).write_bytes(''.join(f'{i:03d} fixed-width synthetic {flavor}\n'
                                      for i, flavor in enumerate(flavors, 1)).encode('ascii'))


def snapshot(repo, label, parent=None):
    git(repo, 'add', '-A')
    tree = git(repo, 'write-tree').strip()
    parents = ('-p', parent) if parent else ()
    oid = git(repo, 'commit-tree', tree, *parents, '-m',
              f'{label}\n\nCo-Authored-By: Paperclip <noreply@paperclip.ing>').strip()
    git(repo, 'update-ref', 'HEAD', oid)
    return oid


def edit(repo, n):
    # Alpha was physically moved before these replacements, not sourced from decoy.
    # Replacement lines 11..30 happen to equal the same-numbered decoy lines.
    write(repo, 'new/anchor.txt', ['AL1' if i > n else 'DCY' if 11 <= i <= 30 else 'AL2'
                                 for i in range(1, 101)])
    write(repo, 'new/beacon.txt', ['BE2'] * n + ['BE1'] * (100 - n))
    (repo / DECOY).unlink()


def inspect(repo, n, comparison, start, end, mode, truth):
    names = git(repo, 'diff', *DIFF, mode, '--name-status', start, end, '--').splitlines()
    stats = git(repo, 'diff', *DIFF, mode, '--numstat', start, end, '--').splitlines()
    # The fixture paths are fixed ASCII without whitespace or special characters.
    pairs = set()
    for line in names:
        status, *paths = line.split('\t')
        if status.startswith('R'):
            pairs.add(tuple(paths))
        elif status not in ('A', 'D', 'M'):
            raise RuntimeError(f'unexpected fixture status: {line}')
    adds = sum(int(line.split('\t', 2)[0]) for line in stats)
    dels = sum(int(line.split('\t', 2)[1]) for line in stats)
    return dict(replaced_per_edited_file=n, comparison=comparison, mode=mode,
                start_commit=start, end_commit=end,
                end_tree=git(repo, 'rev-parse', f'{end}^{{tree}}').strip(),
                expected_pairs=len(truth), correct_pairs=len(truth & pairs),
                missing_pairs=len(truth - pairs), wrong_pairs=len(pairs - truth),
                added_lines=adds, deleted_lines=dels,
                expected_map=json.dumps(sorted(truth)),
                name_status_raw=json.dumps(names), numstat_raw=json.dumps(stats))


def run(repo):
    version = git(repo, '--version').strip()
    if version != 'git version 2.43.0':
        raise SystemExit(f'Expected git version 2.43.0, got {version}')
    git(repo, 'init', '-q', '--initial-branch=base', '--template=', '--object-format=sha1')
    (repo / 'old').mkdir()
    for name, flavor in [('alpha', 'AL1'), ('beta', 'BE1'), ('gamma', 'GA1')]:
        write(repo, f'old/{name}.txt', [flavor] * 100)
    write(repo, DECOY, ['DCY'] * 50 + ['AL1'] * 50)
    base = snapshot(repo, 'base')
    truth = set(MOVES.items())

    def branch(name):
        git(repo, 'switch', '-qc', name, base)
        (repo / 'new').mkdir(exist_ok=True)
        for old, new in MOVES.items():
            git(repo, 'mv', old, new)

    rows = []
    for n in LEVELS:
        branch(f'one-{n}')
        if n:
            edit(repo, n)
        one = snapshot(repo, f'one-{n}', base)
        comparisons = [('one-commit' if n else 'pure-move', base, one, truth)]
        if n:
            branch(f'split-{n}')
            move = snapshot(repo, f'move-{n}', base)
            edit(repo, n)
            split = snapshot(repo, f'edit-{n}', move)
            if git(repo, 'rev-parse', f'{one}^{{tree}}') != git(repo, 'rev-parse', f'{split}^{{tree}}'):
                raise RuntimeError(f'final trees differ for edit step {n}')
            comparisons += [('split-endpoints', base, split, truth),
                            ('split-move', base, move, truth),
                            ('split-edit', move, split, set())]
        for label, start, end, expected in comparisons:
            for mode in OPTIONS:
                rows.append(inspect(repo, n, label, start, end, mode, expected))
    return rows


if __name__ == '__main__':
    with tempfile.TemporaryDirectory(prefix='git-move-') as folder:
        result = run(Path(folder))
        used = sum(p.lstat().st_blocks * 512 for p in Path(folder).rglob('*'))
        print(f'Allocated fixture bytes at exit, including .git: {used}', file=sys.stderr)
    writer = csv.DictWriter(sys.stdout, list(result[0]), lineterminator='\n')
    writer.writeheader()
    writer.writerows(result)
