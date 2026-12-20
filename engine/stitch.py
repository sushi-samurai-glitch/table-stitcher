"""Turn page words plus model table geometry into one transaction table.

1. Pick the transaction table: the model table with the most lines that hold
   both a date and an amount. Its columns become the layout for the whole
   statement, so every page splits text at the same column positions.
2. Find the table region on every page: the model's matching tables, extended
   down over transaction lines the model left out, or, on a later page where
   the model found nothing, the lines that fit the layout.
3. Fill cells from the exact PDF words, one text line at a time.
4. Group lines into rows. A line starts a new row when it has a date and the
   current row has one, or has amounts and the current row has amounts; any
   other line (a wrapped description, a lone "CR") joins its row.
5. Drop page-break artifacts: repeated headers, "carried/brought forward"
   lines between pages and subtotal lines. Merge DR/CR-only columns into the
   amount on their left and drop empty columns.
"""
import re
import statistics

MONTHS = ("jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec"
          "|mär|mrz|mae|mai|okt|dez"            # German
          "|janv|fév|fev|avr|juin|juil|aoû|aou|déc"  # French
          "|ene|abr|ago|dic"                    # Spanish
          "|mei|maa")                           # Dutch
ORD = r"(?:st|nd|rd|th)?"  # 20th, 3rd
DATE_RE = re.compile(
    r"\d{1,2}[-/]\d{1,2}([-/]\d{2,4})?"  # 03/07, 03-07-2025 (not 4.20, an amount)
    r"|\d{1,2}\.\d{1,2}\.\d{2,4}"
    r"|\d{4}[-/.]\d{1,2}[-/.]\d{1,2}"
    rf"|\d{{1,2}}{ORD}\.?[ -]?({MONTHS})\w*\.?,?[ -]?(\d{{2,4}})?"   # 15 Jan, 2025 / 15. März 2025
    rf"|({MONTHS})\w*\.? \d{{1,2}}{ORD}(,? \d{{4}})?", re.I)          # July 20th, Jan 15, 2025
CODES = r"EUR|USD|GBP|CHF|INR|JPY|CAD|AUD|NZD|SGD|HKD|SEK|NOK|DKK|PLN|CZK|ZAR"
AMOUNT_RE = re.compile(
    r"[(\-+\u2212]?\s?([A-Z]{3}\s?|[A-Z]{1,2}\$\s?)?[$£€₹¥]?\s?[(\-]?\d[\d,.' \u00a0\u202f]*\)?"
    rf"\s?({CODES}|[$£€₹¥])?\s?((DR|CR|Dr|Cr|dr|cr)\.?|-|\+)?")
FORWARD_RE = re.compile(r"(carried|brought)\s+(forward|fwd)|\b[cb]/f\b", re.I)
TOTAL_RE = re.compile(r"^((sub[- ]?)?totals?|page\s+totals?|totaux|summe|gesamt)\b", re.I)
SUFFIX = {"DR", "CR"}


def is_date(text):
    return bool(text) and DATE_RE.fullmatch(text.strip()) is not None


def is_amount(text):
    t = text.strip()
    return bool(t) and any(c.isdigit() for c in t) and AMOUNT_RE.fullmatch(t) is not None


# ---------------------------------------------------------------- lines

class Line:
    def __init__(self, page, words):
        self.page = page
        self.words = sorted(words, key=lambda w: w.x0)
        self.y0 = min(w.y0 for w in words)
        self.y1 = max(w.y1 for w in words)
        self.cells = None  # list of str, filled by assign()

    @property
    def cy(self):
        return (self.y0 + self.y1) / 2

    @property
    def text(self):
        return " ".join(w.text for w in self.words)


def make_lines(page, words):
    lines = []
    for w in sorted(words, key=lambda w: (w.cy, w.x0)):
        for ln in reversed(lines[-3:]):
            overlap = min(ln.y1, w.y1) - max(ln.y0, w.y0)
            if overlap > 0.5 * min(ln.y1 - ln.y0, w.h):
                ln.words.append(w)
                ln.y0, ln.y1 = min(ln.y0, w.y0), max(ln.y1, w.y1)
                break
        else:
            lines.append(Line(page, [w]))
    for ln in lines:
        ln.words.sort(key=lambda w: w.x0)
        _drop_page_mark(ln)
    return [ln for ln in lines if ln.words]


PAGE_WORD = re.compile(r"page|seite|página|pagina|blad", re.I)


