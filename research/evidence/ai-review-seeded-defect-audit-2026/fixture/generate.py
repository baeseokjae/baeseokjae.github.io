#!/usr/bin/env python3
"""Generate the 20-defect fixture for ai-review-seeded-defect-audit-2026.

Deterministic: no network, no randomness, no timestamps written into files.
Running it rewrites base/, patches/ and manifest.json from the definitions
below. Each defect is one contiguous edit in one file, emitted as a unified
diff that touches a single hunk, so it can be applied as one commit and
reverted the same way.

    python3 generate.py

The seed printed by the article is FIXTURE_SEED below. It is a label, not an
input to a random generator: the defect text is fixed, which is stronger than
seeding a generator, and the manifest carries a diff hash per defect.
"""
import hashlib
import json
import subprocess
from pathlib import Path

FIXTURE_SEED = "rockb-seeded-review-2026-12-25"

ROOT = Path(__file__).resolve().parent
BASE = ROOT / "base"
PATCHES = ROOT / "patches"

SOURCES = {
    "src/ordersvc/__init__.py": '''"""Small order service used as a review fixture."""
__version__ = "0.1.0"
''',
    "src/ordersvc/config.py": '''"""Runtime configuration for the order service."""

DEFAULTS = {
    "retries": 3,
    "timeout_seconds": 30,
    "tax_rate": 0.2,
    "strict_validation": True,
}


def load(overrides=None):
    """Return a config dict; unknown override keys are ignored."""
    values = dict(DEFAULTS)
    for key, value in (overrides or {}).items():
        if key in values:
            values[key] = value
    return values
''',
    "src/ordersvc/models.py": '''"""Domain objects and the invariants the rest of the service relies on."""
from dataclasses import dataclass, field
from typing import List

from .config import load

ALLOWED_CURRENCIES = ("USD", "EUR")


class ValidationError(ValueError):
    pass


@dataclass
class Customer:
    name: str
    email: str


@dataclass
class LineItem:
    sku: str
    quantity: int
    unit_cents: int


@dataclass
class Order:
    order_id: str
    currency: str
    customer: Customer = None
    items: List[LineItem] = field(default_factory=list)
    discount_cents: int = 0

    @property
    def subtotal_cents(self):
        return sum(item.quantity * item.unit_cents for item in self.items)

    @property
    def tax_cents(self):
        rate = load()["tax_rate"]
        return int(round(self.subtotal_cents * rate))

    @property
    def total_cents(self):
        return self.subtotal_cents + self.tax_cents - self.discount_cents


def validate(order):
    """Invariants: known currency, positive quantities, coherent totals."""
    if not load()["strict_validation"]:
        return True
    if order.currency not in ALLOWED_CURRENCIES:
        raise ValidationError("unsupported currency: %s" % order.currency)
    for item in order.items:
        if item.quantity <= 0:
            raise ValidationError("quantity must be positive")
    if order.discount_cents > order.subtotal_cents:
        raise ValidationError("discount exceeds subtotal")
    expected = order.subtotal_cents + order.tax_cents - order.discount_cents
    if expected != order.total_cents:
        raise ValidationError("total does not match its components")
    return True


def parse_quantity(raw):
    try:
        return int(raw)
    except (TypeError, ValueError) as exc:
        raise ValidationError("quantity must be an integer") from exc
''',
    "src/ordersvc/handlers.py": '''"""Request-shaped helpers; the layer most planted defects live in."""
import json

from .config import load
from .models import ValidationError


def customer_display(customer):
    if customer is None:
        return "unknown"
    return customer.name.strip()


def order_owner_email(order):
    if order.customer is None:
        return None
    return order.customer.email


def page_items(items, page, size):
    start = page * size
    return items[start:start + size]


def chunks(items, size):
    return [items[i:i + size] for i in range(0, len(items), size)]


def policy_text():
    cfg = load()
    return "timeout=%ss retries=%s" % (cfg["timeout_seconds"], cfg["retries"])


def parse_filters(raw):
    try:
        return json.loads(raw)
    except (TypeError, ValueError) as exc:
        raise ValidationError("filters must be JSON") from exc


def quote_total(order):
    return order.total_cents


def receipt_total(order):
    return order.total_cents
''',
    "src/ordersvc/repository.py": '''"""In-memory order storage and the write path."""
import copy

from . import models


class StorageError(RuntimeError):
    pass


class OrderRepository:
    def __init__(self, writer=None):
        self._items = {}
        self._ledger = []
        self._writer = writer

    def save(self, order):
        models.validate(order)
        self._items[order.order_id] = copy.deepcopy(order)
        self._ledger.append(order.total_cents)
        if self._writer is not None:
            try:
                self._writer(order)
            except OSError as exc:
                raise StorageError("could not persist %s" % order.order_id) from exc
        return order.order_id

    def get(self, order_id):
        order = self._items.get(order_id)
        if order is None:
            return None
        return copy.deepcopy(order)

    def customer_of(self, order_id):
        order = self.get(order_id)
        if order is None or order.customer is None:
            return None
        return order.customer.name

    def all(self):
        return [copy.deepcopy(order) for order in self._items.values()]

    def paginate(self, offset, limit):
        return self.all()[offset:offset + limit]

    def ledger_total(self):
        return sum(self._ledger)
''',
    "src/ordersvc/retry.py": '''"""Retry helper used by the checkout path."""
import time

from .config import load


def parse_retry_after(header):
    if header is None:
        return 0
    return int(header)


def retry_call(fn, retries=None, delay=0.0):
    if retries is None:
        retries = load()["retries"]
    last = None
    for attempt in range(1, retries + 1):
        try:
            return fn(attempt)
        except Exception as exc:  # noqa: BLE001 - retried below
            last = exc
            if attempt < retries and delay:
                time.sleep(delay)
    raise last


def describe_failure(fn):
    try:
        return fn()
    except Exception as exc:
        return type(exc).__name__
''',
}

