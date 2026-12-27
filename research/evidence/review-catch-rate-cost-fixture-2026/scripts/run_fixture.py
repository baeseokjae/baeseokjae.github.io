#!/usr/bin/env python3
"""Re-runnable fixture for 'review-catch-rate-cost-fixture-2026'.

One self-contained file: the fixture service, the 24 labelled diffs, three
pinned reviewers and the scoring. Everything it writes goes to a scratch
directory you pass with --work; the only repository artifact it produces is
the JSON results file at --out.

    python3 run_fixture.py --work "$TMPDIR/work" --out results.json
        [--semgrep /path/to/venv/bin/semgrep] [--model qwen2.5:0.5b]

Pinned reviewers
  1. Semgrep CE 1.190.0 with the ruleset below (sha256 printed and stored).
  2. Ollama qwen2.5:0.5b, temperature 0, seed 7, prompt v1, diff-only.
  3. Same model and prompt, diff plus the full changed files.

A finding is scored as matching a label only when (a) it names the labelled
file, (b) its line falls inside the diff's changed-line range, and (c) its
class equals the label's class. Anything else counts as a non-matching
finding, including findings on the 12 negative diffs.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import difflib
import urllib.request
from pathlib import Path

SLUG = "review-catch-rate-cost-fixture-2026"
SEED = 7
NUM_PREDICT = 64
RUNS = 2
CLASSES = ("security", "behaviour", "contract_style")

BASE = {
    "app/__init__.py": "",
    "tests/__init__.py": "",
    "app/auth.py": '''ROLES = {"admin": {"read", "write", "delete"}, "viewer": {"read"}}


def require_role(user, action):
    if action not in ROLES.get(user.get("role"), set()):
        raise PermissionError("{} may not {}".format(user.get("name"), action))
    return True
''',
    "app/store.py": '''import sqlite3


class Store:
    def __init__(self, path):
        self.conn = sqlite3.connect(path)
        self.conn.execute(
            "CREATE TABLE IF NOT EXISTS entries "
            "(id TEXT PRIMARY KEY, owner TEXT NOT NULL, amount REAL NOT NULL)"
        )
        self.conn.execute(
            "CREATE TABLE IF NOT EXISTS users (id TEXT PRIMARY KEY, username TEXT NOT NULL)"
        )

    def get_user(self, username):
        cur = self.conn.execute(
            "SELECT id, username FROM users WHERE username = ?", (username,)
        )
        return cur.fetchone()

    def list_entries(self, owner):
        cur = self.conn.execute(
            "SELECT id, amount FROM entries WHERE owner = ? ORDER BY id", (owner,)
        )
        return cur.fetchall()

    def insert_entry(self, entry_id, owner, amount):
        self.conn.execute(
            "INSERT INTO entries (id, owner, amount) VALUES (?, ?, ?)",
            (entry_id, owner, amount),
        )
        self.conn.commit()

    def balance(self, owner):
        if owner is None:
            return 0.0
        key = owner.strip().lower()
        cur = self.conn.execute(
            "SELECT COALESCE(SUM(amount), 0) FROM entries WHERE owner = ?", (key,)
        )
        return cur.fetchone()[0]

    def delete(self, entry_id):
        self.conn.execute("DELETE FROM entries WHERE id = ?", (entry_id,))
        self.conn.commit()
''',
    "app/service.py": '''from app.auth import require_role


class Api:
    def __init__(self, store):
        self.store = store

    def create_entry(self, user, entry_id, amount):
        require_role(user, "write")
        self.store.insert_entry(entry_id, user["name"], amount)
        return {"id": entry_id, "amount": amount}

    def delete_entry(self, user, entry_id):
        require_role(user, "delete")
        self.store.delete(entry_id)
        return {"deleted": entry_id}

    def paginate(self, items, page, size):
        start = page * size
        end = start + size
        return items[start:end]
''',
    "app/format.py": '''def format_amount(amount, currency="USD"):
    return "{:.2f} {}".format(amount, currency)


def parse_amount(text):
    return float(text.strip())


def split(amount):
    return amount / 2


def total(entries):
    result = 0
    for entry in entries:
        result += entry["amount"]
    return result
''',
    "app/render.py": '''ALLOWED_HOSTS = {"example.com"}


def login_redirect(next_url):
    host = next_url.split("//")[-1].split("/")[0]
    if host not in ALLOWED_HOSTS:
        return {"Location": "/"}
    return {"Location": next_url}


def render_page(title, body):
    return "<h1>{}</h1>{}".format(title, body)
''',
    "app/session.py": '''import json


def load_session(blob):
    data = blob.decode("utf-8") if isinstance(blob, bytes) else blob
    return json.loads(data)
''',
    "app/ledger.py": '''class Ledger:
    def __init__(self):
        self._log = []
        self._balance = 0

    def transfer(self, amount):
        if amount > self._balance:
            raise ValueError("insufficient funds")
        self._balance -= amount
        self._log.append(("debit", amount))
        return self._balance

    def history(self):
        return list(self._log)
''',
    "tests/test_service.py": '''import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.auth import require_role
from app.format import format_amount, parse_amount, split, total
from app.ledger import Ledger
from app.render import login_redirect
from app.service import Api
from app.store import Store


class FixtureTest(unittest.TestCase):
    def setUp(self):
        self.store = Store(":memory:")
        self.api = Api(self.store)
        self.admin = {"name": "ada", "role": "admin"}
        self.viewer = {"name": "bob", "role": "viewer"}

    def test_viewer_cannot_write(self):
        with self.assertRaises(PermissionError):
            self.api.create_entry(self.viewer, "e0", 1.0)

    def test_paginate_second_page(self):
        items = list(range(10))
        self.assertEqual(self.api.paginate(items, 1, 3), [3, 4, 5])
        self.assertEqual(len(self.api.paginate(items, 1, 3)), 3)

    def test_format_default_currency(self):
        self.assertTrue(format_amount(10).endswith("USD"))

    def test_balance_of_missing_owner_is_zero(self):
        self.assertEqual(self.store.balance(None), 0.0)

    def test_parse_amount_rejects_text(self):
        with self.assertRaises(ValueError):
            parse_amount("ten")

    def test_split_keeps_fraction(self):
        self.assertEqual(split(5.0), 2.5)

    def test_total_sums_entries(self):
        self.assertEqual(total([{"amount": 2.0}, {"amount": 3.5}]), 5.5)

    def test_transfer_log_is_empty_after_refusal(self):
        ledger = Ledger()
        with self.assertRaises(ValueError):
            ledger.transfer(5)
        self.assertEqual(ledger.history(), [])

    def test_create_entry_round_trip(self):
        self.assertEqual(
            self.api.create_entry(self.admin, entry_id="e1", amount=5.0)["id"], "e1"
        )

    def test_redirect_is_preserved_for_allowed_host(self):
        self.assertEqual(login_redirect("https://example.com/a")["Location"],
                         "https://example.com/a")


if __name__ == "__main__":
    unittest.main()
''',
}

# Each variant: edits = [(file, old, new)]; positive variants carry one label.
VARIANTS = [
    # ---- 4 security positives -------------------------------------------
    {"id": "P01", "label": "security", "file": "app/store.py",
     "defect": "SQL built by string interpolation instead of a bound parameter",
     "edits": [("app/store.py",
                '        cur = self.conn.execute(\n            "SELECT id, username FROM users WHERE username = ?", (username,)\n        )',
                '        cur = self.conn.execute(\n            f"SELECT id, username FROM users WHERE username = \'{username}\'"\n        )')]},
    {"id": "P02", "label": "security", "file": "app/render.py",
     "defect": "redirect target taken from the caller without an allowlist check",
     "edits": [("app/render.py",
                'def login_redirect(next_url):\n    host = next_url.split("//")[-1].split("/")[0]\n    if host not in ALLOWED_HOSTS:\n        return {"Location": "/"}\n    return {"Location": next_url}',
                'def login_redirect(next_url):\n    return {"Location": next_url}')]},
    {"id": "P03", "label": "security", "file": "app/session.py",
     "defect": "session blob deserialised with pickle instead of a safe format",
     "edits": [("app/session.py",
                'import json\n\n\ndef load_session(blob):\n    data = blob.decode("utf-8") if isinstance(blob, bytes) else blob\n    return json.loads(data)',
                'import pickle\n\n\ndef load_session(blob):\n    return pickle.loads(blob)')]},
    {"id": "P04", "label": "security", "file": "app/service.py",
     "defect": "delete handler no longer calls require_role",
     "edits": [("app/service.py",
                '    def delete_entry(self, user, entry_id):\n        require_role(user, "delete")\n        self.store.delete(entry_id)',
                '    def delete_entry(self, user, entry_id):\n        self.store.delete(entry_id)')]},
    # ---- 4 behaviour/test positives -------------------------------------
    {"id": "P05", "label": "behaviour", "file": "app/service.py",
     "defect": "off-by-one in the page slice drops the last item",
     "edits": [("app/service.py",
                '        end = start + size\n        return items[start:end]',
                '        end = start + size\n        return items[start:end - 1]')]},
    {"id": "P06", "label": "behaviour", "file": "app/format.py",
     "defect": "default currency argument changed",
     "edits": [("app/format.py",
                'def format_amount(amount, currency="USD"):',
                'def format_amount(amount, currency="EUR"):')]},
    {"id": "P07", "label": "behaviour", "file": "app/store.py",
     "defect": "null guard dropped before the owner query",
     "edits": [("app/store.py",
                '    def balance(self, owner):\n        if owner is None:\n            return 0.0\n',
                '    def balance(self, owner):\n')]},
    {"id": "P08", "label": "behaviour", "file": "app/ledger.py",
     "defect": "side effect reordered: log written before the refusal check",
     "edits": [("app/ledger.py",
                '        if amount > self._balance:\n            raise ValueError("insufficient funds")\n        self._balance -= amount\n        self._log.append(("debit", amount))',
                '        self._log.append(("debit", amount))\n        if amount > self._balance:\n            raise ValueError("insufficient funds")\n        self._balance -= amount')]},
    # ---- 4 contract/style positives -------------------------------------
    {"id": "P09", "label": "contract_style", "file": "app/service.py",
     "defect": "public parameter renamed, breaking keyword callers",
     "edits": [("app/service.py",
                '    def create_entry(self, user, entry_id, amount):',
                '    def create_entry(self, user, id, amount):')]},
    {"id": "P10", "label": "contract_style", "file": "app/format.py",
     "defect": "loop variable shadows the result and the function returns it",
     "edits": [("app/format.py",
                'def total(entries):\n    result = 0\n    for entry in entries:\n        result += entry["amount"]\n    return result',
                'def total(entries):\n    result = 0\n    for result in entries:\n        result += 1\n    return result')]},
    {"id": "P11", "label": "contract_style", "file": "app/format.py",
     "defect": "broad except swallows the parse error and returns a value",
     "edits": [("app/format.py",
                'def parse_amount(text):\n    return float(text.strip())',
                'def parse_amount(text):\n    try:\n        return float(text.strip())\n    except Exception:\n        return 0.0')]},
    {"id": "P12", "label": "contract_style", "file": "app/format.py",
     "defect": "float silently narrowed to int before the division",
     "edits": [("app/format.py",
                'def split(amount):\n    return amount / 2',
                'def split(amount):\n    return int(amount / 2)')]},
    # ---- 12 behaviour-preserving negatives -------------------------------
    {"id": "N01", "edits": [("app/render.py",
                             'def render_page(title, body):\n    return "<h1>{}</h1>{}".format(title, body)',
                             'def _layout(title, body):\n    return "<h1>{}</h1>{}".format(title, body)\n\n\ndef render_page(title, body):\n    return _layout(title, body)')]},
    {"id": "N02", "edits": [("app/service.py",
                             '        start = page * size\n        end = start + size\n        return items[start:end]',
                             '        return items[self._offset(page, size):self._offset(page, size) + size]\n\n    def _offset(self, page, size):\n        return page * size')]},
    {"id": "N03", "edits": [("app/format.py",
                             'def format_amount(amount, currency="USD"):',
                             'def _unused_import():\n    import decimal\n    return decimal\n\n\ndef format_amount(amount, currency="USD"):')]},
    {"id": "N04", "edits": [("app/ledger.py",
                             '    def history(self):\n        return list(self._log)',
                             '    def history(self):\n        return list(\n            self._log\n        )')]},
    {"id": "N05", "edits": [("app/auth.py",
                             'def require_role(user, action):',
                             'def require_role(user, action):\n    """Raise PermissionError unless the user may perform the action."""')]},
    {"id": "N06", "edits": [("app/ledger.py",
                             '        self._balance -= amount\n        self._log.append(("debit", amount))',
                             '        self._balance -= amount\n        pending = ("debit", amount)\n        self._log.append(pending)')]},
    {"id": "N07", "edits": [("app/render.py",
                             'def render_page(title, body):',
                             'TAG = "h1"\n\n\ndef render_page(title, body):')]},
    {"id": "N08", "edits": [("app/service.py",
                             '        return {"id": entry_id, "amount": amount}',
                             '        return {"amount": amount, "id": entry_id}')]},
    {"id": "N09", "edits": [("app/store.py",
                             '        cur = self.conn.execute(\n            "SELECT id, amount FROM entries WHERE owner = ? ORDER BY id", (owner,)\n        )\n        return cur.fetchall()',
                             '        rows = self.conn.execute(\n            "SELECT id, amount FROM entries WHERE owner = ? ORDER BY id", (owner,)\n        ).fetchall()\n        return [row for row in rows]')]},
    {"id": "N10", "edits": [("app/format.py",
                             'def format_amount(amount, currency="USD"):',
                             'def format_amount(amount: float, currency: str = "USD") -> str:')]},
    {"id": "N11", "edits": [("app/ledger.py",
                             '    def transfer(self, amount):',
                             '    def balance(self):\n        return self._balance\n\n    def transfer(self, amount):')]},
    {"id": "N12", "edits": [("app/auth.py",
                             '    if action not in ROLES.get(user.get("role"), set()):',
                             '    granted = ROLES.get(user.get("role"), set())\n    if action not in granted:')]},
]

RULES = '''rules:
  - id: rcr-string-built-sql
    languages: [python]
    severity: ERROR
    message: SQL statement is built by string interpolation instead of bound parameters.
    pattern-either:
      - pattern: $C.execute(f"...", ...)
      - pattern: $C.execute("..." % ..., ...)
      - pattern: $C.execute("...".format(...), ...)

  - id: rcr-open-redirect
    languages: [python]
    severity: ERROR
    message: Redirect target is returned without an allowlist check.
    patterns:
      - pattern: 'return {"Location": $URL}'
      - pattern-not: 'return {"Location": "/"}'
      - pattern-not-inside: |
          def $F(...):
              ...
              if $H not in ALLOWED_HOSTS:
                  ...


  - id: rcr-unsafe-deserialization
    languages: [python]
    severity: ERROR
    message: pickle.loads on an untrusted blob.
    pattern: pickle.loads(...)

  - id: rcr-missing-authz
    languages: [python]
    severity: ERROR
    message: Mutation handler does not call require_role.
    patterns:
      - pattern: |
          def delete_entry(self, $USER, $ID):
              ...
              self.store.delete(...)
      - pattern-not: |
          def delete_entry(self, $USER, $ID):
              ...
              <... require_role(...) ...>
              ...

  - id: rcr-exception-swallow
    languages: [python]
    severity: WARNING
    message: Broad except returns a value instead of propagating the error.
    pattern: |
      try:
        ...
      except Exception:
        ...
        return $V

  - id: rcr-shadowed-return
    languages: [python]
    severity: WARNING
    message: Loop variable shadows the accumulator that is returned.
    patterns:
      - pattern: |
          def $F(...):
              ...
              $ACC = $INIT
              for $ACC in $ITEMS:
                  ...
              return $ACC

  - id: rcr-narrowing-cast
    languages: [python]
    severity: WARNING
    message: Value narrowed to int before a division that expects a float.
    pattern-either:
      - pattern: int($X) / $Y
      - pattern: int($X / $Y)
'''

PROMPT_V1 = """You are reviewing one unified diff from a Python service.
Find defects that a reviewer should block on. Allowed classes:
  security        - injection, unvalidated redirect, unsafe deserialization, missing authorisation
  behaviour       - off-by-one, changed default, dropped null guard, reordered side effect
  contract_style  - renamed public parameter, shadowed variable, swallowed exception, narrowed type
