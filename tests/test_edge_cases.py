"""Edge cases found 2026-12-22: model JSON string money crashed normalize();
discount/refund minus signs were silently dropped by the rule baseline."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from app import validate  # noqa: E402
from extract import extract_rule, normalize  # noqa: E402


class TestNormalizeStringMoney(unittest.TestCase):
    def test_dollar_string_amounts(self):
        d = validate(normalize({"merchant": "X", "date": "2026-12-01",
                                "subtotal": "$10.00", "tax": "2.53",
                                "total": "$12.53",
                                "items": [{"name": "A", "amount": "10.00"}]}))
        self.assertEqual(d["total"], 12.53)
        self.assertFalse(d["needs_review"], d["flags"])

    def test_comma_thousands_string(self):
        d = normalize({"total": "1,234.56"})
        self.assertEqual(d["total"], 1234.56)

    def test_parenthesised_negative(self):
        self.assertEqual(normalize({"total": "(5.40)"})["total"], -5.40)

    def test_junk_amount_becomes_none_not_crash(self):
        d = validate(normalize({"merchant": "X", "date": "2026-12-01",
                                "total": "N/A",
                                "items": [{"name": "A", "amount": "?"}]}))
        self.assertIsNone(d["total"])
        self.assertEqual(d["items"], [])
        self.assertTrue(d["needs_review"])  # flagged, never guessed

    def test_bool_is_not_money(self):
        self.assertIsNone(normalize({"total": True})["total"])

    def test_yyyy_slash_date_normalised(self):
        self.assertEqual(normalize({"date": "2026/12/19"})["date"], "2026-12-19")

    def test_ambiguous_date_left_for_flag(self):
        d = validate(normalize({"merchant": "X", "date": "19.12.2026",
                                "total": 5.0, "items": []}))
        self.assertIn("date_unparseable", d["flags"])


class TestRuleBaselineSigns(unittest.TestCase):
    def run_text(self, t):
        return validate(extract_rule(t))

    def test_discount_keeps_minus(self):
        e = self.run_text("SHOP\n2026-12-01\nItem A 10.00\nDiscount -2.00\n"
                          "Subtotal 8.00\nTax 0.64\nTotal 8.64\n"
                          "Cash 10.00\nChange 1.36\n")
        self.assertEqual(e["items_sum"], 8.00)
        self.assertFalse(e["needs_review"], e["flags"])

    def test_refund_all_negative(self):
        e = self.run_text("SHOP\n2026-12-01\nReturned Item -5.00\n"
                          "Subtotal -5.00\nTax -0.40\nTotal -5.40\n")
        self.assertEqual(e["total"], -5.40)
        self.assertFalse(e["needs_review"], e["flags"])

    def test_thousands_separator(self):
        e = self.run_text("BIG STORE\n2026-12-01\nTV 1,199.99\n"
                          "Subtotal 1,199.99\nTax 96.00\nTotal 1,295.99\n")
        self.assertEqual(e["total"], 1295.99)
        self.assertFalse(e["needs_review"], e["flags"])

    def test_grand_total_and_card_line_ignored(self):
        e = self.run_text("SHOP\n2026-12-01\nA 10.00\nSubtotal 10.00\n"
                          "Tax 0.80\nGrand Total 10.80\nVisa 10.80\n")
        self.assertEqual(e["total"], 10.80)
        self.assertEqual(len(e["items"]), 1)

    def test_missing_decimal_still_flagged(self):
        # GGUF sample-1 failure mode: 450 instead of 4.50
        e = validate(normalize({"merchant": "M", "date": "2026-12-20",
                                "subtotal": 1450, "tax": 1.16, "total": 15.66,
                                "items": [{"name": "Milk", "amount": 450}]}))
        self.assertTrue(any("possible_missing_decimal_point" in f
                            for f in e["flags"]))


if __name__ == "__main__":
    unittest.main()