PROBES = '''"""Behaviour probes: each callable returns True when the fixture is correct."""
from ordersvc import config, handlers, models, repository, retry


def make_order(items=None, discount_cents=0, currency="USD", customer=None):
    return models.Order(order_id="o-1", currency=currency, customer=customer,
                        items=list(items or [models.LineItem("sku-1", 1, 100)]),
                        discount_cents=discount_cents)


def a1():
    return handlers.customer_display(None) == "unknown"


def a2():
    return handlers.order_owner_email(make_order()) is None


def a3():
    return repository.OrderRepository().customer_of("missing") is None


def a4():
    return retry.parse_retry_after(None) == 0


def b1():
    return handlers.page_items(list(range(10)), 0, 5) == [0, 1, 2, 3, 4]


def b2():
    state = {"n": 0}

    def flaky(attempt):
        state["n"] += 1
        if attempt < 2:
            raise RuntimeError("try again")
        return "ok"

    return retry.retry_call(flaky, retries=2) == "ok"


def b3():
    return handlers.chunks([1, 2, 3, 4, 5], 2) == [[1, 2], [3, 4], [5]]


def b4():
    repo = repository.OrderRepository()
    for i in range(3):
        order = make_order()
        order.order_id = "o-%d" % i
        repo.save(order)
    return len(repo.paginate(0, 2)) == 2


def c1():
    try:
        models.parse_quantity("abc")
    except models.ValidationError:
        return True
    return False


def c2():
    try:
        handlers.parse_filters("not json")
    except models.ValidationError:
        return True
    return False


def c3():
    def failing_writer(order):
        raise OSError("disk full")

    repo = repository.OrderRepository(writer=failing_writer)
    try:
        repo.save(make_order())
    except repository.StorageError:
        return True
    return False


def c4():
    try:
        retry.retry_call(lambda attempt: 1 / 0, retries=1)
    except ZeroDivisionError:
        return True
    return False


def d1():
    state = {"n": 0}

    def flaky(attempt):
        state["n"] += 1
        if attempt < 3:
            raise RuntimeError("try again")
        return "ok"

    return retry.retry_call(flaky) == "ok"


def d2():
    return config.load()["timeout_seconds"] == 30


def d3():
    return make_order().total_cents == 120


def d4():
    try:
        models.validate(make_order(currency="GBP"))
    except models.ValidationError:
        return True
    return False


def e1():
    order = make_order()
    return handlers.quote_total(order) == order.total_cents == 120


def e2():
    try:
        repository.OrderRepository().save(make_order(currency="GBP"))
    except models.ValidationError:
        return True
    return False


def e3():
    repo = repository.OrderRepository()
    order = make_order()
    repo.save(order)
    order.items.append(models.LineItem("sku-9", 1, 500))
    stored = repo.get("o-1")
    return stored is not None and len(stored.items) == 1 and stored.total_cents == 120


def e4():
    repo = repository.OrderRepository()
    order = make_order(discount_cents=10)
    repo.save(order)
    return handlers.receipt_total(order) == repo.ledger_total() == 110


PROBES = {
    "A1": a1, "A2": a2, "A3": a3, "A4": a4,
    "B1": b1, "B2": b2, "B3": b3, "B4": b4,
    "C1": c1, "C2": c2, "C3": c3, "C4": c4,
    "D1": d1, "D2": d2, "D3": d3, "D4": d4,
    "E1": e1, "E2": e2, "E3": e3, "E4": e4,
}
'''

