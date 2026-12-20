#!/usr/bin/env python3
"""Generate the synthetic bank statements in eval/statements/.

Each statement gets three files:
  statement.pdf  the rendered statement (digital text layer, no images)
  expected.csv   the transaction table as a user wants it exported: the header
                 row once, then every printed row, with cell text exactly as
                 printed. A description that wraps onto several lines is joined
                 with single spaces. Page-break artifacts (repeated headers,
                 balance brought/carried forward rows at page breaks) are left out.
  meta.json      column roles, number format, opening and closing balances.

The banks, people and transactions are fictional. Layouts copy common
real-world patterns (debit/credit columns, signed amounts, CR/DR suffixes,
brought/carried forward rows, daily balances, ruled grids, no ruling lines,
European number formats, summary tables before the transactions).

Dev-only dependency: reportlab (BSD). Output is deterministic per seed.
Usage: python eval/synth/generate.py [--out eval/statements]
"""
import argparse
import csv
import datetime as dt
import json
import random
from pathlib import Path

from reportlab.lib.pagesizes import A4, LETTER, landscape
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas
from reportlab.lib.colors import Color, black

MERCHANTS = [
    "GROCERY MART #{n}", "CITY TRANSIT FARE", "COFFEE CORNER", "ONLINE BOOKSTORE",
    "PHARMACY PLUS #{n}", "FUEL STOP {n}", "MOBILE PHONE BILL", "ELECTRIC UTILITY CO",
    "WATER AUTHORITY", "STREAMING SUBSCRIPTION", "HARDWARE DEPOT", "PET SUPPLY BARN",
    "RESTAURANT LA PLAZA", "PIZZA EXPRESS DELIVERY", "GYM MEMBERSHIP MONTHLY",
    "INSURANCE PREMIUM AUTO", "PARKING GARAGE {n}", "CINEMA TICKETS", "BAKERY ON MAIN",
    "ATM WITHDRAWAL {n}", "CARD PAYMENT TO MARKETPLACE", "DEPARTMENT STORE {n}",
]
LONG_MERCHANTS = [
    "CARD PURCHASE {d} INTERNATIONAL AIRLINE TICKETS REF {ref} FOREIGN TRANSACTION FEE INCLUDED",
    "DIRECT DEBIT TO HOME LOAN SERVICING ACCOUNT {ref} MONTHLY INSTALMENT",
    "ONLINE TRANSFER TO SAVINGS ACCOUNT ENDING {n} REFERENCE HOLIDAY FUND",
    "RECURRING PAYMENT CLOUD STORAGE SERVICES SUBSCRIPTION RENEWAL {ref}",
    "POS PURCHASE FARMERS MARKET COOPERATIVE STALL {n} CONTACTLESS",
]
CREDITS = [
    "PAYROLL DEPOSIT EMPLOYER INC", "TRANSFER FROM SAVINGS", "INTEREST PAID",
    "REFUND ONLINE STORE", "MOBILE CHECK DEPOSIT", "CASH DEPOSIT BRANCH {n}",
    "TAX REFUND", "SALARY {ref}",
]


def money(x, fmt="us", neg="minus", sym="", blank_zero=False):
    """Format a number the way the style prints it."""
    if blank_zero and abs(x) < 0.005:
        return ""
    a = abs(x)
    s = f"{a:,.2f}"
    if fmt == "eu":
        s = s.replace(",", "_").replace(".", ",").replace("_", ".")
    elif fmt == "plain":
        s = f"{a:.2f}"
    s = sym + s
    if x < 0:
        if neg == "minus":
            s = "-" + s
        elif neg == "parens":
            s = "(" + s + ")"
        elif neg == "trail":
            s = s + "-"
        elif neg == "drcr":
            s = s + " DR"
    elif neg == "drcr" and x > 0:
        s = s + " CR"
    return s


def wrap(text, font, size, width):
    words, lines, cur = text.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if stringWidth(t, font, size) <= width or not cur:
            cur = t
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


