"""Check that several statements of one account follow on from each other.

Given the engine results of several statements (each one already read and
checked on its own), put them in order and check each seam between them:
the closing balance of one statement must be the opening balance of the next.

  continues   the next statement opens at this one's closing balance
  gap         it doesn't: a statement may be missing, or they belong to
              different accounts
  overlap     the next statement starts before this one ends
  duplicate   the same statement twice
  unchecked   a balance or date is missing, so there is nothing to compare

Order: by the transaction dates when every statement has dates with a year;
otherwise by following the balances (a statement whose opening balance is
another one's closing balance comes right after it), then the order given.

Everything is Decimal, so a seam matches exactly to the cent or not at all.
"""
import datetime as dt
import re
from decimal import Decimal, InvalidOperation

MONTH_NUMBERS = {
    "jan": 1, "ene": 1, "janv": 1,
    "feb": 2, "fév": 2, "fev": 2,
    "mar": 3, "mär": 3, "mrz": 3, "mae": 3, "maa": 3,
    "apr": 4, "avr": 4, "abr": 4,
    "may": 5, "mai": 5, "mei": 5,
    "jun": 6, "juin": 6,
    "jul": 7, "juil": 7,
    "aug": 8, "ago": 8, "aoû": 8, "aou": 8,
    "sep": 9, "sept": 9,
    "oct": 10, "okt": 10,
    "nov": 11,
    "dec": 12, "dez": 12, "dic": 12, "déc": 12,
}
_MONTH_ALT = "|".join(sorted(MONTH_NUMBERS, key=len, reverse=True))
_ISO = re.compile(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})")
_NUMERIC = re.compile(r"(\d{1,2})([-/.])(\d{1,2})\2(\d{2}|\d{4})")
_DAY_MONTH = re.compile(rf"(\d{{1,2}})(?:st|nd|rd|th)?\.?[ -]?({_MONTH_ALT})\w*\.?,?[ -]?(\d{{4}}|\d{{2}})", re.I)
_MONTH_DAY = re.compile(rf"({_MONTH_ALT})\w*\.? (\d{{1,2}})(?:st|nd|rd|th)?,? (\d{{4}})", re.I)


# ---------------------------------------------------------------- dates

def _year(text):
    y = int(text)
    return y + 2000 if y < 100 else y


def _date(y, m, d):
    try:
        return dt.date(y, m, d)
    except ValueError:
        return None


def parse_dates(texts):
    """Dates with a year from one statement's date column, or None for each.

    "03/04/2025" is read day first or month first, whichever fits every date
    in the column (a day above 12 decides it). When both fit, the column is
    ambiguous and its numeric dates are not used. A date without a year is not
    used either: it can't place a statement among others.
    """
    numeric = []
    for t in texts:
        m = _NUMERIC.fullmatch(t.strip()) if t else None
        if m:
            numeric.append((int(m.group(1)), int(m.group(3)), m.group(2)))
    day_first = None
    if numeric:
        if any(a > 12 for a, _, _ in numeric):
            day_first = True
        elif any(b > 12 for _, b, _ in numeric):
            day_first = False
        elif all(sep == "." for _, _, sep in numeric):
            day_first = True  # 01.10.2025: dotted dates are day first everywhere they are used
        else:
            # A statement covers a month or so: the day changes from row to row,
            # the month hardly. 03/03, 04/03, 05/03 ... is day first.
            days_a, days_b = len({a for a, _, _ in numeric}), len({b for _, b, _ in numeric})
            if days_a != days_b and max(days_a, days_b) >= 3 and min(days_a, days_b) <= 2:
                day_first = days_a > days_b

    out = []
    for t in texts:
        t = (t or "").strip()
        d = None
        if m := _ISO.fullmatch(t):
            d = _date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        elif m := _NUMERIC.fullmatch(t):
            if day_first is not None:
                a, b = int(m.group(1)), int(m.group(3))
                d = _date(_year(m.group(4)), b, a) if day_first else _date(_year(m.group(4)), a, b)
        elif m := _DAY_MONTH.fullmatch(t):
            d = _date(_year(m.group(3)), MONTH_NUMBERS[m.group(2).lower()], int(m.group(1)))
        elif m := _MONTH_DAY.fullmatch(t):
            d = _date(int(m.group(3)), MONTH_NUMBERS[m.group(1).lower()], int(m.group(2)))
        out.append(d)
    return out


# ---------------------------------------------------------------- one statement

def _dec(text):
    if text is None:
        return None
    try:
        return Decimal(str(text))
    except InvalidOperation:
        return None


def _fmt(v):
    return None if v is None else f"{v:,.2f}"