def _drop_page_mark(line):
    """Remove a "Page 2 of 2" marker whose words got mixed into a table line."""
    ws = line.words
    for i, w in enumerate(ws):
        if not PAGE_WORD.fullmatch(w.text):
            continue
        # Page, then N, then "of" (or "/"), then M, possibly with other words in between.
        want, picked = [r"\d+", r"of|von|de|van|/", r"\d+"], [i]
        for j in range(i + 1, len(ws)):
            if want and re.fullmatch(want[0], ws[j].text, re.I):
                picked.append(j)
                want.pop(0)
        if not want:
            line.words = [w for k, w in enumerate(ws) if k not in picked]
            line.y0 = min((w.y0 for w in line.words), default=line.y0)
            line.y1 = max((w.y1 for w in line.words), default=line.y1)
            return


def assign(line, columns):
    """Split a line's words into the layout's columns by horizontal position."""
    cells = [[] for _ in columns]
    for w in line.words:
        best, dist = 0, None
        for k, c in enumerate(columns):
            d = 0 if c.lo <= w.cx <= c.hi else min(abs(w.cx - c.lo), abs(w.cx - c.hi))
            if dist is None or d < dist:
                best, dist = k, d
        cells[best].append(w.text)
    return [" ".join(c) for c in cells]


def inside(line, box, pad=2.0):
    return (box.x0 - pad <= min(w.cx for w in line.words) and max(w.cx for w in line.words) <= box.x1 + pad
            and box.y0 - pad <= line.cy <= box.y1 + pad)


# ---------------------------------------------------------------- layout

class Layout:
    def __init__(self, columns):
        self.columns = columns
        self.date_cols = set()
        self.num_cols = set()
        self.x0 = columns[0].lo
        self.x1 = columns[-1].hi

    def type_columns(self, lines):
        for k in range(len(self.columns)):
            vals = [ln.cells[k] for ln in lines if ln.cells[k].strip()]
            if len(vals) < 2:
                continue
            dates = sum(is_date(v) for v in vals) / len(vals)
            nums = sum(is_amount(v) for v in vals) / len(vals)
            if dates >= 0.6:
                self.date_cols.add(k)
            elif nums >= 0.6:
                self.num_cols.add(k)

    def anchors(self, cells):
        """Columns where this line carries a date or an amount."""
        return {k for k in self.date_cols if is_date(cells[k])} | \
               {k for k in self.num_cols if any(c.isdigit() for c in cells[k])}

    def is_txn(self, cells):
        return any(is_date(cells[k]) for k in self.date_cols) and \
               any(is_amount(cells[k]) for k in self.num_cols)

    def fits(self, line, pad=15.0):
        return self.x0 - pad <= line.words[0].x0 and line.words[-1].x1 <= self.x1 + pad


def txn_score(table, lines):
    """How many lines inside this model table look like transactions."""
    layout = Layout(table.columns)
    inner = [ln for ln in lines if inside(ln, table)]
    for ln in inner:
        ln.cells = assign(ln, table.columns)
    layout.type_columns(inner)
    if not layout.date_cols or not layout.num_cols:
        return 0
    return sum(layout.is_txn(ln.cells) for ln in inner)


def columns_match(table, layout):
    """True when most of a table's columns sit over columns of the layout."""
    hits = 0
    for c in table.columns:
        for m in layout.columns:
            if min(c.hi, m.hi) - max(c.lo, m.lo) > 0:
                hits += 1
                break
    return hits >= max(2, 0.6 * len(table.columns))


# ---------------------------------------------------------------- regions

def region_lines(page_lines, tables, layout, first_page, unstructured=()):
    """Ordered lines of the transaction table on every page.

    `unstructured` are tables the model located but could not split into
    columns; they mark the region on pages with no matching table.
    """
    out = []
    for page in sorted(page_lines):
        lines = page_lines[page]
        for ln in lines:
            ln.cells = assign(ln, layout.columns)
        mine = [t for t in tables if t.page == page]
        picked = []
        for t in sorted(mine, key=lambda t: t.y0):
            picked += [ln for ln in lines if inside(ln, t) and ln not in picked]
        if not picked and page > first_page:
            for t in (t for t in unstructured if t.page == page):
                picked += [ln for ln in lines if inside(ln, t) and ln not in picked]
            picked.sort(key=lambda ln: ln.y0)
        if not picked and page > first_page:
            # The model missed this page: start at the first line that fits the layout.
            seed = next((ln for ln in lines if layout.fits(ln) and layout.is_txn(ln.cells)), None)
            if seed is not None:
                picked = [seed]
        if not picked:
            continue
        if page == first_page:
            picked = _extend_up(picked, lines, layout)
        picked = _extend_down(picked, lines, layout)
        out += _trim_tail(picked, layout)
    return out