# ---------------------------------------------------------------- styles
# Column spec: (role, header, width_pt, align). role in
# date, vdate, desc, ref, debit, credit, amount, balance.
STYLES = {
    "harbor": dict(
        bank="Harbor Federal Bank", page=LETTER, font="Helvetica", size=8.5,
        cols=[("date", "Date", 50, "l"), ("desc", "Description", 250, "l"),
              ("debit", "Withdrawals", 75, "r"), ("credit", "Deposits", 75, "r"),
              ("balance", "Balance", 80, "r")],
        datefmt="%m/%d", lines="header", fmt="us", neg="minus",
        open_row="Beginning Balance", close_row="Ending Balance",
        wrap=False, repeat_header=True, balance="every", summary=True),
    "northwind": dict(
        bank="Northwind Credit Union", page=LETTER, font="Helvetica", size=9,
        cols=[("date", "Date", 60, "l"), ("desc", "Transaction Description", 260, "l"),
              ("amount", "Amount", 85, "r"), ("balance", "Balance", 90, "r")],
        datefmt="%m/%d/%Y", lines="none", fmt="us", neg="minus",
        wrap=True, repeat_header=True, balance="every", summary=False),
    "lakeside": dict(
        bank="Lakeside Savings", page=A4, font="Times-Roman", size=9,
        cols=[("date", "Date", 62, "c"), ("desc", "Particulars", 220, "l"),
              ("debit", "Debit", 75, "r"), ("credit", "Credit", 75, "r"),
              ("balance", "Balance", 80, "r")],
        datefmt="%d/%m/%Y", lines="grid", fmt="us", neg="minus",
        open_row="Opening Balance", wrap=True, repeat_header=True,
        balance="every", summary=True),
    "sterling": dict(
        bank="Sterling & Vale", page=A4, font="Helvetica", size=8.5,
        cols=[("date", "Date", 48, "l"), ("desc", "Payment type and details", 230, "l"),
              ("debit", "Paid out", 70, "r"), ("credit", "Paid in", 70, "r"),
              ("balance", "Balance", 75, "r")],
        datefmt="%d %b", lines="zebra", fmt="us", neg="minus",
        open_row="BALANCE BROUGHT FORWARD", carry=True, wrap=True,
        repeat_header=True, balance="daily", summary=True),
    "kestrel": dict(
        bank="Kestrel Bank", page=A4, font="Helvetica", size=8.5,
        cols=[("date", "Booking date", 62, "l"), ("vdate", "Value date", 58, "l"),
              ("desc", "Description", 210, "l"), ("amount", "Amount EUR", 80, "r"),
              ("balance", "Balance EUR", 85, "r")],
        datefmt="%d.%m.%Y", lines="header", fmt="eu", neg="minus",
        open_row="Opening balance", wrap=True, repeat_header=True,
        balance="every", summary=False),
    "pinecrest": dict(
        bank="Pinecrest Bank", page=A4, font="Courier", size=8,
        cols=[("date", "DATE", 55, "l"), ("desc", "DETAILS", 250, "l"),
              ("amount", "AMOUNT", 85, "r"), ("balance", "BALANCE", 95, "r")],
        datefmt="%d%b%y", lines="none", fmt="us", neg="drcr", bal_neg="drcr",
        open_row="OPENING BALANCE", wrap=False, repeat_header=True,
        balance="every", summary=False),
    "redwood": dict(
        bank="Redwood Direct", page=LETTER, font="Helvetica", size=8.5,
        cols=[("date", "Post Date", 55, "l"), ("vdate", "Trans Date", 55, "l"),
              ("desc", "Description", 230, "l"), ("amount", "Amount", 80, "r"),
              ("balance", "Balance", 85, "r")],
        datefmt="%m/%d/%y", lines="header", fmt="us", neg="parens", sym="$",
        wrap=True, repeat_header=False, balance="every", summary=True),
    "meridian": dict(
        bank="Meridian Trust", page=LETTER, font="Helvetica", size=9,
        cols=[("date", "Date", 55, "l"), ("desc", "Description", 280, "l"),
              ("debit", "Debits", 75, "r"), ("credit", "Credits", 75, "r"),
              ("balance", "Daily Balance", 80, "r")],
        datefmt="%b %d", lines="none", fmt="us", neg="minus",
        wrap=False, repeat_header=True, balance="daily", summary=True),
    "bluegate": dict(
        bank="Bluegate Bank", page=A4, font="Helvetica", size=8.5,
        cols=[("date", "Date", 55, "l"), ("desc", "Narrative", 225, "l"),
              ("ref", "Reference", 70, "l"), ("debit", "Withdrawal", 65, "r"),
              ("credit", "Deposit", 65, "r"), ("balance", "Balance", 75, "r")],
        datefmt="%d-%m-%Y", lines="grid", fmt="us", neg="minus",
        open_row="Balance B/F", wrap=True, repeat_header=True, balance="every",
        summary=True, totals_table=True),
    "ironbridge": dict(
        bank="Ironbridge Bank", page=landscape(A4), font="Helvetica", size=8.5,
        cols=[("date", "Transaction\nDate", 65, "l"), ("vdate", "Value\nDate", 60, "l"),
              ("ref", "Cheque /\nRef No.", 75, "l"), ("desc", "Transaction\nDescription", 300, "l"),
              ("debit", "Withdrawal\nAmount", 80, "r"), ("credit", "Deposit\nAmount", 80, "r"),
              ("balance", "Available\nBalance", 85, "r")],
        datefmt="%d/%m/%Y", lines="header", fmt="us", neg="minus",
        open_row="OPENING BALANCE", wrap=True, repeat_header=True,
        balance="every", summary=False),
}

