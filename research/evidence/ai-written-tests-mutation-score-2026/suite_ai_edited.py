"""AI-generated suite after one human editing pass that added boundary cases.

Prompt contract: the module source and its docstrings were the only input; the
existing test suite was not visible and the code was not executed.
"""
import unittest

import pricing


class TestClamp(unittest.TestCase):
    def test_inside_range(self):
        self.assertEqual(pricing.clamp(5, 0, 10), 5)

    def test_below_range(self):
        self.assertEqual(pricing.clamp(-3, 0, 10), 0)

    def test_above_range(self):
        self.assertEqual(pricing.clamp(99, 0, 10), 10)


class TestRoundHalfUp(unittest.TestCase):
    def test_rounds_up(self):
        self.assertEqual(pricing.round_half_up(2.5), 3.0)

    def test_rounds_down(self):
        self.assertEqual(pricing.round_half_up(2.4), 2.0)

    def test_two_places(self):
        self.assertEqual(pricing.round_half_up(1.234, 2), 1.23)


class TestFormatCents(unittest.TestCase):
    def test_formats_with_currency(self):
        self.assertEqual(pricing.format_cents(1999, "EUR"), "19.99 EUR")

    def test_pads_small_amounts(self):
        self.assertEqual(pricing.format_cents(5, "USD"), "0.05 USD")


class TestParseCents(unittest.TestCase):
    def test_parses_amount(self):
        self.assertEqual(pricing.parse_cents("19.99 USD"), 1999)

    def test_parses_whole_number(self):
        self.assertEqual(pricing.parse_cents("3"), 300)

    def test_rejects_garbage(self):
        with self.assertRaises(ValueError):
            pricing.parse_cents("nope")


class TestApplyPercent(unittest.TestCase):
    def test_full_discount(self):
        self.assertEqual(pricing.apply_percent(500, 100), 0)

    def test_no_discount(self):
        self.assertEqual(pricing.apply_percent(500, 0), 500)

    def test_ten_percent(self):
        self.assertEqual(pricing.apply_percent(1000, 10), 900)


class TestApplyDiscount(unittest.TestCase):
    def test_discount_without_cap(self):
        self.assertEqual(pricing.apply_discount(10000, 20), 8000)

    def test_discount_capped(self):
        self.assertEqual(pricing.apply_discount(10000, 20, cap=500), 9500)


class TestTierTotal(unittest.TestCase):
    def test_single_band(self):
        self.assertEqual(pricing.tier_total(5, [(10, 200)]), 1000)

    def test_flat_band(self):
        self.assertEqual(pricing.tier_total(20, [(None, 150)]), 3000)

    def test_empty_bands_cost_nothing(self):
        self.assertEqual(pricing.tier_total(5, []), 0)


class TestProrate(unittest.TestCase):
    def test_half_month(self):
        self.assertEqual(pricing.prorate(3000, 15, 30), 1500)

    def test_full_month(self):
        self.assertEqual(pricing.prorate(3000, 30, 30), 3000)


class TestParseDuration(unittest.TestCase):
    def test_minutes(self):
        self.assertEqual(pricing.parse_duration("30m"), 1800)

    def test_hours_and_minutes(self):
        self.assertEqual(pricing.parse_duration("1h15m"), 4500)

    def test_rejects_unknown_unit(self):
        with self.assertRaises(ValueError):
            pricing.parse_duration("9q")


class TestBusinessDay(unittest.TestCase):
    def test_weekdays(self):
        self.assertTrue(pricing.is_business_day(2))

    def test_saturdays(self):
        self.assertFalse(pricing.is_business_day(5))


class TestNextBillingDay(unittest.TestCase):
    def test_anchor_fits(self):
        self.assertEqual(pricing.next_billing_day(2026, 1, 15, 31), 15)

    def test_anchor_clamped(self):
        self.assertEqual(pricing.next_billing_day(2026, 2, 31, 28), 28)


