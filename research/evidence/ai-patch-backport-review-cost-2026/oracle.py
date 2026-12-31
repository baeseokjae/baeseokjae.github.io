"""Frozen public-behavior oracle for the synthetic timeline marker."""

# Independent expected values; no imports or constants from the implementation.
CASES = (
    (0, False),
    (1999, False),
    (2000, False),
    (2499, False),
    (2500, True),
    (2501, True),
    (2999, True),
    (3000, True),
)


def check(show_marker):
    rows = []
    for elapsed_ms, expected in CASES:
        actual = show_marker(elapsed_ms)
        if type(actual) is not bool:
            raise TypeError(f"expected a bool, got {type(actual).__name__}")
        rows.append({"elapsed_ms": elapsed_ms, "expected": expected, "actual": actual,
                     "passed": actual is expected})
    return rows
