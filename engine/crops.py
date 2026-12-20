"""Page crops for the app's review cards: a strip of the page around a flagged row."""
import base64
import io

import pypdfium2 as pdfium

MAX_CROPS = 150  # a statement with more flagged rows than this needs a closer look anyway
PAD = 22.0       # points above and below the row, so the rows next to it show too
SCALE = 2.0      # sharp on Retina screens


def add_crops(result, pdf_path):
    """Give every `review` row that has none a `crop`: a PNG data URL plus the
    strip's top and bottom in PDF points from the top of the page."""
    want = [m for m in result.get("rows") or []
            if m.get("status") == "review" and "crop" not in m and m.get("page")]
    if not want:
        return result
    have = sum(1 for m in result["rows"] if "crop" in m)
    doc = pdfium.PdfDocument(str(pdf_path))
    try:
        for m in want[:max(0, MAX_CROPS - have)]:
            index = int(m["page"]) - 1
            if not 0 <= index < len(doc):
                continue
            page = doc[index]
            try:
                height = page.get_height()
                top = max(0.0, float(m.get("y0", 0)) - PAD)
                bottom = min(height, float(m.get("y1", 0)) + PAD)
                if bottom <= top:
                    continue
                # crop = points to cut from the left, bottom, right and top edges
                bitmap = page.render(scale=SCALE, crop=(0, height - bottom, 0, top))
                buf = io.BytesIO()
                bitmap.to_pil().save(buf, format="PNG", optimize=True)
                m["crop"] = {"src": "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode(),
                             "top": round(top, 1), "bottom": round(bottom, 1)}
            finally:
                page.close()
    finally:
        doc.close()
    return result