def _pitch(lines):
    gaps = [b.y0 - a.y0 for a, b in zip(lines, lines[1:]) if b.y0 > a.y0]
    return statistics.median(gaps) if gaps else 12.0


def _extend_up(picked, lines, layout):
    """Take in a header line the model left just above its table."""
    pitch = _pitch(picked) if len(picked) > 2 else _pitch(lines)
    first = min(picked, key=lambda ln: ln.y0)
    above = [ln for ln in lines if ln.y1 <= first.y0 + 1 and ln not in picked]
    ln = max(above, key=lambda ln: ln.y0, default=None)
    if ln is not None and first.y0 - ln.y0 <= 2.5 * pitch and layout.fits(ln) and _header_like(ln):
        picked.insert(0, ln)
    return picked


def _header_like(line):
    """Column titles: short text in two or more columns and no digits outside brackets."""
    if re.search(r"\d", re.sub(r"\(.*?\)", "", line.text)):
        return False
    filled = [c for c in line.cells if c.strip()]
    return len(filled) >= 2 and all(len(c.split()) <= 4 for c in filled)


def _extend_down(picked, lines, layout):
    pitch = _pitch(picked) if len(picked) > 2 else _pitch(lines)
    last = max(picked, key=lambda ln: ln.y0)
    pending = []
    for ln in lines:
        if ln.y0 <= last.y0 or ln in picked:
            continue
        prev = pending[-1] if pending else last
        if ln.y0 - prev.y0 > 2.2 * pitch or not layout.fits(ln):
            break
        pending.append(ln)
        if layout.anchors(ln.cells):
            picked += pending
            pending = []
            last = ln
    return sorted(picked, key=lambda ln: ln.y0)


def _trim_tail(lines, layout):
    """Drop lines after the last transaction line unless they look like a wrapped description."""
    last = max((i for i, ln in enumerate(lines) if layout.anchors(ln.cells)), default=None)
    if last is None:
        return lines
    keep = lines[: last + 1]
    pitch = _pitch(lines)
    for ln in lines[last + 1:]:
        filled = {k for k, c in enumerate(ln.cells) if c.strip()}
        if ln.y0 - keep[-1].y0 > 1.6 * pitch or filled & (layout.date_cols | layout.num_cols):
            break
        keep.append(ln)
    return keep


# ---------------------------------------------------------------- rows

def group_rows(lines, layout):
    """Lines to rows. Returns (header cells or None, [row dict])."""
    width = len(layout.columns)
    header_lines, rows, cur, carry = [], [], None, []
    page_start = True
    prev_page = None
    uncertain_next = False
    titles = _title_lines(lines, layout)
    for i, ln in enumerate(lines):
        if i in titles:
            continue
        if ln.page != prev_page:
            page_start, prev_page = True, ln.page
        anchors = layout.anchors(ln.cells)
        if cur is not None and _is_forward(ln, layout):
            continue  # balance carried/brought forward (verify reads the last one as the closing)
        if cur is None and not anchors:
            if not _header_like(ln) and _belongs_below(lines, i, layout):
                carry.append(ln)  # first line of a description printed above its date
            else:
                header_lines.append(ln)
            continue
        if page_start and not anchors and _is_header_repeat(ln, header_lines):
            continue
        if anchors:
            page_start = False
        elif _belongs_below(lines, i, layout) and not _carry_is_close(lines, i, layout):
            carry.append(ln)
            continue
        elif _join_is_close(lines, i, layout) or _belongs_below(lines, i, layout):
            # Evenly spaced, or only a little closer to a row below that already has
            # its own description: keep it with the row above (a wrapped description
            # usually continues its own row) and send the pair to review.
            cur["uncertain"] = uncertain_next = True
            if "split_keep" not in cur:
                # Remember the row without this line, so the review card can move it down.
                cur["split_keep"], cur["split_move"] = list(cur["cells"]), [""] * width
        if cur is None or _starts_row(anchors, cur["filled"], layout):
            if cur is not None:
                rows.append(cur)
            first = carry[0] if carry else ln
            cur = {"cells": [""] * width, "filled": set(), "page": first.page, "y0": first.y0, "y1": ln.y1}
            if uncertain_next:
                cur["uncertain"], uncertain_next = True, False
        for part in carry + [ln]:
            for k, c in enumerate(part.cells):
                if c.strip():
                    cur["cells"][k] = f"{cur['cells'][k]} {c}".strip()
                    if "split_move" in cur:
                        cur["split_move"][k] = f"{cur['split_move'][k]} {c}".strip()
        carry = []
        cur["filled"] |= anchors
        cur["y1"] = max(cur["y1"], ln.y1)
    if cur is not None:
        rows.append(cur)
    header = _header(header_lines, width)
    return header, _drop_artifacts(rows, layout)


