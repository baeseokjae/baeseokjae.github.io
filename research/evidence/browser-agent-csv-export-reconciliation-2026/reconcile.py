"""Check exact record-ID membership for this fixture's CSV schema."""
import argparse
from collections import Counter
import csv
import json
from pathlib import Path


def read_ids(path):
    with path.open(encoding='utf-8', newline='') as f:
        reader = csv.reader(f, strict=True)
        header = next(reader, [])
        if header.count('record_id') != 1:
            raise ValueError('expected exactly one record_id column')
        i = header.index('record_id')
        ids = []
        for row in reader:
            if len(row) != len(header) or not row[i].strip():
                raise ValueError(f'wrong width or blank ID near physical line {reader.line_num}')
            ids.append(row[i])  # no numeric conversion, trimming, or case-folding
        return ids


def reconcile(csv_path, manifest_path):
    result = dict(rows=None, actual_ids=None, count_match=None, status='unknown', missing=None,
                  extra=None, reason=None)
    try:
        actual_ids = read_ids(csv_path)
    except (OSError, UnicodeError, csv.Error, ValueError) as e:
        return dict(result, status='invalid_csv', reason=str(e))
    result.update(rows=len(actual_ids), actual_ids=actual_ids)
    try:
        expected_ids = json.loads(manifest_path.read_text(encoding='utf-8'))
        if (not isinstance(expected_ids, list)
                or any(not isinstance(i, str) or not i.strip() for i in expected_ids)
                or len(set(expected_ids)) != len(expected_ids)):
            raise ValueError('manifest must list unique, nonblank string IDs')
    except FileNotFoundError:
        return dict(result, reason='expected manifest is absent')
    except (OSError, UnicodeError, ValueError) as e:
        return dict(result, reason=f'expected manifest is invalid or unreadable: {e}')
    expected, actual = Counter(expected_ids), Counter(actual_ids)
    missing = sorted((expected - actual).elements())
    extra = sorted((actual - expected).elements())
    return dict(result, count_match=len(expected_ids) == len(actual_ids),
                status='mismatch' if missing or extra else 'match', missing=missing, extra=extra)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('csv_path', type=Path)
    parser.add_argument('manifest_path', type=Path)
    result = reconcile(**vars(parser.parse_args()))
    print(json.dumps(result, indent=2))
    raise SystemExit({'match': 0, 'mismatch': 1, 'unknown': 2, 'invalid_csv': 3}[result['status']])
