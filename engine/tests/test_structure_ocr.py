"""Scanned pages: tables on OCR'd pages are read without cell matching.

With cell matching on, Docling snaps its cells to the PDF's own text; a scanned
page has none, so every table came back with no columns ("no transaction table
found"). These tests check which model pass each page's tables come from; they
don't load any model.
"""
import unittest
from unittest import mock

from engine import structure


def fake_tables(pdf_path, cell_matching):
    # One table per page; cell matching leaves scanned page 2 without columns.
    cols = lambda page: [] if (cell_matching and page == 2) else [structure.Band(0, 1)] * 4
    return [structure.PageTable(page=p, x0=0, y0=10, x1=1, y1=20, columns=cols(p)) for p in (1, 2)]


class OcrPages(unittest.TestCase):
    def run_detect(self, ocr_pages, page_count):
        with mock.patch.object(structure, "_tables", side_effect=fake_tables) as m:
            out = structure.detect_tables("x.pdf", ocr_pages, page_count)
        return out, [c.args[1] for c in m.call_args_list]

    def test_digital_pdf_uses_cell_matching_only(self):
        good = lambda pdf_path, cell_matching: [
            structure.PageTable(page=p, x0=0, y0=10, x1=1, y1=20, columns=[structure.Band(0, 1)] * 4)
            for p in (1, 2)]
        with mock.patch.object(structure, "_tables", side_effect=good) as m:
            out = structure.detect_tables("x.pdf", set(), 2)
        self.assertEqual([c.args[1] for c in m.call_args_list], [True])
        self.assertEqual([t.page for t in out], [1, 2])

    def test_mixed_pdf_reads_scanned_page_without_cell_matching(self):
        out, passes = self.run_detect({2}, 2)
        self.assertEqual(sorted(passes), [False, True])
        self.assertEqual([(t.page, len(t.columns)) for t in out], [(1, 4), (2, 4)])

    def test_fully_scanned_pdf_runs_the_models_once(self):
        out, passes = self.run_detect({1, 2}, 2)
        self.assertEqual(passes, [False])
        self.assertEqual([len(t.columns) for t in out], [4, 4])


    def test_text_page_table_with_no_columns_is_read_again(self):
        def tables(pdf_path, cell_matching):
            cols = [] if cell_matching else [structure.Band(0, 1)] * 5
            return [structure.PageTable(page=1, x0=0, y0=10, x1=100, y1=200, columns=cols)]
        with mock.patch.object(structure, "_tables", side_effect=tables):
            out = structure.detect_tables("x.pdf", set(), 1)
        self.assertEqual([len(t.columns) for t in out], [5])


if __name__ == "__main__":
    unittest.main()
