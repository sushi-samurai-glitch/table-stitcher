"""Table regions and column layout from Docling's TableFormer.

The model is used only for geometry: where each table is on the page, where
its columns and rows are, and which rows are headers. Cell text never comes
from the model; stitch.py fills cells from the exact words of extract.py.

Docling runs fully offline. Models are read from TABLE_STITCHER_MODELS (a
Docling artifacts folder) when it is set, otherwise from the local Hugging
Face cache; the network is never used.
"""
import os
from dataclasses import dataclass, field
from pathlib import Path

os.environ.setdefault("HF_HUB_OFFLINE", "1")  # never download at runtime


@dataclass
class Band:
    lo: float  # left (columns) or top (rows)
    hi: float  # right or bottom


@dataclass
class PageTable:
    page: int
    x0: float
    y0: float
    x1: float
    y1: float
    columns: list = field(default_factory=list)  # Band per column, left to right
    rows: list = field(default_factory=list)  # Band per row, top to bottom
    header_rows: int = 0


_converters = {}


def _get_converter(cell_matching=True):
    """Docling converter. cell_matching=True snaps the model's cells to the PDF's own
    text cells; an image-only page has none, so OCR'd pages need it off, or every
    table comes back with no columns."""
    if cell_matching not in _converters:
        from docling.backend.pypdfium2_backend import PyPdfiumDocumentBackend
        from docling.datamodel.base_models import InputFormat
        from docling.datamodel.pipeline_options import (PdfPipelineOptions, TableFormerMode,
                                                        TableStructureOptions)
        from docling.document_converter import DocumentConverter, PdfFormatOption

        models = os.environ.get("TABLE_STITCHER_MODELS")
        opts = PdfPipelineOptions(do_ocr=False, do_table_structure=True,
                                  artifacts_path=Path(models) if models else None)
        opts.table_structure_options = TableStructureOptions(do_cell_matching=cell_matching,
                                                             mode=TableFormerMode.ACCURATE)
        # The pypdfium2 backend renders pages the same way on every platform;
        # the default docling-parse renderer produced pages the layout model
        # could not read on Linux.
        _converters[cell_matching] = DocumentConverter(format_options={
            InputFormat.PDF: PdfFormatOption(pipeline_options=opts, backend=PyPdfiumDocumentBackend)})
    return _converters[cell_matching]


def detect_tables(pdf_path, ocr_pages=(), page_count=None):
    """Run the layout and table-structure models. Returns [PageTable].

    ocr_pages: pages (1-based) whose words came from OCR. Their tables are read
    without cell matching (see _get_converter); other pages keep it on.
    page_count: total pages, so a fully scanned PDF runs the models only once.
    """
    ocr_pages = set(ocr_pages)
    out = []
    if not ocr_pages or page_count is None or len(ocr_pages) < page_count:
        out += [t for t in _tables(pdf_path, True) if t.page not in ocr_pages]
    # Cell matching can also drop every cell of a table on a text page. Those
    # tables are read again without it, like the tables on OCR'd pages.
    lost = [t for t in out if not t.columns]
    if ocr_pages or lost:
        loose = _tables(pdf_path, False)
        out = [_same_table(t, loose) if not t.columns else t for t in out]
        out += [t for t in loose if t.page in ocr_pages]
        out.sort(key=lambda t: (t.page, t.y0))
    return out


def _same_table(table, others):
    """The table in others that covers most of table's box (same page), else table."""
    def overlap(o):
        w = min(table.x1, o.x1) - max(table.x0, o.x0)
        h = min(table.y1, o.y1) - max(table.y0, o.y0)
        area = (table.x1 - table.x0) * (table.y1 - table.y0)
        return w * h / area if w > 0 and h > 0 and area > 0 else 0
    best = max((o for o in others if o.page == table.page), key=overlap, default=None)
    return best if best is not None and overlap(best) > 0.5 else table


def _tables(pdf_path, cell_matching):
    doc = _get_converter(cell_matching).convert(str(pdf_path)).document
    out = []
    for t in doc.tables:
        if not t.prov:
            continue
        prov = t.prov[0]
        page_h = doc.pages[prov.page_no].size.height
        box = prov.bbox.to_top_left_origin(page_h)
        pt = PageTable(page=prov.page_no, x0=box.l, y0=box.t, x1=box.r, y1=box.b)
        cols, rows = {}, {}
        header_rows = set()
        all_rows = set()
        for c in t.data.table_cells:
            all_rows.add(c.start_row_offset_idx)
            if c.column_header:
                header_rows.add(c.start_row_offset_idx)
            if c.bbox is None:
                continue
            b = c.bbox.to_top_left_origin(page_h)
            if c.end_col_offset_idx - c.start_col_offset_idx == 1:
                _widen(cols, c.start_col_offset_idx, b.l, b.r)
            if c.end_row_offset_idx - c.start_row_offset_idx == 1:
                _widen(rows, c.start_row_offset_idx, b.t, b.b)
        pt.columns = [cols[k] for k in sorted(cols)]
        pt.rows = [rows[k] for k in sorted(rows)]
        # Header rows are the leading rows the model marks as column headers.
        n = 0
        while n in header_rows:
            n += 1
        pt.header_rows = n
        out.append(pt)
    return out


def _widen(bands, k, lo, hi):
    b = bands.get(k)
    if b is None:
        bands[k] = Band(lo, hi)
    else:
        b.lo, b.hi = min(b.lo, lo), max(b.hi, hi)
