"""Fixes from the fourth bug batch (#14 watermark gaps, #16 closing balance)."""
import unittest

from engine import verify
from engine.extract import Word
from engine.stitch import make_lines


def words(text, y=500):
    out, x = [], 50
    for t in text.split():
        out.append(Word(t, x, y, x + 6 * len(t), y + 10))
        x += 6 * len(t) + 4
    return out


def run(table, page_words):
    r = {"tables": [table], "header_rows": 1}
    verify.verify(r, {1: page_words})
    return r["verification"], [m["status"] for m in r["rows"]]


class Closing(unittest.TestCase):
    def test_whole_number_closing(self):
        hit = verify.printed_balance({1: make_lines(1, words("Closing balance 1000"))}, verify.CLOSING_RE, "us")
        self.assertEqual(str(hit[0]), "1000")
        self.assertIsNone(verify._money_after(" 2025", "us"))  # a year, not a balance

    def test_no_opening_and_no_balance_column_is_unverified_not_review(self):
        v, st = run([["Date", "Details", "Amount"], ["01/04", "A", "-10.00"], ["02/04", "B", "-5.00"]],
                    words("Closing balance 150.00"))
        self.assertEqual(st, ["unverified", "unverified"])
        self.assertIsNone(v["closing_matches"])

    def test_mismatch_after_a_good_last_row_is_a_notice(self):
        v, st = run([["Date", "Details", "Amount", "Balance"], ["01/04", "A", "-10.00", "90.00"],
                     ["02/04", "B", "-5.00", "85.00"]],
                    words("Opening balance 100.00", 400) + words("Closing balance 70.00"))
        self.assertEqual(st, ["ok", "ok"])
        self.assertEqual(v["closing_mismatch"], {"closing": "70.00", "table_end": "85.00"})
        self.assertFalse(v["reconciled"])

    def test_lowercase_dr_is_a_sign(self):
        v, _ = run([["Date", "Details", "Amount", "Balance"], ["01/04", "A", "-10.00", "90.00"],
                    ["02/04", "B", "-5.00", "85.00"]],
                   words("Opening balance 100.00", 400) + words("Closing balance 85.00 dr"))
        self.assertFalse(v["closing_matches"])


if __name__ == "__main__":
    unittest.main()
