"""Request-shaped helpers; the layer most planted defects live in."""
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
