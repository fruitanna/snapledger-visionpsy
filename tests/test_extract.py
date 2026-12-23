import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from app import validate  # noqa: E402
from extract import extract_rule  # noqa: E402

S = Path(__file__).parent.parent / "samples"


def load(name):
    return validate(extract_rule((S / name).read_text(encoding="utf-8")))


class TestRuleBaseline(unittest.TestCase):
    def test_grocery_clean(self):
        e = load("receipt1_grocery.txt")
        self.assertEqual(e["merchant"], "SUNNY MARKET")
        self.assertEqual(e["date"], "2026-12-20")
        self.assertEqual(e["total"], 15.66)
        self.assertEqual(e["items_sum"], 14.50)
        self.assertEqual(e["category"], "groceries")
        self.assertFalse(e["needs_review"], e["flags"])

    def test_cafe_tip_not_confused_with_total(self):
        e = load("receipt2_cafe.txt")
        self.assertEqual(e["date"], "2026-12-19")  # MM/DD/YYYY normalised
        self.assertEqual(e["tip"], 2.00)
        self.assertEqual(e["total"], 12.53)
        self.assertFalse(e["needs_review"], e["flags"])

    def test_tricky_obscured_total_flagged_not_guessed(self):
        e = load("receipt3_tricky.txt")
        self.assertIsNone(e["total"])               # unreadable -> null, no guess
        self.assertEqual(e["suggested_total"], 13.50)  # subtotal+tax, for human confirm
        self.assertTrue(e["needs_review"])


if __name__ == "__main__":
    unittest.main()
