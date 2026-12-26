"""Behaviour probes: each callable returns True when the fixture is correct."""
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