class TestMergeIntervals(unittest.TestCase):
    def test_merges_overlap(self):
        self.assertEqual(pricing.merge_intervals([(1, 4), (2, 6)]), [(1, 6)])

    def test_keeps_gaps(self):
        self.assertEqual(pricing.merge_intervals([(1, 2), (4, 5)]), [(1, 2), (4, 5)])


class TestOverlapSeconds(unittest.TestCase):
    def test_positive_overlap(self):
        self.assertEqual(pricing.overlap_seconds((0, 5), (3, 9)), 2)

    def test_disjoint(self):
        self.assertEqual(pricing.overlap_seconds((0, 2), (5, 7)), 0)


class TestSplitAmount(unittest.TestCase):
    def test_two_equal_shares(self):
        self.assertEqual(pricing.split_amount(200, [1, 1]), [100, 100])

    def test_remainder_assigned(self):
        self.assertEqual(pricing.split_amount(101, [1, 1]), [50, 51])


class TestInvoiceLines(unittest.TestCase):
    def test_adds_tax(self):
        lines = pricing.invoice_lines([("call", 2000)], tax_percent=5)
        self.assertEqual(lines[-1][0], "tax")

    def test_sums_correctly(self):
        lines = pricing.invoice_lines([("call", 2000), ("sms", 500)])
        self.assertEqual(pricing.sum_lines(lines), 2500)


class TestLabelBucket(unittest.TestCase):
    def test_small_amount(self):
        self.assertEqual(pricing.label_bucket(10), 0)

    def test_large_amount(self):
        self.assertEqual(pricing.label_bucket(50000), 2)


class TestSafeDivide(unittest.TestCase):
    def test_divides(self):
        self.assertEqual(pricing.safe_divide(9, 3), 3)

    def test_zero_denominator(self):
        self.assertEqual(pricing.safe_divide(9, 0), 0)


class TestDaysBetween(unittest.TestCase):
    def test_forward(self):
        self.assertEqual(pricing.days_between(3, 9), 6)

    def test_backwards_is_zero(self):
        self.assertEqual(pricing.days_between(9, 3), 0)

class BoundaryEdits(unittest.TestCase):
    """One human editing pass: add the boundary cases the generated suite missed."""

    def test_clamp_at_low_boundary(self):
        self.assertEqual(pricing.clamp(0, 0, 10), 0)

    def test_clamp_at_high_boundary(self):
        self.assertEqual(pricing.clamp(10, 0, 10), 10)

    def test_clamp_rejects_inverted_range(self):
        with self.assertRaises(ValueError):
            pricing.clamp(5, 10, 0)

    def test_round_negative_half(self):
        self.assertEqual(pricing.round_half_up(-2.5), -3.0)

    def test_negative_amount_roundtrip(self):
        self.assertEqual(pricing.parse_cents(pricing.format_cents(-5, "")), -5)

    def test_parse_rejects_too_many_digits(self):
        with self.assertRaises(ValueError):
            pricing.parse_cents("1.234")

    def test_tier_band_boundary_exact(self):
        self.assertEqual(pricing.tier_total(10, [(10, 100), (None, 80)]), 1000)

    def test_prorate_over_use_is_clamped(self):
        self.assertEqual(pricing.prorate(1000, 40, 30), 1000)

    def test_duration_rejects_trailing_number(self):
        with self.assertRaises(ValueError):
            pricing.parse_duration("5m10")

    def test_touching_intervals_merge(self):
        self.assertEqual(pricing.merge_intervals([(1, 5), (5, 9)]), [(1, 9)])

    def test_bucket_boundary_exact(self):
        self.assertEqual(pricing.label_bucket(1000), 0)

    def test_anchor_equal_month_end(self):
        self.assertEqual(pricing.next_billing_day(2026, 2, 28, 28), 28)


if __name__ == "__main__":
    unittest.main()
