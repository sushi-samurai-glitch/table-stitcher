"""Check the transaction table with the statement's own arithmetic.

Every row gets a status:

  ok          its numbers are confirmed: the previous balance plus the amounts
              since then equals the balance printed on this row (or, for a
              statement with no balance column, the printed opening balance
              plus every amount equals the printed closing balance)
  review      a check failed or a cell could not be read; the reason says which
  unverified  nothing to check it against (for example the first row of a
              statement that prints no opening balance)

Before a row is flagged, the cheap alternative is tried: an amount in the
wrong one of the debit and credit columns is moved when that makes the balance
add up. The opening and closing balances are read from the statement's text
("Opening balance", "Saldo anterior", "Closing balance", ...) when printed.
"""
import re
from decimal import Decimal

from . import semantics
from .semantics import parse_amount

OPENING_RE = re.compile(
    r"opening\s*(?:balance|saldo)|openingsaldo|beginning\s+balance|starting\s+balance|start\s+balance"
    r"|balance\s+(?:brought\s+forward|b\s*/\s*f(?:wd)?)\b|brought\s+forward|previous\s+balance"
    r"|last\s+month'?s\s+balance|alter\s+saldo|anfangssaldo|saldo\s+anterior|saldo\s+inicial"
    r"|solde\s+(?:pr[ée]c[ée]dent|initial|ant[ée]rieur|d[ée]but)|beginsaldo", re.I)
CLOSING_RE = re.compile(
    r"closing\s+balance|ending\s+balance|new\s+balance|statement\s+balance|total\s+amount\s+due"
    r"|neuer\s+saldo|endsaldo|eindsaldo|nieuw\s+saldo|saldo\s+final|solde\s+(?:au|final|fin)\b", re.I)
# "Balance carried forward" on the last page: the closing balance when nothing else
# is labelled as one (stitch.py leaves these lines out of the table).
CARRIED_RE = re.compile(r"carried\s+forward|balance\s+c\s*/\s*f(?:wd)?\b", re.I)
MONEY_RE = re.compile(
    r"\(?[-\u2212+]?\s?(?:[A-Z]{3}\s?|S\$\s?|[$£€₹¥]\s?)?\(?[-\u2212]?\d[\d,.' ]*[.,]\d{2}\)?(?:\s?(?:DR|CR|Dr|Cr|dr|cr|-))?")


# ---------------------------------------------------------------- printed balances

# A whole amount with an explicit sign ("+ 1 631"): some statements print the
# summary balances without decimals. Only used when no amount with decimals follows.
WHOLE_RE = re.compile(r"(?<![\d/.\-])[-\u2212+]\s?\d{1,3}(?:[ .,'\u00a0\u202f]\d{3})*(?![\d/.,])")


def _money_after(text, fmt):
    """The first amount in a piece of text, skipping dates."""
    for m in MONEY_RE.finditer(text):
        tok = m.group(0).strip()
        if semantics.is_date(tok.strip("()")):
            continue
        v = parse_amount(tok, fmt)
        if v is not None:
            return v, tok
    # A bare whole amount when it is all that follows the label ("Closing balance 1000").
    bare = re.fullmatch(r"\s*:?\s*([$£€₹¥]?\s?\d{1,3}(?:[,.' ]\d{3})*|[$£€₹¥]?\s?\d+)\s*", text)
    if bare and not re.fullmatch(r"(19|20)\d\d", bare.group(1).strip()):
        tok = bare.group(1).strip()
        v = parse_amount(re.sub(r"[,.' ]", "", tok), fmt)
        if v is not None:
            return v, tok
    for m in WHOLE_RE.finditer(text):
        tok = m.group(0).strip()
        v = parse_amount(tok.replace(" ", "").replace(".", "").replace(",", "").replace("'", ""), fmt)
        if v is not None:
            return v, tok
    return None


def printed_balance(page_lines, regex, fmt, last=False):
    """An amount printed next to a label, on the same line or just below it.

    Returns (Decimal, printed text) or None. With last=True the last labelled
    amount in the document wins (closing balances), else the first.
    """
    found = []
    for page in sorted(page_lines):
        lines = page_lines[page]
        for i, ln in enumerate(lines):
            m = regex.search(ln.text)
            if not m:
                continue
            hit = _money_after(ln.text[m.end():], fmt)
            if hit is None:
                # Box layouts print the value under its label.
                x0, x1 = _span_x(ln, m.start(), m.end())
                for below in lines[i + 1:i + 4]:
                    if below.y0 - ln.y1 > 3 * (ln.y1 - ln.y0):
                        break
                    near = " ".join(w.text for w in below.words if w.x1 >= x0 - 5 and w.x0 <= x1 + 40)
                    hit = _money_after(near, fmt)
                    if hit is not None:
                        break
            if hit is not None:
                found.append(hit)
                if not last:
                    return hit
    return found[-1] if found else None


