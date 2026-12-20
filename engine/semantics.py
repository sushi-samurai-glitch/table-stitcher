"""Give the transaction table its meaning: which column is what, and what each row's numbers are.

1. Number format: US (1,234.56) or European (1.234,56), from the amounts as printed.
2. Column roles: date, description, balance and the money columns (one signed
   amount, or a debit and a credit column). The balance math picks the roles:
   every reading of the number columns is tried, and the one under which the
   most rows satisfy "previous balance + amount = balance" wins. Header words
   (Balance, Debit, Paid in, Soll, Importe...) only break ties and decide when
   there is no balance column to check against.
3. Each row's money as one signed amount (credits positive) and its balance.

Amounts are parsed as Decimal, never float, so a check is exact to the cent.
"""
import re
from decimal import Decimal, InvalidOperation
from itertools import permutations

from .stitch import is_amount, is_date

ROLE_WORDS = {
    "balance": r"balance|saldo|solde|kontostand|bal\b",
    "debit": r"d[ée]bit|withdrawal|paid out|money out|\bout\b|soll|\baf\b|^dr\b|charges?|payments?|cargo|d[ée]bito|retrait|lastschrift",
    "credit": r"cr[ée]dit|deposit|paid in|money in|\bin\b|haben|\bbij\b|^cr\b|abono|cr[ée]dito|versement|gutschrift",
    "amount": r"amount|importe|betrag|bedrag|montant|valor|transaction|sum\b",
    "date": r"date|datum|fecha|\bdata\b",
}
CURRENCY = r"[A-Z]{3}|[A-Z]{1,2}\$|[$£€₹¥]|Rs\.?|Kr"
NUM_TOKEN = re.compile(
    r"[(\-+\u2212]?\s?(?:(?:" + CURRENCY + r")\s?)?[(\-\u2212]?\s?\d[\d,.' \u00a0\u202f]*\d?\)?\s?(?:DR|CR|Dr|Cr|dr|cr|-)?")


def parse_amount(text, fmt="us"):
    """A printed amount as a signed Decimal, or None when the cell is not one amount.

    Handles 1,234.56 / 1.234,56 / 1 234,56, a currency code or symbol, and a
    negative written as -1.00, 1.00-, (1.00) or 1.00 DR (CR is positive).
    """
    t = " ".join(str(text).split())
    if not t:
        return None
    t = t.replace("\u2212", "-").replace("\u00a0", "").replace("\u202f", "")
    sign = 1
    m = re.search(r"\s?(DR|CR|Dr|Cr|dr|cr)\.?$", t)
    if m:
        sign = -1 if m.group(1).upper() == "DR" else 1
        t = t[: m.start()]
    t = t.strip()
    if t.startswith("(") and t.endswith(")"):
        sign, t = -sign, t[1:-1].strip()
    if t.endswith("-"):
        sign, t = -sign, t[:-1].strip()
    if t.startswith("+"):
        t = t[1:].strip()
    elif t.startswith("-"):
        sign, t = -sign, t[1:].strip()
    t = re.sub(r"^(" + CURRENCY + r")\s?", "", t).strip()
    if t.startswith("(") and t.endswith(")"):  # $(1.00)
        sign, t = -sign, t[1:-1].strip()
    if t.startswith("-"):  # GBP -1.00
        sign, t = -sign, t[1:].strip()
    t = re.sub(r"\s?(" + CURRENCY + r")$", "", t).strip()
    t = t.replace(" ", "").replace("'", "")
    if fmt == "eu":
        t = t.replace(".", "").replace(",", ".")
    else:
        t = t.replace(",", "")
    if not re.fullmatch(r"\d+(\.\d+)?", t):
        return None
    try:
        return sign * Decimal(t)
    except InvalidOperation:
        return None


def number_format(cells):
    """'eu' when most amounts end in a decimal comma, else 'us'."""
    eu = us = 0
    for c in cells:
        c = re.sub(r"\s?(DR|CR|Dr|Cr)\.?$", "", c.strip().rstrip("-").rstrip(")").strip())
        c = re.sub(r"\s?(" + CURRENCY + r")$", "", c).strip()  # "258,25 €"
        if re.search(r"\d,\d{2}$", c) or re.search(r"\d\.\d{3},", c):
            eu += 1
        elif re.search(r"\d\.\d{1,2}$", c) or re.search(r"\d,\d{3}\.", c):
            us += 1
    return "eu" if eu > us else "us"


# ---------------------------------------------------------------- roles

