import unittest
from pathlib import Path
from fractions import Fraction as F

import worksheet


class WorksheetTests(unittest.TestCase):
    def test_decision_flips_at_exact_threshold(self):
        pick = (F(3), F(10))
        direct = (F(15), F(8))
        for repair, expected, pick_cost in [(6, "cherry-pick", 32), (9, "tie", 36), (12, "direct-edit", 40)]:
            with self.subTest(repair=repair):
                r = worksheet.price(*pick, F(repair), *direct, F(80), F(120))
                self.assertEqual((r.max_repair, r.choice, r.pick, r.direct), (9, expected, pick_cost, 36))

    def test_negative_threshold_means_no_nonnegative_repair_budget(self):
        r = worksheet.price(F(5), F(5), F(0), F(0), F(1), F(60), F(60))
        self.assertEqual((r.max_repair, r.choice), (-9, "direct-edit"))

    def test_unequal_rates_can_make_equal_minutes_unequal_cost(self):
        r = worksheet.price(F(1), F(3), F(0), F(3), F(1), F(60), F(120))
        self.assertEqual((r.pick, r.direct, r.choice), (7, 5, "direct-edit"))

    def test_default_two_release_totals_exclude_control(self):
        with Path(__file__).with_name("worksheet-inputs.csv").open(newline="", encoding="utf-8") as f:
            rows = worksheet.read_rows(f)
        r = worksheet.portfolio([rows["release-moved"], rows["release-units"]])
        self.assertEqual(r, {"all_cherry_pick": 72, "all_direct_edit": 72, "min_by_branch": 68})
        self.assertEqual(rows["unchanged-control"].choice, "cherry-pick")

    def test_reject_invalid_assumptions(self):
        for repair, rate in [(F(-1), F(60)), (F(0), F(0))]:
            with self.subTest(repair=repair, rate=rate), self.assertRaises(ValueError):
                worksheet.price(F(1), F(1), repair, F(1), F(1), rate, F(60))


if __name__ == "__main__":
    unittest.main()
