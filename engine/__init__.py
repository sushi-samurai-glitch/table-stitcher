"""Table Stitcher extraction engine: bank statement PDF in, transaction table out."""
from pathlib import Path

__version__ = "0.1.0"


def extract_tables(pdf_path):
    """Run the whole pipeline on one PDF. Returns the dict the CLI prints as JSON."""
    from . import crops, extract, stitch, structure, verify

    pdf_path = Path(pdf_path)
    words, ocr_pages = extract.document_words(pdf_path)
    tables = structure.detect_tables(pdf_path, ocr_pages, page_count=len(words))
    result = stitch.stitch(words, tables)
    verify.verify(result, words)
    crops.add_crops(result, pdf_path)
    if ocr_pages:
        result["ocr_pages"] = sorted(ocr_pages)
    empty = [p for p, ws in words.items() if not ws]
    if empty:
        result.setdefault("warnings", []).append(
            f"pages with no text and no OCR available: {', '.join(map(str, empty))}")
    return result


def recheck(payload):
    """Re-run the balance checks on a table the user fixed in the app.

    payload: {"pdf": path, "tables": [table], "header_rows": 0|1, "rows": [row
    meta], "verification": the previous verification block}. Returns the same
    shape as extract_tables, without loading any model.
    """
    from . import crops, verify

    result = {"tables": payload.get("tables") or [], "header_rows": payload.get("header_rows", 0),
              "rows": payload.get("rows") or []}
    verify.verify(result, previous=payload.get("verification"))
    if payload.get("pdf") and Path(payload["pdf"]).is_file():
        crops.add_crops(result, payload["pdf"])  # the PDF may have been moved: skip the crops
    return result
