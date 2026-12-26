"""In-memory order storage and the write path."""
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
