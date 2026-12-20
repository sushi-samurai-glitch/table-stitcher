"""Unit tests for semantics.py and verify.py: python -m unittest discover engine/tests"""
import unittest
from decimal import Decimal as D

from engine.semantics import parse_amount, number_format
from engine.verify import verify


def run(header, body, words=None):
    result = {"tables": [[header] + body], "header_rows": 1, "rows": [{} for _ in body]}
    return verify(result, words)


class ParseAmount(unittest.TestCase):
    def test_formats(self):
        cases = {"1,234.56": D("1234.56"), "(1,234.56)": D("-1234.56"), "1,234.56-": D("-1234.56"),
                 "-12.00": D("-12.00"), "316.43 DR": D("-316.43"), "204,913.55 CR": D("204913.55"),
                 "$8,032.37": D("8032.37"), "($233.93)": D("-233.93"), "GBP 2,892.12": D("2892.12"),
                 "5000": D("5000"), "DEMO 12.00": None, "": None}
        for text, want in cases.items():
            self.assertEqual(parse_amount(text), want, text)

    def test_european(self):
        self.assertEqual(parse_amount("1.105,30", "eu"), D("1105.30"))
        self.assertEqual(parse_amount("88,41-", "eu"), D("-88.41"))
        self.assertEqual(number_format(["1.105,30", "258,25", "-37,68"]), "eu")
        self.assertEqual(number_format(["1,105.30", "258.25"]), "us")


class Verify(unittest.TestCase):
    HEADER = ["Date", "Description", "Paid out", "Paid in", "Balance"]

    def test_all_ok(self):
        r = run(self.HEADER, [["01 Apr", "BALANCE BROUGHT FORWARD", "", "", "100.00"],
                              ["02 Apr", "SHOP", "10.00", "", "90.00"],
                              ["03 Apr", "SALARY", "", "50.00", "140.00"]])
        self.assertEqual([m["status"] for m in r["rows"]], ["ok", "ok", "ok"])
        self.assertTrue(r["verification"]["reconciled"])
        self.assertEqual(r["verification"]["columns"]["debit"], "Paid out")

    def test_columns_found_by_math_not_header(self):
        r = run(["Date", "Text", "A", "B", "C"], [["01", "OPEN", "", "", "100.00"],
                                                  ["02", "X", "", "10.00", "90.00"],
                                                  ["03", "Y", "5.00", "", "95.00"]])
        cols = r["verification"]["columns"]
        self.assertEqual((cols["debit"], cols["credit"], cols["balance"]), ("B", "A", "C"))

    def test_wrong_balance_flagged(self):
        r = run(self.HEADER, [["01 Apr", "OPENING BALANCE", "", "", "100.00"],
                              ["02 Apr", "SHOP", "10.00", "", "90.00"],
                              ["03 Apr", "SHOP", "10.00", "", "81.00"],
                              ["04 Apr", "SHOP", "1.00", "", "80.00"]])
        self.assertEqual([m["status"] for m in r["rows"]], ["ok", "ok", "review", "ok"])

    def test_swapped_column_fixed(self):
        body = [["01 Apr", "OPENING BALANCE", "", "", "100.00"],
                ["02 Apr", "SHOP", "10.00", "", "90.00"],
                ["03 Apr", "REFUND", "5.00", "", "95.00"],
                ["04 Apr", "SHOP", "15.00", "", "80.00"],
                ["05 Apr", "SALARY", "", "20.00", "100.00"]]
        r = run(self.HEADER, body)
        self.assertEqual([m["status"] for m in r["rows"]], ["ok"] * 5)
        self.assertEqual(r["tables"][0][3][2:4], ["", "5.00"])

    def test_no_opening_is_unverified(self):
        r = run(self.HEADER, [["02 Apr", "SHOP", "10.00", "", "90.00"],
                              ["03 Apr", "SHOP", "10.00", "", "80.00"]])
        self.assertEqual([m["status"] for m in r["rows"]], ["unverified", "ok"])

    def test_amount_column_without_balance_uses_totals(self):
        class W:
            def __init__(s, t, x0, y):
                s.text, s.x0, s.x1, s.y0, s.y1 = t, x0, x0 + 6 * len(t), y, y + 10
                s.cx, s.cy, s.h = (s.x0 + s.x1) / 2, y + 5, 10
        words = {1: [W("New", 10, 500), W("balance", 40, 500), W("14.00", 100, 500)]}
        r = run(["Date", "Description", "Amount"], [["", "PREVIOUS BALANCE", "10.00"],
                                                    ["01/07", "CAFE", "4.20"],
                                                    ["02/07", "TRAIN", "(0.20)"]], words)
        self.assertEqual([m["status"] for m in r["rows"]], ["ok", "ok", "ok"])


class Recheck(unittest.TestCase):
    """The app's re-check after a fix: same checks, printed balances carried over."""

    def test_fix_then_recheck(self):
        from engine import recheck
        header = ["Date", "Description", "Paid out", "Paid in", "Balance"]
        body = [["02 Apr", "SHOP", "10.00", "", "90.00"],
                ["03 Apr", "SHOP", "10.00", "", "81.00"]]
        printed = {"opening": ["100.00", "100.00"], "closing": ["80.00", "80.00"]}
        payload = {"tables": [[header] + body], "header_rows": 1, "rows": [{}, {"confirmed": True}],
                   "verification": {"printed": printed, "number_format": "us",
                                    "column_index": {"date": 0, "description": 1, "balance": 4,
                                                     "amount": None, "debit": 2, "credit": 3}}}
        r = recheck(payload)
        self.assertEqual([m["status"] for m in r["rows"]], ["ok", "review"])
        self.assertTrue(r["rows"][1]["confirmed"])  # the app's own keys survive
        self.assertEqual(r["verification"]["printed"], printed)
        self.assertEqual(r["verification"]["column_index"]["debit"], 2)
        body[1][4] = "80.00"  # the user edits the misread balance
        r = recheck({**payload, "tables": [[header] + body]})
        self.assertEqual([m["status"] for m in r["rows"]], ["ok", "ok"])
        self.assertTrue(r["verification"]["reconciled"])

    def test_printed_balances_round_trip(self):
        class W:
            def __init__(s, t, x0, y):
                s.text, s.x0, s.x1, s.y0, s.y1 = t, x0, x0 + 6 * len(t), y, y + 10
                s.cx, s.cy, s.h = (s.x0 + s.x1) / 2, y + 5, 10
        words = {1: [W("Opening", 10, 50), W("balance", 60, 50), W("1,000.00", 120, 50)]}
        r = run(["Date", "Description", "Amount", "Balance"],
                [["01/07", "CAFE", "-4.20", "995.80"]], words)
        self.assertEqual(r["verification"]["printed"]["opening"], ["1000.00", "1,000.00"])
        self.assertEqual(r["rows"][0]["status"], "ok")


if __name__ == "__main__":
    unittest.main()
