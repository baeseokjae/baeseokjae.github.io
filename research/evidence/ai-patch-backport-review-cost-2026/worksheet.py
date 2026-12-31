#!/usr/bin/env python3
"""Price user-entered branch labor; never infer time from the Git fixture."""
import argparse
import csv
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, localcontext
from fractions import Fraction


@dataclass(frozen=True)
class Cost:
    pick: Fraction
    direct: Fraction
    max_repair: Fraction
    choice: str


FIELDS = ("pick_apply_and_prepare_min", "pick_review_min", "pick_repair_min",
          "direct_author_min", "direct_review_min", "author_rate_usd_per_hour",
          "reviewer_rate_usd_per_hour")


def price(apply_min, pick_review_min, repair_min, direct_min, direct_review_min, author_rate, review_rate):
    p, v, r, d, w, a, b = map(Fraction, (apply_min, pick_review_min, repair_min, direct_min,
                                        direct_review_min, author_rate, review_rate))
    if min(p, v, r, d, w) < 0 or min(a, b) <= 0:
        raise ValueError("minutes must be nonnegative and both hourly rates must be positive")
    pick = (a * (p + r) + b * v) / 60
    direct = (a * d + b * w) / 60
    max_repair = d - p + (b / a) * (w - v)
    choice = "cherry-pick" if r < max_repair else "direct-edit" if r > max_repair else "tie"
    return Cost(pick, direct, max_repair, choice)


def read_rows(stream):
    reader = csv.DictReader(stream)
    expected = {"branch", *FIELDS}
    if not reader.fieldnames or len(reader.fieldnames) != len(expected) or set(reader.fieldnames) != expected:
        raise ValueError("unexpected CSV header")
    results = {}
    for line, row in enumerate(reader, start=2):
        try:
            if None in row or any(v is None for v in row.values()):
                raise ValueError("wrong number of cells")
            branch = row["branch"].strip()
            if not branch or branch in results:
                raise ValueError("branch names must be nonempty and unique")
            nums = [Decimal(row[field]) for field in FIELDS]
            if not all(x.is_finite() for x in nums):
                raise ValueError("inputs must be finite")
            results[branch] = price(*nums)
        except (InvalidOperation, ValueError) as exc:
            raise ValueError(f"line {line}: {exc}") from exc
    if not results:
        raise ValueError("no branch rows")
    return results


def portfolio(costs):
    costs = tuple(costs)
    return {"all_cherry_pick": sum(c.pick for c in costs), "all_direct_edit": sum(c.direct for c in costs),
            "min_by_branch": sum(min(c.pick, c.direct) for c in costs)}


def fmt(value, places=2):
    value = Fraction(value)
    with localcontext() as ctx:
        ctx.prec = max(28, len(str(abs(value.numerator))) + places + 3)
        return f"{Decimal(value.numerator) / Decimal(value.denominator):.{places}f}"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", help="editable CSV of assumptions (not observed minutes)")
    parser.add_argument("--portfolio", nargs="+", metavar="BRANCH", help="add budgets for these branches only")
    args = parser.parse_args()
    try:
        with open(args.inputs, newline="", encoding="utf-8-sig") as f:
            rows = read_rows(f)
        if args.portfolio and (len(set(args.portfolio)) != len(args.portfolio) or
                               not all(name in rows for name in args.portfolio)):
            raise ValueError("portfolio must name distinct branches present in the CSV")
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print("Assumed USD labor; choices use exact arithmetic, displayed numbers are rounded.")
    for branch, cost in rows.items():
        print(f"{branch}: pick ${fmt(cost.pick)}, direct ${fmt(cost.direct)}, "
              f"equal-cost repair {fmt(cost.max_repair)} min, {cost.choice}")
        if cost.max_repair < 0:
            print("  Even zero minutes of repair costs more than direct edit.")
    if args.portfolio:
        for key, value in portfolio(rows[name] for name in args.portfolio).items():
            print(f"{key}: ${fmt(value)}")


if __name__ == "__main__":
    main()