# (style, seed, number of transactions) -> 35 statements, 1 to ~5 pages.
PLAN = [
    ("harbor", 1, 14), ("harbor", 2, 55), ("harbor", 3, 120), ("harbor", 4, 30),
    ("northwind", 1, 12), ("northwind", 2, 48), ("northwind", 3, 90), ("northwind", 4, 25),
    ("lakeside", 1, 18), ("lakeside", 2, 60), ("lakeside", 3, 35),
    ("sterling", 1, 20), ("sterling", 2, 70), ("sterling", 3, 110), ("sterling", 4, 40),
    ("kestrel", 1, 15), ("kestrel", 2, 50), ("kestrel", 3, 85),
    ("pinecrest", 1, 22), ("pinecrest", 2, 65), ("pinecrest", 3, 100),
    ("redwood", 1, 16), ("redwood", 2, 58), ("redwood", 3, 95),
    ("meridian", 1, 25), ("meridian", 2, 75), ("meridian", 3, 45),
    ("bluegate", 1, 18), ("bluegate", 2, 52), ("bluegate", 3, 88),
    ("ironbridge", 1, 20), ("ironbridge", 2, 60), ("ironbridge", 3, 95),
    ("pinecrest", 4, 12), ("kestrel", 4, 30),
]


def make_transactions(rng, n, start):
    """Return opening balance and a list of (date, desc, signed_amount)."""
    opening = round(rng.uniform(150, 9000), 2)
    if rng.random() < 0.15:
        opening = -round(rng.uniform(20, 400), 2)  # starts overdrawn
    day = start
    txs = []
    for i in range(n):
        if rng.random() < 0.55:
            day += dt.timedelta(days=rng.choice([1, 1, 2, 3]))
        fill = dict(n=rng.randint(100, 9999), ref=f"{rng.randint(10**7, 10**8 - 1)}",
                    d=day.strftime("%d%b").upper())
        r = rng.random()
        if r < 0.2:
            desc = rng.choice(CREDITS).format(**fill)
            amt = round(rng.choice([rng.uniform(5, 300), rng.uniform(1200, 4200)]), 2)
        elif r < 0.32:
            desc = rng.choice(LONG_MERCHANTS).format(**fill)
            amt = -round(rng.uniform(20, 900), 2)
        else:
            desc = rng.choice(MERCHANTS).format(**fill)
            amt = -round(rng.choice([rng.uniform(1, 60), rng.uniform(60, 450)]), 2)
        if rng.random() < 0.02:
            amt = -round(rng.uniform(1000, 3000), 2)  # occasional large payment
        txs.append((day, desc, amt))
    return opening, txs