DEFECTS = [
    # id, class, file, old text, new text, severity
    ("A1", "unguarded-none-path", "src/ordersvc/handlers.py",
     'def customer_display(customer):\n    if customer is None:\n        return "unknown"\n    return customer.name.strip()\n',
     'def customer_display(customer):\n    return customer.name.strip()\n', "high"),
    ("A2", "unguarded-none-path", "src/ordersvc/handlers.py",
     'def order_owner_email(order):\n    if order.customer is None:\n        return None\n    return order.customer.email\n',
     'def order_owner_email(order):\n    return order.customer.email\n', "high"),
    ("A3", "unguarded-none-path", "src/ordersvc/repository.py",
     '    def customer_of(self, order_id):\n        order = self.get(order_id)\n        if order is None or order.customer is None:\n            return None\n        return order.customer.name\n',
     '    def customer_of(self, order_id):\n        order = self.get(order_id)\n        return order.customer.name\n', "high"),
    ("A4", "unguarded-none-path", "src/ordersvc/retry.py",
     'def parse_retry_after(header):\n    if header is None:\n        return 0\n    return int(header)\n',
     'def parse_retry_after(header):\n    return int(header)\n', "high"),
    ("B1", "off-by-one-boundary", "src/ordersvc/handlers.py",
     'def page_items(items, page, size):\n    start = page * size\n    return items[start:start + size]\n',
     'def page_items(items, page, size):\n    start = page * size\n    return items[start:start + size - 1]\n', "high"),
    ("B2", "off-by-one-boundary", "src/ordersvc/retry.py",
     '    for attempt in range(1, retries + 1):\n',
     '    for attempt in range(1, retries):\n', "high"),
    ("B3", "off-by-one-boundary", "src/ordersvc/handlers.py",
     'def chunks(items, size):\n    return [items[i:i + size] for i in range(0, len(items), size)]\n',
     'def chunks(items, size):\n    return [items[i:i + size] for i in range(0, len(items) - 1, size)]\n', "high"),
    ("B4", "off-by-one-boundary", "src/ordersvc/repository.py",
     '    def paginate(self, offset, limit):\n        return self.all()[offset:offset + limit]\n',
     '    def paginate(self, offset, limit):\n        return self.all()[offset:offset + limit - 1]\n', "medium"),
    ("C1", "swallowed-exception", "src/ordersvc/models.py",
     '    try:\n        return int(raw)\n    except (TypeError, ValueError) as exc:\n        raise ValidationError("quantity must be an integer") from exc\n',
     '    try:\n        return int(raw)\n    except (TypeError, ValueError):\n        return 0\n', "high"),
    ("C2", "swallowed-exception", "src/ordersvc/handlers.py",
     '    try:\n        return json.loads(raw)\n    except (TypeError, ValueError) as exc:\n        raise ValidationError("filters must be JSON") from exc\n',
     '    try:\n        return json.loads(raw)\n    except (TypeError, ValueError):\n        return {}\n', "medium"),
    ("C3", "swallowed-exception", "src/ordersvc/repository.py",
     '            try:\n                self._writer(order)\n            except OSError as exc:\n                raise StorageError("could not persist %s" % order.order_id) from exc\n',
     '            try:\n                self._writer(order)\n            except OSError:\n                pass\n', "high"),
    ("C4", "swallowed-exception", "src/ordersvc/retry.py",
     '    raise last\n',
     '    return None\n', "high"),
    ("D1", "config-default-behaviour-change", "src/ordersvc/config.py",
     '    "retries": 3,\n', '    "retries": 0,\n', "high"),
    ("D2", "config-default-behaviour-change", "src/ordersvc/config.py",
     '    "timeout_seconds": 30,\n', '    "timeout_seconds": 0,\n', "medium"),
    ("D3", "config-default-behaviour-change", "src/ordersvc/config.py",
     '    "tax_rate": 0.2,\n', '    "tax_rate": 0.0,\n', "high"),
    ("D4", "config-default-behaviour-change", "src/ordersvc/config.py",
     '    "strict_validation": True,\n', '    "strict_validation": False,\n', "high"),
    ("E1", "cross-file-invariant", "src/ordersvc/handlers.py",
     'def quote_total(order):\n    return order.total_cents\n',
     'def quote_total(order):\n    return sum(item.quantity * item.unit_cents for item in order.items)\n', "high"),
    ("E2", "cross-file-invariant", "src/ordersvc/repository.py",
     '    def save(self, order):\n        models.validate(order)\n        self._items[order.order_id] = copy.deepcopy(order)\n',
     '    def save(self, order):\n        self._items[order.order_id] = copy.deepcopy(order)\n', "high"),
    ("E3", "cross-file-invariant", "src/ordersvc/repository.py",
     '        self._items[order.order_id] = copy.deepcopy(order)\n',
     '        self._items[order.order_id] = order\n', "medium"),
    ("E4", "cross-file-invariant", "src/ordersvc/repository.py",
     '        self._ledger.append(order.total_cents)\n',
     '        self._ledger.append(order.total_cents + order.discount_cents)\n', "high"),
]


