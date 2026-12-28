"""Human baseline suite: written with the implementation open and run repeatedly."""
import unittest

import pricing


class ClampTests(unittest.TestCase):
    def test_below_low(self):
        self.assertEqual(pricing.clamp(-5, 0, 10), 0)

    def test_above_high(self):
        self.assertEqual(pricing.clamp(50, 0, 10), 10)

    def test_exact_low_boundary(self):
        self.assertEqual(pricing.clamp(0, 0, 10), 0)

    def test_exact_high_boundary(self):
        self.assertEqual(pricing.clamp(10, 0, 10), 10)

    def test_inside(self):
        self.assertEqual(pricing.clamp(5, 0, 10), 5)

    def test_inverted_range_rejected(self):
        with self.assertRaises(ValueError):
            pricing.clamp(5, 10, 0)


class RoundingTests(unittest.TestCase):
    def test_positive_half(self):
        self.assertEqual(pricing.round_half_up(2.5), 3.0)

    def test_negative_half(self):
        self.assertEqual(pricing.round_half_up(-2.5), -3.0)

    def test_places(self):
        self.assertEqual(pricing.round_half_up(0.25, 1), 0.3)

    def test_negative_places_rejected(self):
        with self.assertRaises(ValueError):
            pricing.round_half_up(1.0, -1)


class MoneyTextTests(unittest.TestCase):
    def test_format_positive(self):
        self.assertEqual(pricing.format_cents(1234, "USD"), "12.34 USD")

    def test_format_negative(self):
        self.assertEqual(pricing.format_cents(-5, "USD"), "-0.05 USD")

    def test_format_without_currency(self):
        self.assertEqual(pricing.format_cents(100, ""), "1.00")

    def test_parse_plain(self):
        self.assertEqual(pricing.parse_cents("12.34"), 1234)

    def test_parse_with_currency(self):
        self.assertEqual(pricing.parse_cents(" 12.34 USD "), 1234)

    def test_parse_negative(self):
        self.assertEqual(pricing.parse_cents("-0.05"), -5)

    def test_parse_no_fraction(self):
        self.assertEqual(pricing.parse_cents("7"), 700)

    def test_parse_roundtrip(self):
        for cents in (0, 1, -1, 999, 100000):
            self.assertEqual(pricing.parse_cents(pricing.format_cents(cents, "")), cents)

    def test_parse_malformed(self):
        for text in ("", "abc", "1.2.3", "1.234"):
            with self.assertRaises(ValueError):
                pricing.parse_cents(text)

    def test_parse_wrong_type(self):
        with self.assertRaises(TypeError):
            pricing.parse_cents(1234)


class DiscountTests(unittest.TestCase):
    def test_full_price_at_zero_percent(self):
        self.assertEqual(pricing.apply_percent(1000, 0), 1000)

    def test_nothing_at_hundred_percent(self):
        self.assertEqual(pricing.apply_percent(1000, 100), 0)

    def test_half(self):
        self.assertEqual(pricing.apply_percent(1001, 50), 501)

    def test_out_of_range(self):
        for percent in (-1, 101):
            with self.assertRaises(ValueError):
                pricing.apply_percent(1000, percent)

    def test_discount_capped(self):
        self.assertEqual(pricing.apply_discount(100000, 50, cap=1000), 99000)

    def test_discount_below_cap(self):
        self.assertEqual(pricing.apply_discount(1000, 10, cap=1000), 900)

    def test_cap_boundary_exact(self):
        self.assertEqual(pricing.apply_discount(2000, 50, cap=1000), 1000)


class TierTests(unittest.TestCase):
    def test_empty_bands(self):
        self.assertEqual(pricing.tier_total(10, []), 0)

    def test_zero_units(self):
        self.assertEqual(pricing.tier_total(0, [(10, 100)]), 0)

    def test_single_band(self):
        self.assertEqual(pricing.tier_total(3, [(10, 100)]), 300)

    def test_two_bands(self):
        self.assertEqual(pricing.tier_total(15, [(10, 100), (None, 80)]), 1400)

    def test_band_boundary_exact(self):
        self.assertEqual(pricing.tier_total(10, [(10, 100), (None, 80)]), 1000)

    def test_negative_units(self):
        with self.assertRaises(ValueError):
            pricing.tier_total(-1, [(10, 100)])


class ProrateTests(unittest.TestCase):
    def test_full_period(self):
        self.assertEqual(pricing.prorate(1000, 30, 30), 1000)

    def test_half_period(self):
        self.assertEqual(pricing.prorate(1000, 15, 30), 500)

    def test_over_use_clamped(self):
        self.assertEqual(pricing.prorate(1000, 40, 30), 1000)

    def test_zero_days(self):
        self.assertEqual(pricing.prorate(1000, 0, 30), 0)

    def test_bad_period(self):
        with self.assertRaises(ValueError):
            pricing.prorate(1000, 1, 0)


class DurationTests(unittest.TestCase):
    def test_seconds(self):
        self.assertEqual(pricing.parse_duration("45s"), 45)

    def test_compound(self):
        self.assertEqual(pricing.parse_duration("1h30m"), 5400)

    def test_days(self):
        self.assertEqual(pricing.parse_duration("2d"), 172800)

    def test_empty(self):
        with self.assertRaises(ValueError):
            pricing.parse_duration("")

    def test_unknown_unit(self):
        with self.assertRaises(ValueError):
            pricing.parse_duration("5x")

    def test_trailing_number(self):
        with self.assertRaises(ValueError):
            pricing.parse_duration("5m10")