class Statement:
    def __init__(self, style, seed, n):
        self.s = STYLES[style]
        self.style, self.seed = style, seed
        self.rng = random.Random(f"{style}-{seed}")
        start = dt.date(2025, self.rng.randint(1, 11), 1)
        self.start = start
        self.opening, self.txs = make_transactions(self.rng, n, start)
        self.end = max(start + dt.timedelta(days=27), self.txs[-1][0])

    # -- cell text helpers
    def fmt_amt(self, x, role=None):
        s = self.s
        neg = s.get("bal_neg", s["neg"]) if role == "balance" else s["neg"]
        if role == "balance" and neg == "drcr":
            return money(x, s["fmt"], "drcr", s.get("sym", "")) if x < 0 else money(x, s["fmt"], "none", s.get("sym", ""))
        return money(x, s["fmt"], neg, s.get("sym", ""))

    def date(self, d):
        t = d.strftime(self.s["datefmt"])
        return t.upper() if "%b%y" in self.s["datefmt"] else t

    def build_rows(self):
        """Logical table rows: list of dicts role -> text, plus kind."""
        s, rows, bal = self.s, [], self.opening
        roles = [c[0] for c in s["cols"]]
        if s.get("open_row"):
            r = {k: "" for k in roles}
            r["date"] = self.date(self.start)
            r["desc"] = s["open_row"]
            r["balance"] = self.fmt_amt(bal, "balance")
            rows.append(("open", r, bal, bal))
        for i, (d, desc, amt) in enumerate(self.txs):
            before = bal
            bal = round(bal + amt, 2)
            r = {k: "" for k in roles}
            r["date"] = self.date(d)
            if "vdate" in roles:
                r["vdate"] = self.date(d - dt.timedelta(days=self.rng.choice([0, 0, 1, 2])))
            if "ref" in roles:
                r["ref"] = f"{self.rng.randint(100000, 999999)}" if self.rng.random() < 0.6 else ""
            r["desc"] = desc
            if "amount" in roles:
                r["amount"] = self.fmt_amt(amt)
            else:
                if amt < 0:
                    r["debit"] = self.fmt_amt(-amt)
                else:
                    r["credit"] = self.fmt_amt(amt)
            last_of_day = i + 1 == len(self.txs) or self.txs[i + 1][0] != d
            if s["balance"] == "every" or (s["balance"] == "daily" and last_of_day):
                r["balance"] = self.fmt_amt(bal, "balance")
            rows.append(("tx", r, bal, before))
        self.closing = bal
        if s.get("close_row"):
            r = {k: "" for k in roles}
            r["date"] = self.date(self.end)
            r["desc"] = s["close_row"]
            r["balance"] = self.fmt_amt(bal, "balance")
            rows.append(("close", r, bal, bal))
        return rows

    # -- rendering
    def render(self, out_dir: Path):
        s = self.s
        W, H = s["page"]
        font, size = s["font"], s["size"]
        bold = {"Helvetica": "Helvetica-Bold", "Times-Roman": "Times-Bold", "Courier": "Courier-Bold"}[font]
        lh = size * 1.35
        margin = 40
        cols = s["cols"]
        total_w = sum(c[2] for c in cols)
        x0 = (W - total_w) / 2
        xs = [x0]
        for c in cols:
            xs.append(xs[-1] + c[2])
        roles = [c[0] for c in cols]
        headers = [c[1] for c in cols]
        hdr_lines = max(h.count("\n") + 1 for h in headers)
        logical = self.build_rows()

        # Lay out rows into physical lines, paginate.
        def cell_lines(role, text, width):
            if role == "desc" and s["wrap"]:
                return wrap(text, font, size, width - 6)
            if role == "desc":  # no wrapping: truncate like real statements do
                while stringWidth(text, font, size) > width - 8:
                    text = text[:-1].rstrip()
            return [text]

        laid = []
        for kind, r, bal, before in logical:
            per = [cell_lines(role, r[role], cols[i][2]) for i, role in enumerate(roles)]
            laid.append((kind, r, bal, per, max(len(p) for p in per), before))

        expected = [[h.replace("\n", " ") for h in headers]]
        pages = []  # list of list of laid rows (+ carry rows)
        top_first = H - margin - (175 if s["summary"] else 110)
        top_other = H - margin - 60
        bottom = margin + 40
        cur, y, top = [], None, top_first
        avail = lambda t: t - (hdr_lines * lh + 8) - bottom
        used = 0
        carry = s.get("carry")
        for item in laid:
            need = item[4] * lh + 2
            reserve = lh + 2 if carry else 0
            if used + need + reserve > avail(top) and cur:
                pages.append(cur)
                cur, used, top = [], 0, top_other
            cur.append(item)
            used += need
        pages.append(cur)

        c = canvas.Canvas(str(out_dir / "statement.pdf"), pagesize=s["page"], invariant=1)
        c.setTitle(f"{s['bank']} statement")
        c.setAuthor("Table Stitcher synthetic eval set")
        npages = len(pages)
        zebra = Color(0.93, 0.95, 0.97)
        for pi, prows in enumerate(pages):
            # Page header
            c.setFont(bold, 14)
            c.drawString(margin, H - margin - 10, s["bank"])
            c.setFont(font, 8)
            c.drawRightString(W - margin, H - margin - 6, f"Page {pi + 1} of {npages}")
            c.drawRightString(W - margin, H - margin - 17, "Account ****" + str(1000 + self.seed * 37))
            c.drawString(margin, H - margin - 26,
                         f"Statement period {self.start:%d %b %Y} to {self.end:%d %b %Y}")
            if pi == 0:
                c.drawString(margin, H - margin - 40, "Alex Q. Sample")
                c.drawString(margin, H - margin - 50, "12 Example Street, Sampletown")
                if s["summary"]:
                    self.draw_summary(c, margin, H - margin - 70, font, bold, size)
            top = top_first if pi == 0 else top_other
            # Header row
            y = top
            c.setFont(bold, size)
            show_header = pi == 0 or s["repeat_header"]
            for i, h in enumerate(headers if show_header else []):
                for li, part in enumerate(h.split("\n")):
                    self.draw_cell(c, part, cols[i][3], xs[i], xs[i + 1], y - li * lh)
            hy_bottom = y - hdr_lines * lh + lh - 4
            if show_header and s["lines"] in ("header", "grid", "zebra"):
                c.setLineWidth(0.8)
                c.line(xs[0], y + lh - 2, xs[-1], y + lh - 2)
                c.line(xs[0], hy_bottom - 2, xs[-1], hy_bottom - 2)
            y = hy_bottom - 4 - size
            c.setFont(font, size)
            row_top = hy_bottom - 2
            body = []
            if pi > 0 and carry:
                body.append(("bf", None))
            body += [("row", it) for it in prows]
            if pi < npages - 1 and carry:
                body.append(("cf", None))
            for bi, (k, it) in enumerate(body):
                if k in ("bf", "cf"):
                    bal = prows[0][5] if k == "bf" else prows[-1][2]
                    r = {role: "" for role in roles}
                    r["desc"] = "BALANCE BROUGHT FORWARD" if k == "bf" else "BALANCE CARRIED FORWARD"
                    r["balance"] = self.fmt_amt(bal, "balance")
                    per = [[r[role]] for role in roles]
                    n = 1
                else:
                    kind, r, bal, per, n, _ = it
                h = n * lh + 2
                if s["lines"] == "zebra" and bi % 2 == 1:
                    c.setFillColor(zebra)
                    c.rect(xs[0], row_top - h, xs[-1] - xs[0], h, stroke=0, fill=1)
                    c.setFillColor(black)
                for i, role in enumerate(roles):
                    for li, part in enumerate(per[i]):
                        self.draw_cell(c, part, cols[i][3], xs[i], xs[i + 1], y - li * lh)
                if s["lines"] == "grid":
                    c.setLineWidth(0.4)
                    c.line(xs[0], row_top - h, xs[-1], row_top - h)
                if k == "row":  # brought/carried forward rows are page-break artifacts
                    expected.append([" ".join(p).strip() for p in per])
                y -= h
                row_top -= h
            if s["lines"] == "grid":
                c.setLineWidth(0.4)
                for x in xs:
                    c.line(x, (top + lh - 2) if True else 0, x, row_top)
            if pi == npages - 1:
                c.setFont(bold, size)
                c.drawString(xs[0], row_top - 2.2 * lh,
                             f"Closing balance {self.fmt_amt(self.closing, 'balance')}")
                if s.get("totals_table"):
                    self.draw_totals(c, xs[0], row_top - 4 * lh, font, bold, size)
            c.setFont(font, 7)
            c.drawString(margin, margin, f"{s['bank']} is a fictional bank. Synthetic statement for testing.")
            c.showPage()
        c.save()
        self.pages = npages
        return expected

    @staticmethod
    def draw_cell(c, text, align, xl, xr, y):
        if not text:
            return
        if align == "r":
            c.drawRightString(xr - 3, y, text)
        elif align == "c":
            c.drawCentredString((xl + xr) / 2, y, text)
        else:
            c.drawString(xl + 3, y, text)

    def draw_summary(self, c, x, y, font, bold, size):
        debits = -sum(a for _, _, a in self.txs if a < 0)
        credits = sum(a for _, _, a in self.txs if a > 0)
        closing = round(self.opening + credits - debits, 2)
        lines = [("Account summary", ""), ("Opening balance", self.fmt_amt(self.opening, "balance")),
                 ("Total withdrawals", self.fmt_amt(debits)), ("Total deposits", self.fmt_amt(credits)),
                 ("Closing balance", self.fmt_amt(closing, "balance"))]
        c.setLineWidth(0.5)
        c.rect(x, y - 5 * size * 1.4 - 4, 230, 5 * size * 1.4 + 10, stroke=1, fill=0)
        for i, (k, v) in enumerate(lines):
            c.setFont(bold if i == 0 else font, size)
            c.drawString(x + 6, y - i * size * 1.4, k)
            c.drawRightString(x + 224, y - i * size * 1.4, v)

    def draw_totals(self, c, x, y, font, bold, size):
        debits = -sum(a for _, _, a in self.txs if a < 0)
        credits = sum(a for _, _, a in self.txs if a > 0)
        rows = [("", "Count", "Total"),
                ("Withdrawals", str(sum(1 for t in self.txs if t[2] < 0)), self.fmt_amt(debits)),
                ("Deposits", str(sum(1 for t in self.txs if t[2] > 0)), self.fmt_amt(credits))]
        for i, r in enumerate(rows):
            c.setFont(bold if i == 0 else font, size)
            c.drawString(x + 3, y - i * size * 1.4, r[0])
            c.drawRightString(x + 150, y - i * size * 1.4, r[1])
            c.drawRightString(x + 240, y - i * size * 1.4, r[2])

    def meta(self, sid):
        s = self.s
        roles = {}
        for role, header, _, _ in s["cols"]:
            roles[role] = header.replace("\n", " ")
        return {
            "id": sid, "source": "synthetic", "layout": self.style, "bank": s["bank"],
            "pages": self.pages, "number_format": s["fmt"],
            "columns": roles,
            "opening_balance": self.opening, "closing_balance": self.closing,
        }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(Path(__file__).resolve().parent.parent / "statements"))
    args = ap.parse_args()
    out = Path(args.out)
    for style, seed, n in PLAN:
        sid = f"synth_{style}_{seed:02d}"
        d = out / sid
        d.mkdir(parents=True, exist_ok=True)
        st = Statement(style, seed, n)
        expected = st.render(d)
        with open(d / "expected.csv", "w", newline="", encoding="utf-8") as f:
            csv.writer(f).writerows(expected)
        (d / "meta.json").write_text(json.dumps(st.meta(sid), indent=2) + "\n", encoding="utf-8")
        print(f"{sid}: {st.pages} page(s), {len(expected) - 1} table rows")


if __name__ == "__main__":
    main()