def summarize(result):
    """Opening and closing balance and date range of one engine result."""
    tables = result.get("tables") or []
    table = tables[0] if tables else []
    header_rows = 1 if result.get("header_rows") else 0
    body = table[header_rows:]
    rows = result.get("rows") or []
    ver = result.get("verification") or {}
    amounts = [_dec(r.get("amount")) for r in rows]
    balances = [_dec(r.get("balance")) for r in rows]

    opening = _dec(ver.get("opening_balance"))
    if opening is None:
        # No opening printed: the first row with both numbers gives it.
        for a, b in zip(amounts, balances):
            if b is not None:
                if a is not None:
                    opening = b - a
                break

    # Where the table ends: the last balance plus any amounts after it.
    end = None
    last_bal = max((i for i, b in enumerate(balances) if b is not None), default=None)
    if last_bal is not None:
        end = balances[last_bal] + sum((a or 0) for a in amounts[last_bal + 1:])
    elif opening is not None and any(a is not None for a in amounts):
        end = opening + sum((a or 0) for a in amounts)

    printed = (ver.get("printed") or {}).get("closing")
    closing = end
    if printed and ver.get("closing_matches") is not True:
        # The statement prints its closing balance and the table doesn't reach it:
        # the printed figure is what the next statement must open with.
        closing = _dec(printed[0])
    elif closing is None and printed:
        closing = _dec(printed[0])

    dates = []
    k = (ver.get("column_index") or {}).get("date")
    if k is not None:
        dates = [d for d in parse_dates([r[k] if k < len(r) else "" for r in body]) if d]
    return {
        "opening": opening,
        "closing": closing,
        "first_date": min(dates) if dates else None,
        "last_date": max(dates) if dates else None,
        "rows": len(body),
        "fingerprint": tuple(tuple(c.strip() for c in r) for r in body),
    }


# ---------------------------------------------------------------- order and seams

def _order(sums):
    n = len(sums)
    if n and all(s["first_date"] for s in sums):
        return sorted(range(n), key=lambda i: (sums[i]["first_date"], sums[i]["last_date"], i)), "date"

    # Follow the balances: i -> j when i closes where j opens.
    nxt, has_prev = {}, set()
    for i in range(n):
        c = sums[i]["closing"]
        if c is None:
            continue
        for j in range(n):
            if j != i and j not in has_prev and sums[j]["opening"] == c and not _same(sums[i], sums[j]):
                nxt[i] = j
                has_prev.add(j)
                break
    if not nxt:
        return list(range(n)), "input"
    heads = [i for i in range(n) if i not in has_prev]
    order, seen = [], set()

    def head_key(i):
        d = sums[i]["first_date"]
        return (d is None, d or dt.date.min, i)

    for h in sorted(heads, key=head_key):
        i = h
        while i is not None and i not in seen:
            order.append(i)
            seen.add(i)
            i = nxt.get(i)
    order += [i for i in range(n) if i not in seen]  # a loop of balances: keep the given order
    return order, "balance"


def _same(a, b):
    return a["rows"] > 0 and a["fingerprint"] == b["fingerprint"]


def check_sequence(statements):
    """statements: [{"name": file name, "result": engine result}, ...] in the order given.

    Returns {"order": [index, ...], "ordered_by": "date"|"balance"|"input",
    "reordered": bool, "statements": [summary per index], "seams": [...],
    "ok": every seam continues}.
    """
    names = [s.get("name") or f"Statement {i + 1}" for i, s in enumerate(statements)]
    sums = [summarize(s.get("result") or {}) for s in statements]
    order, ordered_by = _order(sums)

    seams = []
    for a, b in zip(order, order[1:]):
        A, B = sums[a], sums[b]
        seam = {"from": a, "to": b, "difference": None}
        if _same(A, B):
            seam["status"] = "duplicate"
            seam["message"] = f"{names[b]} looks like the same statement as {names[a]}: every row is the same."
        elif A["last_date"] and B["first_date"] and B["first_date"] < A["last_date"] \
                and not (A["closing"] is not None and A["closing"] == B["opening"]):
            seam["status"] = "overlap"
            seam["message"] = (f"{names[b]} starts on {B['first_date'].isoformat()}, before {names[a]} ends "
                               f"on {A['last_date'].isoformat()}. Check that they are from the same account "
                               f"and that no transactions appear twice.")
        elif A["closing"] is None or B["opening"] is None:
            seam["status"] = "unchecked"
            which = names[a] if A["closing"] is None else names[b]
            what = "closing" if A["closing"] is None else "opening"
            seam["message"] = f"No {what} balance found in {which}, so this step can't be checked."
        elif A["closing"] == B["opening"]:
            seam["status"] = "continues"
            seam["message"] = f"{names[b]} opens at {_fmt(B['opening'])}, where {names[a]} closes."
        else:
            diff = B["opening"] - A["closing"]
            seam["status"] = "gap"
            seam["difference"] = _fmt(diff)
            seam["message"] = (f"{names[a]} closes at {_fmt(A['closing'])} but {names[b]} opens at "
                               f"{_fmt(B['opening'])} (off by {_fmt(diff)}). A statement may be missing "
                               f"between them, or they are from different accounts.")
        seams.append(seam)

    return {
        "order": order,
        "ordered_by": ordered_by,
        "reordered": order != list(range(len(order))),
        "statements": [{
            "name": names[i],
            "opening": _fmt(s["opening"]),
            "closing": _fmt(s["closing"]),
            "first_date": s["first_date"].isoformat() if s["first_date"] else None,
            "last_date": s["last_date"].isoformat() if s["last_date"] else None,
        } for i, s in enumerate(sums)],
        "seams": seams,
        "ok": all(s["status"] == "continues" for s in seams),
    }