class CalendarTests(unittest.TestCase):
    def test_business_days(self):
        for weekday in range(5):
            self.assertTrue(pricing.is_business_day(weekday))

    def test_weekend(self):
        self.assertFalse(pricing.is_business_day(5))
        self.assertFalse(pricing.is_business_day(6))

    def test_out_of_range(self):
        with self.assertRaises(ValueError):
            pricing.is_business_day(7)

    def test_anchor_within_month(self):
        self.assertEqual(pricing.next_billing_day(2026, 2, 10, 28), 10)

    def test_anchor_past_month_end(self):
        self.assertEqual(pricing.next_billing_day(2026, 2, 31, 28), 28)

    def test_anchor_boundary_equal(self):
        self.assertEqual(pricing.next_billing_day(2026, 2, 28, 28), 28)

    def test_implausible_month(self):
        with self.assertRaises(ValueError):
            pricing.next_billing_day(2026, 2, 10, 27)


class IntervalTests(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(pricing.merge_intervals([]), [])

    def test_single(self):
        self.assertEqual(pricing.merge_intervals([(1, 2)]), [(1, 2)])

    def test_overlapping(self):
        self.assertEqual(pricing.merge_intervals([(1, 5), (3, 8)]), [(1, 8)])

    def test_touching(self):
        self.assertEqual(pricing.merge_intervals([(1, 5), (5, 9)]), [(1, 9)])

    def test_nested(self):
        self.assertEqual(pricing.merge_intervals([(1, 10), (3, 4)]), [(1, 10)])

    def test_disjoint_sorted(self):
        self.assertEqual(pricing.merge_intervals([(5, 6), (1, 2)]), [(1, 2), (5, 6)])

    def test_overlap_positive(self):
        self.assertEqual(pricing.overlap_seconds((0, 10), (5, 20)), 5)

    def test_overlap_none(self):
        self.assertEqual(pricing.overlap_seconds((0, 10), (10, 20)), 0)

    def test_overlap_reversed(self):
        self.assertEqual(pricing.overlap_seconds((5, 20), (0, 10)), 5)


class SplitTests(unittest.TestCase):
    def test_even_split(self):
        self.assertEqual(pricing.split_amount(100, [1, 1]), [50, 50])

    def test_remainder_goes_last(self):
        self.assertEqual(pricing.split_amount(100, [1, 1, 1]), [33, 33, 34])

    def test_zero_weight_share(self):
        self.assertEqual(pricing.split_amount(100, [0, 1]), [0, 100])

    def test_negative_weight(self):
        with self.assertRaises(ValueError):
            pricing.split_amount(100, [-1, 1])

    def test_zero_total_weight(self):
        with self.assertRaises(ValueError):
            pricing.split_amount(100, [0, 0])

    def test_empty_weights(self):
        with self.assertRaises(ValueError):
            pricing.split_amount(100, [])


class InvoiceTests(unittest.TestCase):
    def test_plain_lines(self):
        lines = pricing.invoice_lines([("a", 500), ("b", 500)])
        self.assertEqual(lines, [("a", 500), ("b", 500)])
        self.assertEqual(pricing.sum_lines(lines), 1000)

    def test_tax_line_added(self):
        lines = pricing.invoice_lines([("a", 1000)], tax_percent=10)
        self.assertEqual(lines[-1], ("tax", 100))
        self.assertEqual(pricing.sum_lines(lines), 1100)

    def test_zero_tax_line_omitted(self):
        lines = pricing.invoice_lines([("a", 1000)], tax_percent=0)
        self.assertEqual(len(lines), 1)

    def test_discount_line_negative(self):
        lines = pricing.invoice_lines([("a", 1000)], discount_percent=10)
        self.assertEqual(lines[-1], ("discount", -100))
        self.assertEqual(pricing.sum_lines(lines), 900)

    def test_discount_then_tax(self):
        lines = pricing.invoice_lines([("a", 1000)], tax_percent=10, discount_percent=10)
        self.assertEqual([name for name, _ in lines], ["a", "discount", "tax"])
        self.assertEqual(pricing.sum_lines(lines), 990)

    def test_negative_line_rejected(self):
        with self.assertRaises(ValueError):
            pricing.invoice_lines([("a", -1)])

    def test_tax_out_of_range(self):
        with self.assertRaises(ValueError):
            pricing.invoice_lines([("a", 1000)], tax_percent=101)


class MiscTests(unittest.TestCase):
    def test_bucket_below_first(self):
        self.assertEqual(pricing.label_bucket(500), 0)

    def test_bucket_boundary_exact(self):
        self.assertEqual(pricing.label_bucket(1000), 0)

    def test_bucket_between(self):
        self.assertEqual(pricing.label_bucket(5000), 1)

    def test_bucket_above_last(self):
        self.assertEqual(pricing.label_bucket(20000), 2)

    def test_bucket_between_thresholds(self):
        self.assertEqual(pricing.label_bucket(1500), 1)

    def test_safe_divide(self):
        self.assertEqual(pricing.safe_divide(10, 2), 5)

    def test_safe_divide_zero(self):
        self.assertEqual(pricing.safe_divide(10, 0), 0)

    def test_safe_divide_custom_fallback(self):
        self.assertEqual(pricing.safe_divide(10, 0, -1), -1)

    def test_days_between(self):
        self.assertEqual(pricing.days_between(1, 4), 3)

    def test_days_between_reversed(self):
        self.assertEqual(pricing.days_between(4, 1), 0)


if __name__ == "__main__":
    unittest.main()
