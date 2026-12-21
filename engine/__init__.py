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


def extract_batch(pdf_paths):
    """Read several statements, then check that they follow on from each other.

    Returns {"statements": [result or {"error": ...}, ...], "sequence": ...}
    (see engine.sequence); statements that could not be read are left out of
    the sequence check.
    """
    from .sequence import check_sequence

    results = []
    for p in pdf_paths:
        try:
            results.append(extract_tables(p))
        except Exception as e:  # one bad file must not stop the others
            results.append({"error": f"{type(e).__name__}: {e}"})
    read = [i for i, r in enumerate(results) if "error" not in r]
    seq = check_sequence([{"name": Path(pdf_paths[i]).name, "result": results[i]} for i in read])
    # Report positions in the list given, not in the list of readable ones.
    seq["order"] = [read[i] for i in seq["order"]]
    for seam in seq["seams"]:
        seam["from"], seam["to"] = read[seam["from"]], read[seam["to"]]
    summaries = [None] * len(results)
    for k, i in enumerate(read):
        summaries[i] = seq["statements"][k]
    seq["statements"] = summaries
    seq["reordered"] = seq["order"] != sorted(seq["order"])
    return {"statements": results, "sequence": seq}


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