def _span_x(line, start, end):
    """Left and right edge of the words covering text[start:end] of a line."""
    pos, xs = 0, []
    for w in line.words:
        a, b = pos, pos + len(w.text)
        if b > start and a < end:
            xs += [w.x0, w.x1]
        pos = b + 1
    return (min(xs), max(xs)) if xs else (line.words[0].x0, line.words[-1].x1)


# ---------------------------------------------------------------- checking

def _fmt(v):
    return None if v is None else f"{v:.2f}"


def verify(result, words_by_page=None, previous=None):
    """Add statuses to an engine result in place and return it.

    result is the dict stitch() returns; words_by_page (from extract) lets the
    opening and closing balances be read from the statement text. A re-check
    after a fix in the app has no words: it passes the first run's verification
    block as `previous`, whose column roles, number format and printed balances
    are reused, so a fix can't make the checks read the columns differently.
    """
    tables = result.get("tables") or []
    if not tables or not tables[0]:
        return result
    table = tables[0]
    header = table[0] if result.get("header_rows") else None
    body = table[1:] if header else table
    meta = result.setdefault("rows", [{} for _ in body])
    printed = (previous or {}).get("printed")
    index = (previous or {}).get("column_index")
    if index and previous.get("number_format"):
        fmt = previous["number_format"]
        roles = semantics.Roles(date=index.get("date"), desc=index.get("description"),
                                balance=index.get("balance"), amount=index.get("amount"),
                                debit=index.get("debit"), credit=index.get("credit"),
                                sign=index.get("sign", 1))
    else:
        roles, fmt, _ = semantics.assign_roles(header, body)

    page_lines = {}
    if words_by_page:
        from .stitch import make_lines
        page_lines = {p: make_lines(p, ws) for p, ws in words_by_page.items() if ws}
    if page_lines or not printed:
        opening_printed = printed_balance(page_lines, OPENING_RE, fmt)
        closing_printed = printed_balance(page_lines, CLOSING_RE, fmt, last=True)
        if closing_printed is None and page_lines:
            last_page = max(page_lines)
            closing_printed = printed_balance({last_page: page_lines[last_page]}, CARRIED_RE, fmt, last=True)
    else:
        opening_printed, closing_printed = _unpack(printed.get("opening")), _unpack(printed.get("closing"))

    n = len(body)
    status = [None] * n
    reason = [""] * n
    deltas, bals = [], []
    for i, row in enumerate(body):
        d, problem = semantics.row_delta(row, roles, fmt)
        b = None
        if roles.balance is not None and roles.balance < len(row) and row[roles.balance].strip():
            b = parse_amount(row[roles.balance], fmt)
            if b is None:
                problem = problem or f"can't read balance {row[roles.balance]!r}"
        if problem:
            status[i], reason[i] = "review", problem
        deltas.append(d)
        bals.append(b)

    notes = []
    # Opening balance: a labelled first row (Balance B/F, Opening balance) or the printed one.
    start, opening, opening_source = 0, None, None
    desc = lambda i: body[i][roles.desc] if roles.desc is not None and roles.desc < len(body[i]) else ""
    # A first row with a balance and no amount is a B/F line; one whose amount
    # couldn't be read is a transaction with a problem, not an opening balance.
    if n and (OPENING_RE.search(desc(0)) or (deltas[0] is None and bals[0] is not None
                                              and status[0] != "review")):
        opening = bals[0] if bals[0] is not None else deltas[0]
        if opening is not None:
            start, opening_source = 1, "table"
            if status[0] is None:
                status[0], reason[0] = "ok", "opening balance"
            if opening_printed and opening_printed[0] != opening:
                status[0], reason[0] = "review", f"opening balance {_fmt(opening)} differs from the printed {opening_printed[1]}"
    if opening is None and opening_printed:
        opening, opening_source = opening_printed[0], "printed"

    prev = opening
    pending = []
    for i in range(start, n):
        if status[i] == "review":
            # Unreadable row: resync on the next balance.
            pending, prev = [], (bals[i] if bals[i] is not None else None)
            continue
        if deltas[i] is None and bals[i] is None:
            status[i], reason[i] = "review", "no amount or balance on this row"
            continue
        pending.append(i)
        if bals[i] is None:
            continue
        if prev is None:
            for j in pending:
                status[j], reason[j] = "unverified", "no opening balance printed to check this row against"
        else:
            _check_segment(body, roles, deltas, prev, bals[i], pending, status, reason)
        prev, pending = bals[i], []

    # Rows after the last printed balance, and the closing balance.
    closing_ok = None
    closing_mismatch = None
    if prev is not None or roles.balance is None:
        base = prev if roles.balance is not None else opening
        assumed_zero = False
        if base is None and roles.balance is None and opening_source is None and start == 0:
            base, assumed_zero = Decimal(0), True  # no opening printed: try starting from 0
        end = None if base is None else base + sum((deltas[j] or 0) for j in pending)
        if closing_printed and end is not None:
            c, text = closing_printed
            closing_ok = end == c or (end == -c and not re.search(r"[-(]|DR|CR", text, re.I))
            if closing_ok and end != c:
                notes.append(f"closing balance printed without its sign: {text}")
            if closing_ok:
                for j in pending or ([n - 1] if n else []):
                    if status[j] in (None, "unverified"):
                        status[j], reason[j] = "ok", "adds up to the printed closing balance"
            elif assumed_zero:
                # The 0 start was a guess, so a mismatch says nothing about the rows.
                closing_ok = None
                for j in pending:
                    if status[j] is None:
                        status[j], reason[j] = "unverified", "no opening balance printed to check this row against"
            else:
                notes.append(f"closing balance {text} does not match the table ({_fmt(end)})")
                closing_mismatch = {"closing": text, "table_end": _fmt(end)}
                # Rows after the last printed balance can't be confirmed. When there are
                # none, the last row adds up itself: the gap is after it (rows missing at
                # the end), shown as a notice above the table rather than on a good row.
                for j in pending:
                    if status[j] != "review":
                        status[j], reason[j] = "review", (
                            f"the table ends at {_fmt(end)} but the statement's closing balance is {text}")
        for j in pending:
            if status[j] is None:
                status[j], reason[j] = "unverified", "no balance after this row to check it against"

    for i in range(n):
        if i < len(meta) and meta[i].get("join_uncertain") and status[i] != "review":
            status[i], reason[i] = "review", (
                "a description line sits between this row and the next and could belong to either; check which row it belongs to")
        if status[i] is None:
            status[i], reason[i] = "unverified", "nothing to check this row against"
        m = meta[i] if i < len(meta) else {}
        m.update(status=status[i], reason=reason[i], amount=_fmt(deltas[i]), balance=_fmt(bals[i]))
        if i >= len(meta):
            meta.append(m)

    counts = {s: status.count(s) for s in ("ok", "review", "unverified")}
    result["verification"] = {
        "number_format": fmt,
        "columns": roles.as_dict(header),
        "column_index": {"date": roles.date, "description": roles.desc, "balance": roles.balance,
                         "amount": roles.amount, "debit": roles.debit, "credit": roles.credit,
                         "sign": roles.sign},
        "opening_balance": _fmt(opening),
        "opening_source": opening_source,
        "closing_balance": closing_printed[1] if closing_printed else None,
        "closing_matches": closing_ok,
        "closing_mismatch": closing_mismatch,
        "reconciled": counts["review"] == 0 and counts["unverified"] == 0 and n > 0
                      and closing_mismatch is None,
        "rows": counts,
        "notes": notes,
        "printed": {"opening": _pack(opening_printed), "closing": _pack(closing_printed)},
    }
    return result


