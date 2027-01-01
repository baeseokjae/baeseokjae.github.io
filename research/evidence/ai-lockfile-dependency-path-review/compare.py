"""Compare semantic package records and production paths in flat npm lockfile v3 pairs.

Read-only, offline teaching script. Unsupported input means full review, not zero findings.
"""
import argparse
import json
from pathlib import Path
import re
import sys


LOC = re.compile(r'node_modules/((?:@[a-z0-9._-]+/)?[a-z0-9._-]+)\Z')
SPECIAL = {'workspaces', 'peer', 'peerDependencies', 'peerDependenciesMeta', 'optional',
           'optionalDependencies', 'devOptional', 'link', 'inBundle', 'bundled', 'bundleDependencies',
           'bundledDependencies', 'os', 'cpu', 'libc', 'overrides'}
ROOT_FIELDS = {'name', 'version', 'private', 'license', 'dependencies', 'devDependencies'}
PACKAGE_FIELDS = {'name', 'version', 'resolved', 'integrity', 'license', 'dependencies', 'dev',
                  'engines', 'bin', 'funding', 'hasInstallScript', 'hasShrinkwrap'}


def no_duplicates(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError(f'duplicate JSON key {key!r}')
        result[key] = value
    return result


def lock(path):
    with path.open(encoding='utf-8') as file:
        value = json.load(file, object_pairs_hook=no_duplicates)
    if not isinstance(value, dict) or value.get('lockfileVersion') != 3 or set(value) - {
            'name', 'version', 'lockfileVersion', 'requires', 'packages'}:
        raise ValueError('expected a plain npm lockfile v3')
    records = value.get('packages')
    if not isinstance(records, dict) or '' not in records:
        raise ValueError('missing packages root record')
    for loc, rec in records.items():
        match = LOC.fullmatch(loc) if loc else None
        if loc and not match:
            raise ValueError(f'non-flat or unsupported location {loc}')
        if not isinstance(rec, dict):
            raise ValueError(f'invalid record {loc or "root"}')
        if flagged := (SPECIAL & rec.keys()):
            raise ValueError(f'{loc or "root"}: unsupported {", ".join(sorted(flagged))}')
        if set(rec) - (PACKAGE_FIELDS if loc else ROOT_FIELDS) or rec.get('hasShrinkwrap'):
            raise ValueError(f'{loc or "root"}: unsupported fields or shrinkwrap')
        if loc and rec.get('name', match[1]) != match[1]:
            raise ValueError(f'{loc}: aliased package')
        for field in ('dependencies', 'devDependencies'):
            if field not in rec:
                continue
            mapping = rec[field]
            if not isinstance(mapping, dict) or any(
                    'node_modules/' + name not in records or not isinstance(spec, str) or spec.startswith('npm:')
                    for name, spec in mapping.items()):
                raise ValueError(f'{loc or "root"}: unresolved or unsupported {field}')
    if records[''].get('dependencies', {}).keys() & records[''].get('devDependencies', {}).keys():
        raise ValueError('overlapping root production/dev declarations')
    return records


def paths(records):
    result = set()
    stack = [('',)]
    while stack:
        if len(result) > 10_000:
            raise ValueError('path cap exceeded')
        path = stack.pop()
        for name in records[path[-1]].get('dependencies', {}):
            loc = 'node_modules/' + name
            if loc in path:
                raise ValueError('cycle in production path')
            if records[loc].get('dev'):
                raise ValueError(f'{loc}: production edge reaches dev-only record')
            found = path + (loc,)
            result.add(found)
            stack.append(found)
    return result


def compare(before, after):
    old, new = lock(before), lock(after)
    old_paths, new_paths = paths(old), paths(new)
    changed = {loc for loc in old.keys() | new.keys() if old.get(loc) != new.get(loc)}
    added, removed = new_paths - old_paths, old_paths - new_paths
    same_route_changed_record = {path for path in old_paths & new_paths if path[-1] in changed}
    affected = added | removed | same_route_changed_record
    # Root is a shared manifest check in either strategy; a record is counted once per pair.
    queued = {path[-1] for path in affected} | (changed & {''})

    def summary(queue):
        return {'candidate_records': sorted(queue), 'record_count': len(queue),
                'missed_paths': sorted(path for path in affected if path[-1] not in queue)}

    return {'root_record_key': '', 'before_paths': sorted(old_paths), 'after_paths': sorted(new_paths),
            'added_paths': sorted(added), 'removed_paths': sorted(removed),
            'same_path_changed_endpoint': sorted(same_route_changed_record),
            'changed_record_review': summary(changed), 'production_path_review': summary(queued)}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('before', type=Path)
    parser.add_argument('after', type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(compare(args.before, args.after), indent=2))
    except (OSError, ValueError) as exc:
        print(f'Full review required: {exc}', file=sys.stderr)
        sys.exit(2)
