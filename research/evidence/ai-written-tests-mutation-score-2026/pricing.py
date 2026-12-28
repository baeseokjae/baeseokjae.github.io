"""Billing arithmetic helpers.

Pure functions only: no I/O, no globals mutated, no clock reads. Amounts are
integer cents throughout so that comparisons are exact.
"""

DEFAULT_CAP = 5000
BUSINESS_DAYS = (0, 1, 2, 3, 4)


def clamp(value, low, high):
    """Return value restricted to the inclusive range low..high."""
    if low > high:
        raise ValueError("low must not exceed high")
    if value < low:
        return low
    if value > high:
        return high
    return value


def round_half_up(value, places=0):
    """Round a float half away from zero at the given number of places."""
    if places < 0:
        raise ValueError("places must be non-negative")
    factor = 10 ** places
    scaled = value * factor
    if scaled >= 0:
        rounded = int(scaled + 0.5)
    else:
        rounded = -int(-scaled + 0.5)
    return rounded / factor


def format_cents(cents, currency="USD"):
    """Format integer cents as a plain amount string such as '12.34'."""
    if not isinstance(cents, int):
        raise TypeError("cents must be an int")
    sign = "-" if cents < 0 else ""
    whole, part = divmod(abs(cents), 100)
    text = "%s%d.%02d" % (sign, whole, part)
    if currency:
        return text + " " + currency
    return text


def parse_cents(text):
    """Parse an amount string such as '12.34 USD' back into integer cents."""
    if not isinstance(text, str):
        raise TypeError("text must be a str")
    body = text.strip()
    if not body:
        raise ValueError("empty amount")
    if " " in body:
        body = body.split(" ", 1)[0]
    if body.startswith("-"):
        negative = True
        body = body[1:]
    else:
        negative = False
    if body.count(".") > 1:
        raise ValueError("malformed amount")
    if "." in body:
        whole_text, part_text = body.split(".", 1)
    else:
        whole_text, part_text = body, ""
    if not whole_text.isdigit():
        raise ValueError("malformed amount")
    if len(part_text) > 2:
        raise ValueError("too many fractional digits")
    part_text = (part_text + "00")[:2]
    total = int(whole_text) * 100 + int(part_text)
    if negative:
        return -total
    return total


def apply_percent(cents, percent):
    """Return cents reduced by percent (0..100) using half-up rounding."""
    if percent < 0 or percent > 100:
        raise ValueError("percent must be within 0..100")
    if cents < 0:
        raise ValueError("cents must not be negative")
    raw = cents * (100 - percent) / 100
    return int(round_half_up(raw))


def apply_discount(cents, percent, cap=DEFAULT_CAP):
    """Apply a percentage discount and cap the discount at cap cents."""
    if cap < 0:
        raise ValueError("cap must not be negative")
    discounted = apply_percent(cents, percent)
    saved = cents - discounted
    if saved > cap:
        return cents - cap
    return discounted


def tier_total(units, bands):
    """Price units across ascending bands of (limit, unit_price) tuples.

    The first band whose limit is not None and greater than the remaining units
    absorbs the remainder.
    """
    if units < 0:
        raise ValueError("units must not be negative")
    if not bands:
        return 0
    total = 0
    remaining = units
    previous = 0
    for limit, price in bands:
        if remaining <= 0:
            break
        if limit is None:
            span = remaining
        else:
            span = limit - previous
            if span > remaining:
                span = remaining
        total += span * price
        remaining -= span
        previous = limit
    return total


def prorate(total_cents, days_used, days_in_period):
    """Return the share of total_cents for days_used of days_in_period."""
    if days_in_period <= 0:
        raise ValueError("days_in_period must be positive")
    if days_used < 0:
        raise ValueError("days_used must not be negative")
    if days_used > days_in_period:
        days_used = days_in_period
    share = total_cents * days_used / days_in_period
    return int(round_half_up(share))


def parse_duration(text):
    """Parse '1h30m', '45s' or '2d' into whole seconds."""
    if not text:
        raise ValueError("empty duration")
    units = {"s": 1, "m": 60, "h": 3600, "d": 86400}
    total = 0
    number = ""
    for char in text.strip():
        if char.isdigit():
            number += char
            continue
        if char not in units:
            raise ValueError("unknown unit: %r" % char)
        if not number:
            raise ValueError("unit without number")
        total += int(number) * units[char]
        number = ""
    if number:
        raise ValueError("trailing number without unit")
    return total


def is_business_day(weekday):
    """Return True when weekday (Monday=0) is a business day."""
    if weekday < 0 or weekday > 6:
        raise ValueError("weekday must be within 0..6")
    return weekday in BUSINESS_DAYS


def next_billing_day(year, month, anchor_day, days_in_month):
    """Clamp a billing anchor day to the last day of the month."""
    if anchor_day < 1:
        raise ValueError("anchor_day must be positive")
    if days_in_month < 28 or days_in_month > 31:
        raise ValueError("implausible month length")
    if anchor_day > days_in_month:
        return days_in_month
    return anchor_day


def merge_intervals(intervals):
    """Merge overlapping or touching (start, end) integer intervals."""
    if not intervals:
        return []
    ordered = sorted(intervals)
    merged = [list(ordered[0])]
    for start, end in ordered[1:]:
        if start <= merged[-1][1]:
            if end > merged[-1][1]:
                merged[-1][1] = end
        else:
            merged.append([start, end])
    return [(start, end) for start, end in merged]


def overlap_seconds(a, b):
    """Return the length of the intersection of two (start, end) intervals."""
    start = max(a[0], b[0])
    end = min(a[1], b[1])
    if end <= start:
        return 0
    return end - start


def split_amount(total_cents, weights):
    """Split total_cents by weights, giving leftover cents to the first share."""
    if not weights:
        raise ValueError("weights must not be empty")
    total_weight = 0
    for weight in weights:
        if weight < 0:
            raise ValueError("weights must not be negative")
        total_weight += weight
    if total_weight == 0:
        raise ValueError("weights must not sum to zero")
    shares = []
    distributed = 0
    for index, weight in enumerate(weights):
        if index == len(weights) - 1:
            share = total_cents - distributed
        else:
            share = total_cents * weight // total_weight
            distributed += share
        shares.append(share)
    return shares


def invoice_lines(items, tax_percent=0, discount_percent=0):
    """Build (description, cents) lines, with the tax line last."""
    if tax_percent < 0 or tax_percent > 100:
        raise ValueError("tax_percent out of range")
    lines = []
    subtotal = 0
    for description, cents in items:
        if cents < 0:
            raise ValueError("line amounts must not be negative")
        lines.append((description, cents))
        subtotal += cents
    discount = apply_discount(subtotal, discount_percent) if discount_percent else subtotal
    if discount_percent:
        lines.append(("discount", discount - subtotal))
    tax = int(round_half_up(discount * tax_percent / 100))
    if tax:
        lines.append(("tax", tax))
    return lines


def sum_lines(lines):
    """Return the signed total of (description, cents) lines."""
    total = 0
    for _, cents in lines:
        total += cents
    return total


def label_bucket(cents, buckets=(1000, 10000)):
    """Return the index of the first bucket threshold exceeded."""
    bucket = 0
    for index, threshold in enumerate(buckets):
        if cents > threshold:
            bucket = index + 1
    return bucket


def safe_divide(numerator, denominator, fallback=0):
    """Divide, returning fallback when the denominator is zero."""
    if denominator == 0:
        return fallback
    return numerator / denominator


def days_between(start, end):
    """Return whole days from start to end, never negative."""
    if end < start:
        return 0
    return end - start