def _pack(hit):
    """(Decimal, printed text) to JSON, exactly."""
    return None if hit is None else [str(hit[0]), hit[1]]


def _unpack(packed):
    return None if not packed else (Decimal(packed[0]), packed[1])


def _check_segment(body, roles, deltas, prev, bal, seg, status, reason):
    """prev + amounts of rows seg == bal? Try a debit/credit swap before flagging."""
    total = prev + sum((deltas[j] or 0) for j in seg)
    if total == bal:
        for j in seg:
            if status[j] is None:
                status[j], reason[j] = "ok", "balance adds up"
        return
    if roles.debit is not None:
        for j in seg:
            if deltas[j] and total - 2 * deltas[j] == bal:
                row = body[j]
                width = max(roles.debit, roles.credit) + 1
                if len(row) < width:
                    row.extend([""] * (width - len(row)))  # a short row: pad before the swap
                row[roles.debit], row[roles.credit] = row[roles.credit], row[roles.debit]
                deltas[j] = -deltas[j]
                for k in seg:
                    if status[k] is None:
                        status[k], reason[k] = "ok", "balance adds up"
                reason[j] = "balance adds up after moving the amount to the other column"
                return
    diff = bal - total
    for j in seg:
        status[j] = "review"
        reason[j] = (f"balance {_fmt(bal)} does not follow from {_fmt(prev)}"
                     f" and the amounts since (off by {_fmt(diff)})")
