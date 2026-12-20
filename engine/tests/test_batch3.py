"""Fixes from the third bug batch (#7, #9, #10, #11)."""
import unittest

from engine import recheck, stitch, verify
from engine.extract import Word

PREV = {"number_format": "us", "printed": {"opening": None, "closing": None},
        "column_index": {"date": 0, "description": 1, "debit": 2, "credit": 3, "balance": 4}}


class ShortRowSwap(unittest.TestCase):  # 7
    def test_short_row_does_not_crash(self):
        r = {"tables": [[["01 Apr", "OPEN", "", "", "100.00"], ["02 Apr", "REFUND", "5.00"],
                         ["03 Apr", "SHOP", "2.00", "", "103.00"]]], "header_rows": 0}
        verify.verify(r, previous=PREV)
        self.assertEqual(r["tables"][0][1][3], "5.00")


class Totals(unittest.TestCase):  # 9
    def test_total_rows(self):
        for t in ["Page Total:", "TOTAUX DES MOUVEMENTS", "Total", "Subtotal", "Summe"]:
            self.assertTrue(stitch.TOTAL_RE.match(t), t)
        self.assertFalse(stitch.TOTAL_RE.match("Totally Fresh Ltd"))

    def test_page_marker_removed_from_a_table_line(self):
        w = lambda t, x: Word(t, x, 5.0, x + 10, 15.0)
        words = [w("Page", 400), w("26,314.45", 405), w("2", 420), w("of", 425), w("Cr", 430), w("2", 440)]
        (line,) = stitch.make_lines(2, words)
        self.assertEqual(line.text, "26,314.45 Cr")

    def test_page_word_in_a_description_stays(self):
        w = lambda t, x: Word(t, x, 5.0, x + 10, 15.0)
        (line,) = stitch.make_lines(1, [w("WEB", 10), w("PAGE", 30), w("DESIGN", 50), w("12.00", 300)])
        self.assertEqual(line.text, "WEB PAGE DESIGN 12.00")


class FirstRowUnreadable(unittest.TestCase):  # 10
    def test_not_called_opening_balance(self):
        r = {"tables": [[["01 Apr", "SHOP", "GARBAGE", "", "90.00"],
                         ["02 Apr", "CAFE", "10.00", "", "80.00"]]], "header_rows": 0}
        verify.verify(r, previous=PREV)
        self.assertIsNone(r["verification"]["opening_source"])
        self.assertEqual([m["status"] for m in r["rows"]], ["review", "ok"])


class MovedPdf(unittest.TestCase):  # 11
    def test_recheck_without_the_pdf(self):
        out = recheck({"pdf": "/no/such/file.pdf", "verification": PREV,
                       "tables": [[["01 Apr", "A", "1.00", "", "9.00"], ["02 Apr", "B", "1.00", "", "5.00"]]],
                       "rows": [{"page": 1, "y0": 10, "y1": 20}, {"page": 1, "y0": 30, "y1": 40}]})
        self.assertEqual(out["rows"][1]["status"], "review")



class Leftovers(unittest.TestCase):
    def test_closing_balance_without_decimals(self):
        self.assertEqual(str(verify._money_after(" 09/03/2011 + 1 631", "eu")[0]), "1631")
        self.assertIsNone(verify._money_after(" 31/07/2019", "eu"))
        self.assertIsNone(verify._money_after(" 2011", "eu"))  # a bare number needs a sign

    def test_carried_forward_is_closing_only_on_the_last_page(self):
        self.assertTrue(verify.CARRIED_RE.search("Balance carried forward"))
        self.assertFalse(verify.CLOSING_RE.search("Balance carried forward"))


if __name__ == "__main__":
    unittest.main()
