"""Words with exact positions from a PDF page.

Every coordinate in the engine is in PDF points with the origin at the page's
top-left corner, so y grows downward.

Digital pages: pypdfium2 reads the text layer. Pages with no text layer fall
back to Apple Vision OCR through the `ocrmac` package when it is installed
(macOS only); elsewhere such pages simply have no words.
"""
from dataclasses import dataclass

import math

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c

MIN_TEXT_WORDS = 3  # fewer words than this and the page is treated as an image


@dataclass
class Word:
    text: str
    x0: float
    y0: float
    x1: float
    y1: float

    @property
    def cx(self):
        return (self.x0 + self.x1) / 2

    @property
    def cy(self):
        return (self.y0 + self.y1) / 2

    @property
    def h(self):
        return self.y1 - self.y0


def page_words(page):
    """Return the words of one pypdfium2 page, in reading order of the text layer."""
    height = page.get_height()
    tp = page.get_textpage()
    words, cur = [], None
    skipped = False  # a rotated character was skipped since the last kept one
    for i in range(tp.count_chars()):
        ch = tp.get_text_range(i, 1)
        if not ch or ch.isspace() or ch == "\ufffe":
            cur = _flush(words, cur)
            continue
        if _rotated(tp, i):
            skipped = True
            continue  # diagonal watermarks and vertical margin text are never table text
        left, bottom, right, top = tp.get_charbox(i, loose=True)
        x0, y0, x1, y1 = left, height - top, right, height - bottom
        if cur is not None:
            ch_h = max(y1 - y0, cur.h, 1.0)
            same_line = abs((y0 + y1) / 2 - cur.cy) < 0.5 * ch_h
            gap = x0 - cur.x1
            # The text layer usually carries real spaces between words; a wide gap
            # with no space still splits, so text in two columns never joins.
            # Where a skipped watermark character stood between two letters, the gap
            # it leaves is a word break ("AB" + rotated "X" + "CD" is two words).
            if not same_line or gap > 0.6 * ch_h or x0 < cur.x0 - 0.5 * ch_h \
                    or (skipped and gap > 0.3 * ch_h):
                cur = _flush(words, cur)
        skipped = False
        if cur is None:
            cur = Word(ch, x0, y0, x1, y1)
        else:
            cur.text += ch
            cur.x0, cur.y0 = min(cur.x0, x0), min(cur.y0, y0)
            cur.x1, cur.y1 = max(cur.x1, x1), max(cur.y1, y1)
    _flush(words, cur)
    tp.close()
    return words


def _rotated(tp, i):
    angle = pdfium_c.FPDFText_GetCharAngle(tp.raw, i)
    if angle < 0:  # unknown
        return False
    return min(angle, 2 * math.pi - angle) > 0.05


def _flush(words, cur):
    if cur is not None and cur.text.strip():
        words.append(cur)
    return None


def ocr_words(page):
    """OCR an image-only page with Apple Vision. Returns [] where Vision is unavailable."""
    try:
        from ocrmac import ocrmac  # macOS only
    except ImportError:
        return []
    scale = 3.0
    img = page.render(scale=scale).to_pil()
    w, h = page.get_width(), page.get_height()
    out = []
    # px=False gives boxes as fractions (x, y, width, height) with y measured from the bottom.
    for text, _conf, (bx, by, bw, bh) in ocrmac.OCR(img, recognition_level="accurate").recognize():
        x0, x1 = bx * w, (bx + bw) * w
        y0, y1 = (1 - by - bh) * h, (1 - by) * h
        # Vision returns runs of text; spread a run's width over its words.
        parts = text.split()
        total = sum(len(p) for p in parts) + len(parts) - 1 or 1
        pos = 0
        for p in parts:
            a = x0 + (x1 - x0) * pos / total
            b = x0 + (x1 - x0) * (pos + len(p)) / total
            out.append(Word(p, a, y0, b, y1))
            pos += len(p) + 1
    return out


def document_words(pdf_path):
    """Words for every page: {page_no (1-based): [Word]}, plus the set of OCR'd pages."""
    doc = pdfium.PdfDocument(str(pdf_path))
    try:
        pages, ocr_pages = {}, set()
        for i in range(len(doc)):
            page = doc[i]
            words = page_words(page)
            if len(words) < MIN_TEXT_WORDS:
                ocr = ocr_words(page)
                if ocr:
                    words, _ = ocr, ocr_pages.add(i + 1)
            pages[i + 1] = words
            page.close()
        return pages, ocr_pages
    finally:
        doc.close()