class Roles:
    """Column indexes for each role. debit/credit or amount may be None."""

    def __init__(self, date=None, desc=None, balance=None, amount=None, debit=None, credit=None, sign=1):
        self.date, self.desc, self.balance = date, desc, balance
        self.amount, self.debit, self.credit, self.sign = amount, debit, credit, sign

    def money_cols(self):
        return [k for k in (self.amount, self.debit, self.credit) if k is not None]

    def as_dict(self, header):
        name = lambda k: None if k is None else (header[k] if header else k)
        d = {"date": name(self.date), "description": name(self.desc), "balance": name(self.balance)}
        if self.amount is not None:
            d["amount"] = name(self.amount)
            if self.sign < 0:
                d["amount_sign"] = "printed positive means money out"
        else:
            d["debit"], d["credit"] = name(self.debit), name(self.credit)
        return d


def column_kinds(body):
    """Split columns into date, number and text columns by their values."""
    width = max((len(r) for r in body), default=0)
    dates, nums, texts = [], [], []
    for k in range(width):
        vals = [r[k].strip() for r in body if k < len(r) and r[k].strip()]
        if not vals:
            continue
        d = sum(is_date(v) for v in vals) / len(vals)
        n = sum(is_amount(v) and not is_date(v) for v in vals) / len(vals)
        if d >= 0.6:
            dates.append(k)
        elif n >= 0.6:
            nums.append(k)
        else:
            texts.append((sum(len(v) for v in vals) / len(vals), k))
    desc = max(texts)[1] if texts else None
    return dates, nums, desc


def header_score(header, roles):
    """How well the header words agree with a reading (ties only)."""
    if not header:
        return 0
    score = 0
    for role in ("balance", "debit", "credit", "amount"):
        k = getattr(roles, role)
        if k is None or k >= len(header):
            continue
        h = header[k].lower()
        if re.search(ROLE_WORDS[role], h):
            score += 2
        elif any(re.search(ROLE_WORDS[o], h) for o in ROLE_WORDS if o != role):
            score -= 2
    return score


def readings(nums):
    """Every way the number columns can be balance plus money columns."""
    for bal in [None] + nums:
        rest = [k for k in nums if k != bal]
        for a in rest:
            yield Roles(balance=bal, amount=a, sign=1)
            yield Roles(balance=bal, amount=a, sign=-1)
        for d, c in permutations(rest, 2):
            yield Roles(balance=bal, debit=d, credit=c)


def row_delta(row, roles, fmt):
    """(signed amount or None, problem or None) for one row under a reading."""
    cell = lambda k: row[k] if k is not None and k < len(row) else ""
    if roles.amount is not None:
        t = cell(roles.amount).strip()
        if not t:
            return None, None
        v = parse_amount(t, fmt)
        return (None, f"can't read amount {t!r}") if v is None else (roles.sign * v, None)
    d, c = cell(roles.debit).strip(), cell(roles.credit).strip()
    if not d and not c:
        return None, None
    dv = parse_amount(d, fmt) if d else Decimal(0)
    cv = parse_amount(c, fmt) if c else Decimal(0)
    if dv is None or cv is None:
        return None, f"can't read amount {d if dv is None else c!r}"
    # A debit printed with its own minus sign is still money out.
    return cv - abs(dv), None


def chain_score(body, roles, fmt):
    """Rows whose balance follows from the previous balance and the amounts since."""
    prev, pending, hits = None, Decimal(0), 0
    for row in body:
        delta, _ = row_delta(row, roles, fmt)
        pending += delta or 0
        if roles.balance is None:
            continue
        b = parse_amount(row[roles.balance], fmt) if roles.balance < len(row) else None
        if b is None:
            continue
        if prev is not None and prev + pending == b:
            hits += 1
        prev, pending = b, Decimal(0)
    return hits


def assign_roles(header, body):
    """Pick the reading of the columns that makes the balances add up."""
    dates, nums, desc = column_kinds(body)
    cells = [r[k] for r in body for k in nums if k < len(r)]
    fmt = number_format(cells)
    best = None
    for roles in readings(nums):
        chain = chain_score(body, roles, fmt)
        # A balance reading wins a tie only when some balances add up; with no
        # balance column it would turn a credit column into a "balance".
        key = (chain, header_score(header, roles),
               roles.balance is not None and chain > 0, len(roles.money_cols()), -nums.index(roles.money_cols()[0]))
        if best is None or key > best[0]:
            best = (key, roles)
    roles = best[1] if best else Roles()
    roles.date = dates[0] if dates else None
    roles.desc = desc
    return roles, fmt, (best[0][0] if best else 0)
