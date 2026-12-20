"""Row grouping fixes from the third bug batch (#9 title lines, #13 wrapped lines)."""
import unittest

from engine import stitch


class Line:
    def __init__(self, page, y, cells, h=9.0):
        self.page, self.y0, self.y1, self.cells = page, y, y + h, cells
        self.cy = y + h / 2
        self.text = " ".join(c for c in cells if c)


class Layout:
    date_cols, num_cols = {0}, {2, 3}
    columns = [0, 1, 2, 3]

    def anchors(self, cells):  # as stitch.Layout.anchors
        return ({0} if stitch.is_date(cells[0]) else set()) | \
               {k for k in (2, 3) if any(c.isdigit() for c in cells[k])}

    def is_txn(self, cells):
        return stitch.is_date(cells[0]) and any(stitch.is_amount(cells[k]) for k in (2, 3))


def rows_of(lines):
    header, rows = stitch.group_rows(lines, Layout())
    return header, [(r["cells"], bool(r.get("uncertain"))) for r in rows]


class WrappedLine(unittest.TestCase):  # 13
    def test_slightly_closer_to_next_row_with_its_own_description(self):
        # bac_uk2: the line is 8.1 pt from the row below and 10.9 pt from the row above.
        lines = [Line(1, 100.0, ["3 February", "Cash Withdrawal", "30.00", "39,925.50"]),
                 Line(1, 110.9, ["", "High Street, timed 17:30", "", ""]),
                 Line(1, 119.0, ["4 February", "YourJob Payment", "2,575.00", "42,500.50"])]
        _, rows = rows_of(lines)
        self.assertEqual(rows[0][0][1], "Cash Withdrawal High Street, timed 17:30")
        self.assertTrue(rows[0][1] and rows[1][1])  # both sent to review

    def test_first_description_line_above_its_date_still_moves_down(self):
        # Centred layout: the next row's own line has no description, so the line belongs below.
        lines = [Line(1, 100.0, ["01/07", "CAFE", "4.20", "95.80"]),
                 Line(1, 113.0, ["", "TRANSFER TO", "", ""]),
                 Line(1, 119.0, ["02/07", "", "1.00", "94.80"])]
        _, rows = rows_of(lines)
        self.assertEqual(rows[1][0][1], "TRANSFER TO")
        self.assertFalse(rows[0][1] or rows[1][1])


class TitleLines(unittest.TestCase):  # 9
    def test_title_above_the_column_titles_is_dropped(self):
        lines = [Line(1, 50.0, ["", "Statement of account 666405112451", "01-07-2019 To", "31-07-2019"]),
                 Line(1, 62.0, ["Date", "Particulars", "Withdrawals", "Balance"]),
                 Line(1, 74.0, ["01-07-2019", "B/F", "", "16,674.45"]),
                 Line(1, 86.0, ["02-07-2019", "SHOP", "10.00", "16,664.45"])]
        header, rows = rows_of(lines)
        self.assertEqual(header, ["Date", "Particulars", "Withdrawals", "Balance"])
        self.assertEqual([r[0][1] for r in rows], ["B/F", "SHOP"])


    def test_column_title_wrapped_onto_a_second_line(self):
        lines = [Line(1, 62.0, ["Date", "Particulars", "Reverse", "Balance"]),
                 Line(1, 70.5, ["", "", "Sweep", ""]),
                 Line(1, 82.0, ["02-07-2019", "SHOP", "10.00", "16,664.45"])]
        header, _ = rows_of(lines)
        self.assertEqual(header[2], "Reverse Sweep")


class CarriedForward(unittest.TestCase):
    def test_last_line_carried_forward_is_not_a_row(self):
        lines = [Line(1, 100.0, ["01/07", "CAFE", "4.20", "95.80"]),
                 Line(1, 112.0, ["", "Balance carried forward", "", "95.80"])]
        _, rows = rows_of(lines)
        self.assertEqual(len(rows), 1)


if __name__ == "__main__":
    unittest.main()
