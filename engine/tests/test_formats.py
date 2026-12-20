"""Date, amount and column rules from the Dec 2026 bug list (#3, #4, #5)."""
import unittest

from engine import semantics, stitch


class Dates(unittest.TestCase):
    def test_accepted(self):
        for d in ["July 20th", "August 3rd", "15 Jan, 2025", "15. März 2025", "15 Okt 2025",
                  "15 Dez 2025", "15 Fév 2025", "15 Ene 2025", "Jan 15, 2025", "15/01/2025"]:
            self.assertTrue(stitch.is_date(d), d)

    def test_not_dates(self):
        for t in ["4.20", "12.50", "3rd Party", "1st", "Rent"]:
            self.assertFalse(stitch.is_date(t), t)


class Amounts(unittest.TestCase):
    def test_accepted(self):
        for a in ["1.234,56 €", "258,25 €", "100.00 USD", "1\u00a0234,56", "1\u202f234,56",
                  "100.00 CR.", "US$100.00", "CA$5.00", "€258,25", "1,234.56"]:
            self.assertTrue(stitch.is_amount(a), a)

    def test_not_amounts(self):
        for t in ["24 HRS", "Rent", "3rd Party"]:
            self.assertFalse(stitch.is_amount(t), t)

    def test_trailing_euro_reads_as_eu(self):
        self.assertEqual(semantics.number_format(["258,25 €", "12,00 €", "3,50 EUR"]), "eu")
        self.assertEqual(str(semantics.parse_amount("US$100.00", "us")), "100.00")


class FrenchColumns(unittest.TestCase):
    def test_debit_credit_without_balance(self):
        header = ["Date", "Libellé", "Débit", "Crédit"]
        body = [["02/10/2026", "CB CARREFOUR", "45,20", ""],
                ["03/10/2026", "VIR SALAIRE", "", "2 100,00"],
                ["05/10/2026", "PRLV EDF", "60,00", ""],
                ["07/10/2026", "CB SNCF", "30,65", ""]]
        roles, fmt, _ = semantics.assign_roles(header, body)
        self.assertEqual(fmt, "eu")
        self.assertIsNone(roles.balance)
        self.assertEqual((roles.debit, roles.credit), (2, 3))


class UntitledColumns(unittest.TestCase):
    def test_untitled_balance_stays_its_own_column(self):
        rows = [{"cells": ["01/10", "Coffee", "-10.00", "990.00"]},
                {"cells": ["02/10", "Pay", "500.00", "1,490.00"]}]
        header, rows = stitch.tidy_columns(["Date", "Description", "Amount", ""], rows)
        self.assertEqual(len(header), 4)
        self.assertEqual(rows[0]["cells"][2:], ["-10.00", "990.00"])

    def test_untitled_text_still_merges_left(self):
        rows = [{"cells": ["01/10", "Cafe", "Paris", "4.20"]},
                {"cells": ["02/10", "Train", "Lyon", "9.00"]}]
        header, rows = stitch.tidy_columns(["Date", "Description", "", "Amount"], rows)
        self.assertEqual(header, ["Date", "Description", "Amount"])
        self.assertEqual(rows[0]["cells"], ["01/10", "Cafe Paris", "4.20"])


if __name__ == "__main__":
    unittest.main()