def _starts_row(anchors, filled, layout):
    """A row holds one date and one line of amounts; a second of either starts the next row."""
    if anchors & filled & layout.date_cols:
        return True
    return bool(anchors & layout.num_cols) and bool(filled & layout.num_cols)


def _belongs_below(lines, i, layout):
    """True when an undated line sits closer to the transaction line below it.

    Some banks centre the date and amounts on a multi-line description, so the
    description's first line is printed above the line that holds the date.
    """
    if i + 1 >= len(lines) or i == 0:
        return False
    prev, ln, nxt = lines[i - 1], lines[i], lines[i + 1]
    if nxt.page != ln.page or not layout.anchors(nxt.cells):
        return False
    d_next = nxt.cy - ln.cy
    d_prev = ln.cy - prev.cy if prev.page == ln.page else float("inf")
    return d_next < d_prev - 0.15 * (ln.y1 - ln.y0)


def _carry_is_close(lines, i, layout):
    """True when an undated line is only a little closer to the row below, and that
    row's own line already carries a description: then it may just as well be the
    end of the description above (bac_uk2: 8.1 pt below vs 10.9 pt above)."""
    prev, ln, nxt = lines[i - 1], lines[i], lines[i + 1]
    if prev.page != ln.page:
        return False
    anchor_cols = layout.date_cols | layout.num_cols
    has_text = any(c.strip() for k, c in enumerate(nxt.cells) if k not in anchor_cols)
    margin = (ln.cy - prev.cy) - (nxt.cy - ln.cy)
    return has_text and margin <= 0.35 * (ln.y1 - ln.y0)


def _title_lines(lines, layout):
    """Lines above the column titles, before the first transaction: a statement
    title the model took into its table ("Statement of transactions ... 01-07-2019
    To 31-07-2019"). Its digits would otherwise start a bogus first row."""
    first_txn = next((i for i, ln in enumerate(lines) if layout.is_txn(ln.cells)), len(lines))
    last_header = max((i for i in range(first_txn) if _header_like(lines[i])), default=-1)
    return {i for i in range(last_header) if not _header_like(lines[i])}


def _join_is_close(lines, i, layout):
    """True when an undated line sits about as close to the row below as to the row above."""
    if i + 1 >= len(lines) or i == 0:
        return False
    prev, ln, nxt = lines[i - 1], lines[i], lines[i + 1]
    if nxt.page != ln.page or prev.page != ln.page or not layout.anchors(nxt.cells):
        return False
    return abs((nxt.cy - ln.cy) - (ln.cy - prev.cy)) <= 0.1 * (ln.y1 - ln.y0)


def _tokens(text):
    return set(re.findall(r"\w+", text.lower()))


def _is_header_repeat(line, header_lines):
    if not header_lines or any(c.isdigit() for c in line.text):
        return False
    return _tokens(line.text) <= _tokens(" ".join(h.text for h in header_lines))


def _header(header_lines, width):
    """Column titles from the lines above the first row.

    The block ends at the last line that looks like column titles, plus a
    title line printed tight above it; lines between it and the first row (a
    card holder's name, a section title) and lines further up are left out.
    """
    idx = max((i for i, ln in enumerate(header_lines) if _header_like(ln)), default=None)
    if idx is None:
        return None
    block = [header_lines[idx]]
    for ln in reversed(header_lines[:idx]):  # a title split over two lines
        if ln.page != block[0].page or block[0].y0 - ln.y1 > 0.6 * (ln.y1 - ln.y0) \
                or re.search(r"\d", ln.text):
            break
        block.insert(0, ln)
    for ln in header_lines[idx + 1:]:  # a title wrapped onto a second line ("Reverse / Sweep")
        last = block[-1]
        if ln.page != last.page or ln.y0 - last.y1 > 0.6 * (ln.y1 - ln.y0) \
                or re.search(r"\d", ln.text):
            break
        block.append(ln)
    cells = [""] * width
    for ln in block:
        for k, c in enumerate(ln.cells):
            if c.strip():
                cells[k] = f"{cells[k]} {c}".strip()
    return cells


def _is_forward(line, layout):
    """An undated "balance carried/brought forward" line."""
    return not any(is_date(line.cells[k]) for k in layout.date_cols) and FORWARD_RE.search(line.text)


