"""Reproduce the static selection/HTTP download/reconciliation demonstration."""
import argparse
import collections
import datetime as dt
import functools
import http.server
import json
import platform
from html.parser import HTMLParser
from pathlib import Path
import threading
from urllib.request import ProxyHandler, build_opener

from reconcile import reconcile

ROOT = Path(__file__).resolve().parent
CASES = {
    'shuffled': ('shuffled', True, 4, True, 'match', [], []),
    'visible-only': ('visible-only', True, 2, False, 'mismatch', ['0017', '0024'], []),
    'duplicate': ('duplicate', True, 4, True, 'mismatch', ['0108'], ['0102']),
    'wrong-filter': ('wrong-filter', True, 4, True, 'mismatch', ['0017', '0108'], ['0092', '17']),
    'missing-manifest': ('shuffled', False, 4, None, 'unknown', None, None),
    'malformed': ('malformed', True, None, None, 'invalid_csv', None, None),
}


def utc_now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z')


class SelectionHTML(HTMLParser):
    def __init__(self):
        super().__init__()
        self.page = None
        self.selected = {}
        self.links = {}

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'section' and attrs.get('id') in ('page1', 'page2'):
            self.page = attrs['id']
            self.selected[self.page] = []
        if self.page and tag == 'input' and attrs.get('type') == 'checkbox' and 'checked' in attrs:
            self.selected[self.page].append(attrs['value'])
        if tag == 'a' and 'download' in attrs:
            self.links[attrs['id']] = attrs['href']

    def handle_endtag(self, tag):
        if tag == 'section':
            self.page = None


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *_):
        pass


def run(out):
    started_at = utc_now()
    out.mkdir(parents=True, exist_ok=False)
    handler = functools.partial(QuietHandler, directory=str(ROOT))
    with http.server.ThreadingHTTPServer(('127.0.0.1', 0), handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            opener = build_opener(ProxyHandler({}))
            base = f'http://127.0.0.1:{server.server_port}/'
            with opener.open(base + 'selection.html', timeout=3) as response:
                dom = SelectionHTML()
                dom.feed(response.read().decode('utf-8'))
            assert dom.selected == {'page1': ['0017', '0024'], 'page2': ['0102', '0108']}
            ids = [record_id for page in ('page1', 'page2') for record_id in dom.selected[page]]
            assert len(ids) == len(set(ids))
            manifest = out / 'expected-ids.json'
            manifest.write_text(json.dumps(ids, indent=2) + '\n', encoding='utf-8')
            # The manifest file is closed before any fetch of an export body.
            results = []
            completed_at = None
            for case, (asset, has_manifest, rows, count_match, status, missing, extra) in CASES.items():
                with opener.open(base + dom.links[asset], timeout=3) as response:
                    body = response.read(4096)
                    http_status = response.status
                    complete = http_status == 200 and len(body) == int(response.headers['Content-Length'])
                completed_at = utc_now()
                download = out / f'{case}.csv'
                download.write_bytes(body)
                observed = reconcile(download, manifest if has_manifest else out / 'not-present.json')
                assert complete, case
                assert (observed['rows'], observed['count_match'], observed['status'], observed['missing'], observed['extra']) == (rows, count_match, status, missing, extra), (case, observed)
                if case == 'shuffled':
                    assert observed['actual_ids'] == ['0108', '0017', '0102', '0024']
                results.append({'case': case, 'asset': dom.links[asset], 'http_status': http_status,
                                'download_complete': complete, 'bytes': len(body), **observed})
        finally:
            server.shutdown()
            thread.join()
    data = {'started_at': started_at, 'last_download_completed_at': completed_at,
            'python': platform.python_version(), 'platform': f'{platform.system()} {platform.machine()}',
            'driver': 'Python stdlib HTTP client and static HTML parser; no browser or model execution',
            'trials': len(results), 'expected_ids_by_page': dom.selected, 'expected_ids': ids,
            'download_requests_after_manifest_write': len(results),
            'results': results,
            'status_counts': dict(collections.Counter(row['status'] for row in results))}
    (out / 'results.json').write_text(json.dumps(data, indent=2) + '\n', encoding='utf-8')
    for row in results:
        print(f"{row['case']:18} download={row['download_complete']} rows={row['rows']} "
              f"count_match={row['count_match']} {row['status']} missing={row['missing']} extra={row['extra']}")


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('scratch', type=Path, help='new output directory, under the assigned TMPDIR')
    run(parser.parse_args().scratch)
