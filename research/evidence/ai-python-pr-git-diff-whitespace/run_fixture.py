#!/usr/bin/env python3
"""Offline same-path Git/Python comparison. Git 2.43.0, CPython 3.12.3."""
import csv
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import tempfile

PATH = 'review_case.py'
BASE = '\n'.join([
    'def choose(flag):',
    '    if flag:',
    '        pass',
    '        return 11',
    '    return 2',
    '',
    '',
    'def report(flag):',
    '    base = choose(flag)',
    '    value = base+0',
    '    label = "ready now"',
    '    return value, label, rate()',
    '',
    '',
    *[f'# Unchanged spacer {n:02d}' for n in range(1, 21)],
    '',
    'def rate():',
    '    return 3',
    '',
])
EDITS = {
    'operator': ('    value = base+0', '    value = base + 0'),
    'dedent': ('        return 11', '    return 11'),
    'label': ('    label = "ready now"', '    label = "ready  now"'),
    'numeric': ('    return 3', '    return 4'),
}
CASES = {**{name: (name,) for name in EDITS}, 'mixed': ('dedent', 'numeric')}
VIEWS = {'default': (), '-b': ('-b',), '-w': ('-w',)}
DIFF = ('--no-color', '--no-ext-diff', '--no-textconv', '--no-renames',
        '--diff-algorithm=myers', '--no-indent-heuristic', '--unified=0',
        '--inter-hunk-context=0', '--no-relative')
ENV = {**{k: os.environ[k] for k in ('PATH', 'SYSTEMROOT') if k in os.environ},
       'LC_ALL': 'C', 'GIT_CONFIG_NOSYSTEM': '1', 'GIT_ATTR_NOSYSTEM': '1',
       'GIT_CONFIG_GLOBAL': os.devnull}


def git(repo, *args):
    return subprocess.check_output(
        ['git', '-c', f'core.attributesFile={os.devnull}', '-c', 'core.autocrlf=false',
         '-c', 'core.fileMode=false', '-c', 'gc.auto=0', *args],
        cwd=repo, env=ENV, text=True, encoding='ascii', timeout=10)


def apply(seeds):
    lines = BASE.split('\n')
    for name in seeds:
        old, new = EDITS[name]
        if lines.count(old) != 1:
            raise ValueError(f'Fixture edit must match exactly one full line: {name}')
        lines[lines.index(old)] = new
    return '\n'.join(lines)


def outputs(source):
    scope = {}
    exec(compile(source, PATH, 'exec'), scope)  # Only constant, local fixture source.
    return [scope['report'](True), scope['report'](False)]


def inspect_patch(patch, seeds):
    added, deleted, hunks = [], [], 0
    for line in patch.split('\n'):
        if line.startswith('@@ '):
            hunks += 1
        elif hunks and line.startswith('+'):
            added.append(line[1:])
        elif hunks and line.startswith('-'):
            deleted.append(line[1:])
    visible = []
    for seed in seeds:
        old, new = EDITS[seed]
        if (old in deleted) != (new in added):
            raise RuntimeError(f'Only one side of edit visible: {seed}')
        if old in deleted and new in added:
            visible.append(seed)
    if len(visible) != len(added) or len(visible) != len(deleted):
        raise RuntimeError('Unexpected patch lines outside fixture edits')
    return hunks, added, deleted, visible


def run(repo):
    gv = git(repo, '--version').strip()
    pv = platform.python_version()
    if (gv, platform.python_implementation(), pv) != ('git version 2.43.0', 'CPython', '3.12.3'):
        raise SystemExit(f'Expected Git 2.43.0 and CPython 3.12.3; found {gv} and {platform.python_implementation()} {pv}')
    git(repo, 'init', '-q', '--template=', '--object-format=sha1')
    path = repo / PATH
    path.write_bytes(BASE.encode('ascii'))
    git(repo, 'add', '--', PATH)
    if git(repo, 'show', f':{PATH}') != BASE:
        raise RuntimeError('Staged baseline differs from expected LF source')
    before = outputs(BASE)
    rows = []
    for case, seeds in CASES.items():
        source = apply(seeds)
        path.write_bytes(source.encode('ascii'))
        after = outputs(path.read_bytes())
        for view, flags in VIEWS.items():
            patch = git(repo, 'diff', *DIFF, *flags, '--', PATH)
            hunks, added, deleted, visible = inspect_patch(patch, seeds)
            rows.append(dict(
                case=case, view=view, git_version='2.43.0', python_version=pv, path=PATH,
                hunks=hunks, added_lines=len(added), deleted_lines=len(deleted),
                changed_lines=len(added) + len(deleted), seeded_edits=json.dumps(seeds),
                visible_seeds=json.dumps(visible), before_true=json.dumps(before[0]),
                after_true=json.dumps(after[0]), before_false=json.dumps(before[1]),
                after_false=json.dumps(after[1]),
                label_equal_true=str(before[0][1] == after[0][1]).lower(),
                label_equal_false=str(before[1][1] == after[1][1]).lower(),
                patch_json=json.dumps(patch),
            ))
    return rows


if __name__ == '__main__':
    with tempfile.TemporaryDirectory(prefix='git-whitespace-') as folder:
        repo = Path(folder)
        rows = run(repo)
        used = sum(p.lstat().st_blocks * 512 for p in (repo, *repo.rglob('*')))
        print(f'Allocated fixture bytes at exit, including .git: {used}', file=sys.stderr)
    writer = csv.DictWriter(sys.stdout, list(rows[0]), lineterminator='\n')
    writer.writeheader()
    writer.writerows(rows)