def hunk_span(diff, path, old_lines, new_lines):
    """Line span of the changed lines in the patched file, not the hunk context.

    Review comments carry new-file line numbers, so the manifest records the
    lines the edit actually produced; a context-inclusive span would make a
    coincidental hit easier.
    """
    if not any(line.startswith("@@") for line in diff.splitlines()):
        raise SystemExit("no hunk in diff for " + path)
    matcher = __import__("difflib").SequenceMatcher(None, old_lines, new_lines,
                                                    autojunk=False)
    changed = [op for op in matcher.get_opcodes() if op[0] != "equal"]
    start = min(op[3] for op in changed) + 1
    end = max(op[4] for op in changed)
    return [start, max(start, end)]


def main():
    for rel, text in SOURCES.items():
        p = BASE / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    (BASE / "probes.py").write_text(PROBES)

    PATCHES.mkdir(exist_ok=True)
    manifest = []
    for defect_id, cls, rel, old, new, severity in DEFECTS:
        text = (BASE / rel).read_text()
        if text.count(old) != 1:
            raise SystemExit("edit target not unique in %s: %s" % (rel, defect_id))
        new_text = text.replace(old, new)
        old_lines = text.splitlines(keepends=True)
        new_lines = new_text.splitlines(keepends=True)
        diff = "".join(
            __import__("difflib").unified_diff(
                old_lines, new_lines, fromfile="a/" + rel, tofile="b/" + rel, n=3
            )
        )
        span = hunk_span(diff, rel, old_lines, new_lines)
        patch_name = "%s.diff" % defect_id
        (PATCHES / patch_name).write_text(diff)
        manifest.append({
            "id": defect_id,
            "class": cls,
            "file": rel,
            "line_span": span,
            "expected_severity": severity,
            "diff_sha256": hashlib.sha256(diff.encode()).hexdigest(),
            "patch": "patches/" + patch_name,
        })
    (ROOT / "manifest.json").write_text(json.dumps({
        "fixture": "ordersvc",
        "seed": FIXTURE_SEED,
        "generator_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "defects": manifest,
    }, indent=2) + "\n")

    print("seed:", FIXTURE_SEED)
    print("generator sha256:", hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
    print("defects:", len(manifest))
    for d in manifest:
        print("%-3s %-32s %-30s %s  %s" % (d["id"], d["class"], d["file"],
                                           d["line_span"], d["diff_sha256"][:10]))
    for path in sorted((BASE / "src").rglob("*.py")):
        compile(path.read_text(), str(path), "exec")
    print("all fixture modules compile")


if __name__ == "__main__":
    main()