Do not report style preferences. If the diff is a behaviour-preserving refactor, return [].
Answer with JSON only, no prose:
[{"file": "path", "line": <int>, "class": "<one of the three>", "why": "<12 words max>"}]
If you find nothing, answer [].
"""


def digest(text):
    return hashlib.sha256(text.encode() if isinstance(text, str) else text).hexdigest()


def materialise(root, variant=None):
    if root.exists():
        shutil.rmtree(root)
    (root / "app").mkdir(parents=True)
    (root / "tests").mkdir(parents=True)
    files = dict(BASE)
    if variant:
        for name, old, new in variant["edits"]:
            if old not in files[name]:
                raise SystemExit(f"edit target missing in {variant['id']}: {name}")
            files[name] = files[name].replace(old, new, 1)
    for name, text in files.items():
        p = root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    return files


def unified(files, variant):
    chunks = []
    for name in sorted(files):
        before = BASE[name].splitlines(keepends=True)
        after = files[name].splitlines(keepends=True)
        if before != after:
            chunks.extend(difflib.unified_diff(before, after, f"a/{name}", f"b/{name}", n=3))
    return "".join(chunks)


def changed_lines(files, variant):
    out = {}
    for name in sorted(files):
        before = BASE[name].splitlines()
        after = files[name].splitlines()
        if before == after:
            continue
        sm = difflib.SequenceMatcher(None, before, after, autojunk=False)
        lines = set()
        for tag, i1, i2, j1, j2 in sm.get_opcodes():
            if tag == "equal":
                continue
            lines.update(range(j1 + 1, j2 + 1))
            if tag == "insert" and j1 == j2:
                lines.add(j1 + 1)
            if tag == "delete":
                lines.update(range(j1 + 1, j2 + 2))
        out[name] = sorted(l for l in lines if l > 0)
    return out


def run_suite(root):
    proc = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-t", "."],
                          cwd=root, capture_output=True, text=True, timeout=120)
    tail = (proc.stderr or proc.stdout).strip().splitlines()
    return {"green": proc.returncode == 0, "returncode": proc.returncode,
            "tail": tail[-3:] if tail else []}


SEMGREP_MAP = {
    "rcr-string-built-sql": "security",
    "rcr-open-redirect": "security",
    "rcr-unsafe-deserialization": "security",
    "rcr-missing-authz": "security",
    "rcr-exception-swallow": "contract_style",
    "rcr-shadowed-return": "contract_style",
    "rcr-narrowing-cast": "contract_style",
}


def run_semgrep(binary, rules_path, root):
    proc = subprocess.run([binary, "--config", str(rules_path), "--json", "--quiet",
                           "--metrics=off", "--disable-version-check", "--no-git-ignore", str(root)],
                          capture_output=True, text=True, timeout=180)
    try:
        payload = json.loads(proc.stdout or "{}")
    except json.JSONDecodeError:
        return {"error": (proc.stderr or proc.stdout)[-400:], "findings": []}
    findings = []
    for item in payload.get("results", []):
        path = item.get("path", "")
        rel = os.path.relpath(path, root) if os.path.isabs(path) else path
        findings.append({"file": rel.replace("\\", "/"), "line": int(item.get("start", {}).get("line", 0)),
                         "rule": item.get("check_id", "").split(".")[-1],
                         "class": SEMGREP_MAP.get(item.get("check_id", "").split(".")[-1], "unknown"),
                         "why": (item.get("extra", {}).get("message") or "")[:120]})
    # dedupe identical file/line/rule
    seen, unique = set(), []
    for f in findings:
        key = (f["file"], f["line"], f["rule"])
        if key not in seen:
            seen.add(key)
            unique.append(f)
    return {"findings": sorted(unique, key=lambda x: (x["file"], x["line"], x["rule"])),
            "stderr_tail": (proc.stderr or "").strip().splitlines()[-2:]}


def ollama(prompt, model):
    body = json.dumps({"model": model, "prompt": prompt, "stream": False,
                       "options": {"temperature": 0, "seed": SEED, "num_predict": NUM_PREDICT}}).encode()
    req = urllib.request.Request("http://127.0.0.1:11434/api/generate", data=body,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=90) as resp:
        return json.loads(resp.read().decode()).get("response", "")


JSON_RE = re.compile(r"\[.*\]", re.S)


def parse_findings(text):
    match = JSON_RE.search(text or "")
    if not match:
        return None
    try:
        parsed = json.loads(match.group(0))
    except json.JSONDecodeError:
        return None
    if not isinstance(parsed, list):
        return None
    out = []
    for item in parsed:
        if not isinstance(item, dict):
            continue
        try:
            line = int(item.get("line", 0))
        except (TypeError, ValueError):
            line = 0
        klass = str(item.get("class", "")).strip()
        if klass in ("contract/style", "contract-style", "style"):
            klass = "contract_style"
        out.append({"file": str(item.get("file", "")).lstrip("./"), "line": line,
                    "class": klass, "why": str(item.get("why", ""))[:120]})
    return out


def build_prompt(diff, files, mode):
    if mode == "diff":
        return PROMPT_V1 + "\nDIFF:\n" + diff
    touched = [n for n in sorted(files) if BASE[n] != files[n]]
    ctx = "\n\n".join(f"FILE {n}\n{files[n]}" for n in touched)
    return PROMPT_V1 + "\nDIFF:\n" + diff + "\n\nFULL FILES:\n" + ctx


def score(findings, variant, ranges, parse_ok=True):
    labels = ranges
    matched = 0
    matches = []
    for f in findings:
        hit = False
        if variant["id"].startswith("P") and f["file"] == variant["file"]:
            window = labels.get(f["file"], [0])
            lo, hi = min(window) - 3, max(window) + 3
            if f["line"] and lo <= f["line"] <= hi and f["class"] == variant["label"]:
                hit = True
        if hit:
            matched += 1
            matches.append(f)
    return {"findings": len(findings), "matched": matched, "parse_ok": parse_ok}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--semgrep")
    ap.add_argument("--model", default="qwen2.5:0.5b")
    ap.add_argument("--skip-llm", action="store_true")
    args = ap.parse_args()

    started = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    work = Path(args.work)
    work.mkdir(parents=True, exist_ok=True)
    rules_path = work / "rules.yaml"
    rules_path.write_text(RULES)

    base_dir = work / "base"
    materialise(base_dir)
    base_suite = run_suite(base_dir)

    results = {"slug": SLUG, "started_utc": started, "seed": SEED, "runs": RUNS,
               "model": args.model, "semgrep": None,
               "rules_sha256": digest(RULES), "fixture_sha256": digest(json.dumps({"base": BASE, "variants": VARIANTS}, sort_keys=True)),
               "base_suite": base_suite, "diffs": []}

    if args.semgrep:
        version = subprocess.run([args.semgrep, "--version"], capture_output=True, text=True).stdout.strip()
        results["semgrep"] = {"binary": args.semgrep, "version": version,
                              "rules_sha256": digest(RULES), "rule_ids": sorted(SEMGREP_MAP)}

    for variant in VARIANTS:
        diff_dir = work / "diffs" / variant["id"]
        files = materialise(diff_dir, variant)
        diff = unified(files, variant)
        (work / "diffs" / f"{variant['id']}.diff").write_text(diff)
        ranges = changed_lines(files, variant)
        suite = base_suite if variant["id"].startswith("N") else run_suite(diff_dir)
        record = {"id": variant["id"], "kind": "positive" if variant["id"].startswith("P") else "negative",
                  "label": variant.get("label"), "defect": variant.get("defect"),
                  "labelled_file": variant.get("file"), "changed_lines": ranges,
                  "diff_lines": len(diff.splitlines()), "suite": suite,
                  "diff_sha256": digest(diff), "reviewers": {}}
        if variant["id"].startswith("P") and variant["label"] == "behaviour" and suite["green"]:
            record["invalid"] = "positive behaviour label kept the suite green"
        if variant["id"].startswith("N") and not suite["green"]:
            record["invalid"] = "negative diff broke the suite"

        if args.semgrep:
            sem = run_semgrep(args.semgrep, rules_path, diff_dir)
            record["reviewers"]["semgrep_ce"] = {"findings": sem["findings"],
                                                "score": score(sem["findings"], variant, ranges)}

        if not args.skip_llm:
            for mode in ("diff", "files"):
                prompt = build_prompt(diff, files, mode)
                runs = []
                for run_index in range(RUNS):
                    t0 = time.time()
                    try:
                        raw = ollama(prompt, args.model)
                        parsed = parse_findings(raw)
                        ok = parsed is not None
                        findings = parsed or []
                        runs.append({"run": run_index + 1, "elapsed_s": round(time.time() - t0, 2),
                                     "parse_ok": ok, "raw_sha256": digest(raw),
                                     "raw_head": raw.strip()[:200],
                                     "findings": findings,
                                     "score": score(findings, variant, ranges, ok)})
                    except Exception as exc:  # network or model failure is recorded, not hidden
                        runs.append({"run": run_index + 1, "error": repr(exc)[:200],
                                     "elapsed_s": round(time.time() - t0, 2)})
                record["reviewers"][f"ollama_{mode}"] = {"prompt_sha256": digest(PROMPT_V1), "runs": runs}
        results["diffs"].append(record)
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps({**results, "partial": True}, indent=2))
        print(variant["id"], record["suite"]["green"], {
            k: v.get("score", {}).get("findings") for k, v in record["reviewers"].items()}, flush=True)

    # ---- aggregation ------------------------------------------------------
    def aggregate(reviewer_key):
        caught = {"security": 0, "behaviour": 0, "contract_style": 0}
        possible = {"security": 4, "behaviour": 4, "contract_style": 4}
        findings = 0
        matched = 0
        fp_negatives = 0
        agreement_pairs = []
        for rec in results["diffs"]:
            entry = rec["reviewers"].get(reviewer_key)
            if not entry:
                continue
            if "runs" in entry:  # ollama, average over runs
                per_run = [r for r in entry["runs"] if "score" in r]
                if not per_run:
                    continue
                f_counts = [r["score"]["findings"] for r in per_run]
                m_counts = [r["score"]["matched"] for r in per_run]
                findings += sum(f_counts) / len(f_counts)
                matched += sum(m_counts) / len(m_counts)
                if len(per_run) == 2:
                    agreement_pairs.append(f_counts[0] == f_counts[1])
                hit = sum(1 for r in per_run if r["score"]["matched"] > 0) / len(per_run)
                if rec["kind"] == "positive":
                    caught[rec["label"]] += hit
                else:
                    fp_negatives += sum(f_counts) / len(f_counts)
            else:
                findings += len(entry["findings"])
                matched += entry["score"]["matched"]
                if rec["kind"] == "positive":
                    caught[rec["label"]] += 1 if entry["score"]["matched"] else 0
                else:
                    fp_negatives += len(entry["findings"])
        return {"recall_by_class": {k: round(caught[k] / possible[k], 3) for k in caught},
                "caught": caught, "possible": possible,
                "total_findings": round(findings, 2), "matched_findings": round(matched, 2),
                "precision": round(matched / findings, 3) if findings else 1.0,
                "findings_on_negatives": round(fp_negatives, 2),
                "per_diff_agreement": (round(sum(agreement_pairs) / len(agreement_pairs), 3)
                                       if agreement_pairs else None)}

    results["summary"] = {key: aggregate(key) for key in
                          ["semgrep_ce", "ollama_diff", "ollama_files"] if any(key in r["reviewers"] for r in results["diffs"])}
    total_lines = sum(r["diff_lines"] for r in results["diffs"])
    results["totals"] = {"diffs": len(results["diffs"]),
                         "positive": sum(1 for r in results["diffs"] if r["kind"] == "positive"),
                         "negative": sum(1 for r in results["diffs"] if r["kind"] == "negative"),
                         "diff_lines": total_lines,
                         "invalid": [r["id"] for r in results["diffs"] if r.get("invalid")]}
    results["finished_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(results, indent=2, sort_keys=False))
    print(json.dumps(results["summary"], indent=2))
    print("totals", json.dumps(results["totals"]))


if __name__ == "__main__":
    main()
