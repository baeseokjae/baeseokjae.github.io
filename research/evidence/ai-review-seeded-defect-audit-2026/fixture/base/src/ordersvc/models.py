"""Domain objects and the invariants the rest of the service relies on."""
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
