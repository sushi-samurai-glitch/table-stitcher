"""A description line evenly between two rows: the engine records how to move it down."""
import unittest

from engine import stitch


class Line:
    def __init__(self, page, y, cells):
        self.page, self.y0, self.y1, self.cells = page, y, y + 8, cells
        self.cy = y + 4
        self.text = " ".join(c for c in cells if c)


class Layout:
    date_cols, num_cols = {0}, {2, 3}
    columns = [0, 1, 2, 3]

    def anchors(self, cells):
        return {k for k in (0, 2, 3) if cells[k].strip()}

    def is_txn(self, cells):
        return bool(cells[0].strip()) and any(cells[k].strip() for k in (2, 3))


class Split(unittest.TestCase):
    def test_uncertain_line_recorded(self):
        lines = [Line(1, 100, ["01/07", "CAFE", "4.20", "95.80"]),
                 Line(1, 112, ["", "REF 123", "", ""]),       # evenly between the two rows
                 Line(1, 124, ["02/07", "TRAIN", "1.00", "94.80"])]
        _, rows = stitch.group_rows(lines, Layout())
        _, rows = stitch.tidy_columns(None, rows)
        metas = [stitch._row_meta(r) for r in rows]
        self.assertEqual(rows[0]["cells"][1], "CAFE REF 123")
        self.assertTrue(metas[0]["join_uncertain"] and metas[1]["join_uncertain"])
        self.assertEqual(metas[0]["split"], {"keep": ["01/07", "CAFE", "4.20", "95.80"],
                                             "move": ["", "REF 123", "", ""]})
        self.assertNotIn("split", metas[1])


if __name__ == "__main__":
    unittest.main()