def _drop_artifacts(rows, layout):
    out = []
    for r in rows:
        dated = any(r["cells"][k].strip() for k in layout.date_cols)
        if not dated and any(TOTAL_RE.match(r["cells"][k].strip()) for k in range(len(r["cells"]))):
            continue
        out.append(r)
    return out


# ---------------------------------------------------------------- columns

def _cell_lists(r):
    """The row's cells plus its split parts (see group_rows), which change shape together."""
    return [r[key] for key in ("cells", "split_keep", "split_move") if key in r]


def tidy_columns(header, rows):
    """Merge DR/CR-only and untitled columns into their left neighbour; drop empty columns."""
    width = len(rows[0]["cells"]) if rows else 0
    k = width - 1
    while k >= 1:
        vals = [r["cells"][k].strip() for r in rows if r["cells"][k].strip()]
        if vals and all(v.upper() in SUFFIX for v in vals):
            for r in rows:
                for cells in _cell_lists(r):
                    a, b = cells[k - 1].strip(), cells[k].strip()
                    cells[k - 1] = f"{a} {b}".strip() if b else a
                    del cells[k]
            if header:
                a, b = header[k - 1], header[k]
                header[k - 1] = f"{a} {b}".strip() if b and b != a else a
                del header[k]
        k -= 1
    if header and sum(1 for h in header if h.strip()) >= 2:
        # A column with no title is part of the titled column on its left
        # (the model split a description into city and country, for example).
        for k in range(len(header) - 1, 0, -1):
            vals = [r["cells"][k].strip() for r in rows if r["cells"][k].strip()]
            if vals and all(is_amount(v) for v in vals):
                continue  # untitled amounts (a balance, say) are a column of their own
            if not header[k].strip():
                for r in rows:
                    for cells in _cell_lists(r):
                        a, b = cells[k - 1].strip(), cells[k].strip()
                        cells[k - 1] = f"{a} {b}".strip()
                        del cells[k]
                del header[k]
    width = len(rows[0]["cells"]) if rows else 0
    empty = [k for k in range(width) if not any(r["cells"][k].strip() for r in rows)
             and not (header and header[k].strip())]
    for k in reversed(empty):
        for r in rows:
            for cells in _cell_lists(r):
                del cells[k]
        if header:
            del header[k]
    return header, rows


# ---------------------------------------------------------------- entry

def _row_meta(r):
    m = {"page": r["page"], "y0": round(r["y0"], 1), "y1": round(r["y1"], 1)}
    if r.get("uncertain"):
        m["join_uncertain"] = True
    if "split_keep" in r and any(c.strip() for c in r["split_move"]):
        # The row as it would be without the uncertain line, and that line (plus any
        # line after it) on its own: the review card's "move to the next row" fix.
        m["split"] = {"keep": r["split_keep"], "move": r["split_move"]}
    return m


def stitch(words_by_page, page_tables):
    """Build the statement's transaction table. Returns a dict for the CLI's JSON."""
    page_lines = {p: make_lines(p, ws) for p, ws in words_by_page.items() if ws}
    candidates = [t for t in page_tables if len(t.columns) >= 3 and t.page in page_lines]
    scored = [(txn_score(t, page_lines[t.page]), t) for t in candidates]
    scored = [(s, t) for s, t in scored if s > 0]
    if not scored:
        return {"tables": [], "warnings": ["no transaction table found"]}
    _, main = max(scored, key=lambda st: (st[0], -st[1].page))
    layout = Layout(main.columns)
    tables = [t for s, t in scored if columns_match(t, layout)]
    first_page = min(t.page for t in tables)

    # Type columns from every matching region, then collect the full table.
    sample = []
    for t in tables:
        for ln in page_lines[t.page]:
            if inside(ln, t):
                ln.cells = assign(ln, layout.columns)
                sample.append(ln)
    layout.type_columns(sample)
    if not layout.date_cols and not layout.num_cols:
        return {"tables": [], "warnings": ["could not type the table's columns"]}

    span = layout.x1 - layout.x0
    unstructured = [t for t in page_tables if len(t.columns) < 3 and t.page in page_lines
                    and min(t.x1, layout.x1) - max(t.x0, layout.x0) > 0.7 * span]
    lines = region_lines(page_lines, tables, layout, first_page, unstructured)
    header, rows = group_rows(lines, layout)
    header, rows = tidy_columns(header, rows)

    table = ([header] if header else []) + [r["cells"] for r in rows]
    return {
        "tables": [table],
        "header_rows": 1 if header else 0,
        "rows": [_row_meta(r) for r in rows],
        "warnings": [],
    }
