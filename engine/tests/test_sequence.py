"""Unit tests for sequence.py: several statements in order, and the seams between them."""
import datetime as dt
import unittest

from engine.sequence import check_sequence, parse_dates
from engine.verify import verify

HEADER = ["Date", "Description", "Paid out", "Paid in", "Balance"]


def statement(rows, header=HEADER):
    result = {"tables": [[header] + rows], "header_rows": 1, "rows": [{} for _ in rows]}
    return verify(result)


JAN = statement([["01/01/2025", "BALANCE BROUGHT FORWARD", "", "", "100.00"],
                 ["15/01/2025", "SHOP", "10.00", "", "90.00"],
                 ["28/01/2025", "SALARY", "", "50.00", "140.00"]])
FEB = statement([["01/02/2025", "BALANCE BROUGHT FORWARD", "", "", "140.00"],
                 ["14/02/2025", "RENT", "40.00", "", "100.00"]])
MAR = statement([["01/03/2025", "BALANCE BROUGHT FORWARD", "", "", "100.00"],
                 ["13/03/2025", "CAFE", "5.00", "", "95.00"]])
APR = statement([["01/04/2025", "BALANCE BROUGHT FORWARD", "", "", "95.00"],
                 ["20/04/2025", "BOOKS", "15.00", "", "80.00"]])


def named(*results):
    return [{"name": f"s{i}.pdf", "result": r} for i, r in enumerate(results)]


class Dates(unittest.TestCase):
    def test_forms(self):
        self.assertEqual(parse_dates(["2025-03-04", "15 Jan 2025", "Jan 15, 2025", "01.10.2025"]),
                         [dt.date(2025, 3, 4), dt.date(2025, 1, 15), dt.date(2025, 1, 15), dt.date(2025, 10, 1)])

    def test_day_or_month_first(self):
        self.assertEqual(parse_dates(["03/04/2025", "20/04/2025"])[0], dt.date(2025, 4, 3))
        self.assertEqual(parse_dates(["03/04/2025", "03/20/2025"])[0], dt.date(2025, 3, 4))
        self.assertEqual(parse_dates(["03/04/2025", "04/05/2025"]), [None, None])  # can't tell
        # Every day at or below 12: the part that changes from row to row is the day.
        self.assertEqual(parse_dates(["01/03/2025", "04/03/2025", "09/03/2025", "11/03/2025"])[-1],
                         dt.date(2025, 3, 11))
        self.assertEqual(parse_dates(["03/01/2025", "03/04/2025", "03/09/2025", "04/02/2025"])[-1],
                         dt.date(2025, 4, 2))

    def test_no_year(self):
        self.assertEqual(parse_dates(["09/01", "15 Jan"]), [None, None])


class Sequence(unittest.TestCase):
    def test_in_order(self):
        s = check_sequence(named(JAN, FEB, MAR))
        self.assertTrue(s["ok"])
        self.assertEqual(s["order"], [0, 1, 2])
        self.assertFalse(s["reordered"])
        self.assertEqual([x["status"] for x in s["seams"]], ["continues", "continues"])
        self.assertEqual(s["statements"][0]["closing"], "140.00")

    def test_sorted_by_date(self):
        s = check_sequence(named(MAR, JAN, FEB))
        self.assertEqual(s["order"], [1, 2, 0])
        self.assertEqual(s["ordered_by"], "date")
        self.assertTrue(s["reordered"])
        self.assertTrue(s["ok"])

    def test_missing_month(self):
        s = check_sequence(named(JAN, MAR, APR))
        self.assertFalse(s["ok"])
        gap = s["seams"][0]
        self.assertEqual((gap["from"], gap["to"], gap["status"]), (0, 1, "gap"))
        self.assertEqual(gap["difference"], "-40.00")
        self.assertIn("missing", gap["message"])
        self.assertEqual(s["seams"][1]["status"], "continues")

    def test_balances_order_without_years(self):
        strip = lambda r: statement([[c[0][:5]] + c[1:] for c in r["tables"][0][1:]])
        s = check_sequence(named(strip(MAR), strip(JAN), strip(FEB)))
        self.assertEqual(s["ordered_by"], "balance")
        self.assertEqual(s["order"], [1, 2, 0])
        self.assertTrue(s["ok"])

    def test_duplicate(self):
        s = check_sequence(named(JAN, JAN, FEB))
        self.assertEqual([x["status"] for x in s["seams"]], ["duplicate", "continues"])

    def test_overlap(self):
        late_jan = statement([["20/01/2025", "BALANCE BROUGHT FORWARD", "", "", "90.00"],
                              ["30/01/2025", "TAXI", "20.00", "", "70.00"]])
        s = check_sequence(named(JAN, late_jan))
        self.assertEqual(s["seams"][0]["status"], "overlap")

    def test_no_balances(self):
        r = statement([["01/05/2025", "SHOP", "10.00", ""]], header=HEADER[:4])
        s = check_sequence(named(APR, r))
        self.assertEqual(s["seams"][0]["status"], "unchecked")

    def test_printed_closing_wins_when_table_falls_short(self):
        # The table stops early but the statement prints its real closing balance.
        jan = statement([["01/01/2025", "BALANCE BROUGHT FORWARD", "", "", "100.00"],
                         ["15/01/2025", "SHOP", "10.00", "", "90.00"]])
        jan["verification"]["printed"]["closing"] = ["140.00", "140.00"]
        jan["verification"]["closing_matches"] = False
        self.assertTrue(check_sequence(named(jan, FEB))["ok"])

    def test_single(self):
        s = check_sequence(named(JAN))
        self.assertEqual((s["order"], s["seams"], s["ok"]), ([0], [], True))


if __name__ == "__main__":
    unittest.main()
