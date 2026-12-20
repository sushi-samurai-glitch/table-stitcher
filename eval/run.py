#!/usr/bin/env python3
"""Run an extraction engine over the evaluation set and score it.

    python3 eval/run.py --engine "python -m engine {pdf}"   # score any command
    python3 eval/run.py --engine "..." --save NAME           # ...and record eval/baselines/NAME.json
    python3 eval/run.py --check            # only check that every expected.csv reconciles

(eval/baselines/rust.json was recorded from the old Rust app, which has been removed.)

An engine is any command that takes a PDF path and prints JSON
{"tables": [[[cell, ...], ...], ...]} (a list of tables, each a list of rows),
or {"error": "..."}. Statements live in eval/statements/<id>/ and, for files
that must stay off GitHub, eval/private/<id>/, each with statement.pdf,
expected.csv and meta.json (see eval/README.md).

Metrics, per statement, then averaged:
  row accuracy   rows that match an expected row exactly, in order, divided by
                 max(expected rows, output rows), so missing and extra rows both count
  cell accuracy  matching cells over the same denominator times the column count
  reconciles     the output's own numbers give opening balance + every amount =
                 every printed running balance and the closing balance
Only the Python standard library is used.
"""
import argparse
import csv
import datetime as dt
import difflib
import json
import os
import re
import shlex
import subprocess
import sys
import time
from pathlib import Path

EVAL = Path(__file__).resolve().parent
ROOT = EVAL.parent


# ----------------------------------------------------------------- loading
def load_cases(include_private=True, only=None):
    dirs = [EVAL / "statements"]
    if include_private:
        dirs.append(EVAL / "private")
    cases = []
    for base in dirs:
        if not base.is_dir():
            continue
        for d in sorted(p for p in base.iterdir() if p.is_dir()):
            pdf = d / "statement.pdf"
            if not pdf.exists() or (only and not re.search(only, d.name)):
                continue
            with open(d / "expected.csv", newline="", encoding="utf-8-sig") as f:
                rows = [r for r in csv.reader(f) if any(c.strip() for c in r)]
            meta = json.loads((d / "meta.json").read_text(encoding="utf-8"))
            cases.append({"id": d.name, "dir": d, "pdf": pdf, "header": rows[0],
                          "rows": rows[1:], "meta": meta, "private": base.name == "private"})
    return cases


# ----------------------------------------------------------------- numbers
def norm(cell):
    return " ".join(str(cell).split())


def parse_amount(text, number_format="us"):
    """Parse a printed amount. Returns None for blank or non-numeric cells."""
    t = norm(text).upper().replace(" ", "")
    if not t:
        return None
    sign = 1
    for suffix, sg in (("DR", -1), ("CR", 1)):
        if t.endswith(suffix):
            t, sign = t[: -len(suffix)], sg
    if t.startswith("(") and t.endswith(")"):
        t, sign = t[1:-1], -sign
    if t.endswith("-"):
        t, sign = t[:-1], -sign
    if t.startswith("-"):
        t, sign = t[1:], -sign
    elif t.startswith("+"):
        t = t[1:]
    t = re.sub(r"^[^\d.,]+", "", t)  # currency symbol or code
    if number_format == "eu":
        t = t.replace(".", "").replace(",", ".")
    else:
        t = t.replace(",", "")
    if not re.fullmatch(r"\d+(\.\d+)?", t):
        return None
    return sign * float(t)


def reconcile(header, rows, meta):
    """Check opening + amounts against every printed balance and the closing balance.

    Columns are found by matching the header names in meta["columns"]. Returns
    (ok, reason)."""
    cols = meta["columns"]
    fmt = meta.get("number_format", "us")
    h = [norm(c).lower() for c in header]

    def idx(role):
        name = cols.get(role)
        if name is None:
            return None
        name = norm(name).lower()
        return h.index(name) if name in h else -1

    roles = {r: idx(r) for r in ("debit", "credit", "amount", "balance")}
    missing = [r for r, i in roles.items() if i == -1]
    if missing:
        return False, "column not found: " + ", ".join(cols[r] for r in missing)
    running = round(float(meta["opening_balance"]), 2)
    checked = 0
    for n, row in enumerate(rows):
        cell = lambda r: row[roles[r]] if roles[r] is not None and roles[r] < len(row) else ""
        delta = 0.0
        if roles["amount"] is not None:
            a = parse_amount(cell("amount"), fmt)
            delta = a or 0.0
        else:
            d, c = parse_amount(cell("debit"), fmt), parse_amount(cell("credit"), fmt)
            delta = (c or 0.0) - abs(d or 0.0)
        running = round(running + delta, 2)
        if roles["balance"] is not None:
            b = parse_amount(cell("balance"), fmt)
            if b is not None:
                checked += 1
                if abs(b - running) > 0.005:
                    return False, f"row {n + 1}: balance {cell('balance')!r}, expected {running:.2f}"
    if abs(running - float(meta["closing_balance"])) > 0.005:
        return False, f"ends at {running:.2f}, closing balance is {meta['closing_balance']:.2f}"
    return True, f"{checked} balances checked"


# ----------------------------------------------------------------- scoring
def pick_table(tables, case):
    """Choose the output table that best matches the expected rows.

    Strips the first row when it is the header; later copies of the header stay
    and count as wrong rows."""
    exp_header = [norm(c) for c in case["header"]]
    exp = [tuple(norm(c) for c in r) for r in case["rows"]]
    best = None
    for t in tables:
        rows = [tuple(norm(c) for c in r) for r in t]
        header_ok = bool(rows) and list(rows[0]) == exp_header
        body = rows[1:] if header_ok else rows
        matched = sum(b.size for b in difflib.SequenceMatcher(None, exp, body, autojunk=False).get_matching_blocks())
        key = (matched, header_ok)
        if best is None or key > best[0]:
            best = (key, header_ok, body, t)
    if best is None:
        return False, [], None
    return best[1], best[2], best[3]


def score_case(case, result):
    exp = [tuple(norm(c) for c in r) for r in case["rows"]]
    ncols = len(case["header"])
    out = {"id": case["id"], "layout": case["meta"].get("layout", "real"),
           "pages": case["meta"].get("pages"), "expected_rows": len(exp)}
    if "error" in result:
        out.update(error=result["error"], output_rows=0, row_acc=0.0, cell_acc=0.0,
                   header_ok=False, reconcile_note="engine error",
                   reconciles=None if case["meta"].get("reconcilable") is False else False)
        return out
    header_ok, body, raw = pick_table(result.get("tables") or [], case)
    denom = max(len(exp), len(body)) or 1
    sm = difflib.SequenceMatcher(None, exp, body, autojunk=False)
    rows_ok = cells_ok = 0
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            rows_ok += i2 - i1
            cells_ok += (i2 - i1) * ncols
        elif tag == "replace":
            for a, b in zip(exp[i1:i2], body[j1:j2]):
                cells_ok += sum(1 for k in range(ncols) if k < len(b) and a[k] == b[k])
    header = list(raw[0]) if (raw and header_ok) else list(case["header"])
    ok, note = reconcile(header, [list(r) for r in body], case["meta"]) if body else (False, "no rows")
    if case["meta"].get("reconcilable") is False:
        ok, note = None, "not reconcilable (see meta.json note)"
    out.update(output_rows=len(body), header_ok=header_ok, row_acc=rows_ok / denom,
               cell_acc=cells_ok / (denom * ncols), reconciles=ok, reconcile_note=note)
    if "verification" in result and raw is (result.get("tables") or [None])[0]:
        out.update(score_statuses(sm, body, result, header_ok))
    return out


def score_statuses(sm, body, result, header_ok):
    """Score the engine's own row statuses (Phase 3) against the expected rows.

    auto        the engine says the whole statement checks out (every row ok)
    no_review   no row needs review (some may be unverified: nothing to check them against)
    wrong_ok    rows the engine marked ok that are not exactly an expected row
    """
    right = set()
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            right.update(range(j1, j2))
    statuses = [r.get("status") for r in result.get("rows", [])]
    if result.get("header_rows") and not header_ok:
        statuses = [None] + statuses  # the scorer kept the engine's header as a body row
    statuses = statuses[: len(body)]
    wrong = [j for j, st in enumerate(statuses) if st == "ok" and j not in right]
    v = result["verification"]
    return {"auto": bool(v.get("reconciled")), "rows_ok": statuses.count("ok"),
            "rows_review": statuses.count("review"), "rows_unverified": statuses.count("unverified"),
            "wrong_ok": len(wrong), "wrong_ok_rows": [j + 1 for j in wrong][:10]}


# ----------------------------------------------------------------- engines
def command_engine(template, timeout):
    return lambda pdf: run_command([a.replace("{pdf}", str(pdf)) for a in shlex.split(template)], timeout)


def run_command(argv, timeout, cwd=None):
    try:
        p = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, cwd=cwd)
    except subprocess.TimeoutExpired:
        return {"error": f"timeout after {timeout}s"}
    if p.returncode != 0:
        tail = (p.stderr or p.stdout).strip().splitlines()[-1:] or [""]
        return {"error": f"exit {p.returncode}: {tail[0][:200]}"}
    lines = [l for l in p.stdout.splitlines() if l.strip().startswith("{")]
    try:
        return json.loads(lines[-1])
    except (IndexError, json.JSONDecodeError) as e:
        return {"error": f"bad output: {e}"}


# ----------------------------------------------------------------- report
def summarize(scores):
    n = len(scores) or 1
    rec_n = sum(s["reconciles"] is not None for s in scores)
    out = {
        "statements": len(scores),
        "row_accuracy": round(sum(s["row_acc"] for s in scores) / n, 4),
        "cell_accuracy": round(sum(s["cell_acc"] for s in scores) / n, 4),
        "reconciled": round(sum(s["reconciles"] is True for s in scores) / rec_n, 4) if rec_n else None,
        "header_found": round(sum(s["header_ok"] for s in scores) / n, 4),
        "errors": sum(1 for s in scores if "error" in s),
    }
    checked = [s for s in scores if "auto" in s]
    if checked:
        rec = [s for s in checked if s["reconciles"] is not None]
        out.update({
            "auto_reconciled": round(sum(s["auto"] for s in rec) / len(rec), 4) if rec else None,
            "no_review": round(sum(s["rows_review"] == 0 for s in rec) / len(rec), 4) if rec else None,
            "rows_ok": sum(s["rows_ok"] for s in checked),
            "rows_review": sum(s["rows_review"] for s in checked),
            "rows_unverified": sum(s["rows_unverified"] for s in checked),
            "wrong_ok": sum(s["wrong_ok"] for s in checked),
        })
    return out


def print_report(scores, total):
    w = max([len(s["id"]) for s in scores] + [9])
    print(f"{'statement':<{w}}  pages  rows exp/out   row acc  cell acc  reconciles")
    for s in scores:
        rec = {True: "yes", None: "n/a"}.get(s["reconciles"], "no  (" + s["reconcile_note"][:50] + ")")
        if "error" in s:
            rec = "ERROR " + s["error"][:60]
        checks = ""
        if "auto" in s:
            checks = (f"  [{'AUTO' if s['auto'] else 'flag'} ok {s['rows_ok']} review {s['rows_review']}"
                      f" unverified {s['rows_unverified']}" + (f" WRONG-OK {s['wrong_ok_rows']}" if s["wrong_ok"] else "") + "]")
        print(f"{s['id']:<{w}}  {s['pages'] or '?':>5}  {s['expected_rows']:>4}/{s['output_rows']:<4}"
              f"    {s['row_acc']:7.1%}  {s['cell_acc']:8.1%}  {rec}{checks}")
    layouts = sorted({s["layout"] for s in scores})
    if len(layouts) > 1:
        print("\nBy layout:")
        for lay in layouts:
            sub = summarize([s for s in scores if s["layout"] == lay])
            rec = "n/a" if sub["reconciled"] is None else f"{sub['reconciled']:6.1%}"
            print(f"  {lay:<26} n={sub['statements']:<3} row {sub['row_accuracy']:6.1%}  "
                  f"cell {sub['cell_accuracy']:6.1%}  reconciled {rec}")
    print(f"\nOVERALL  {total['statements']} statements   row accuracy {total['row_accuracy']:.1%}   "
          f"cell accuracy {total['cell_accuracy']:.1%}   reconciled "
          f"{'n/a' if total['reconciled'] is None else format(total['reconciled'], '.1%')}   "
          f"errors {total['errors']}")
    if "rows_ok" in total:
        auto = total["auto_reconciled"]
        pct = lambda v: "n/a" if v is None else format(v, ".1%")
        print(f"ROW CHECKS  every row ok {pct(auto)}   no row needs review {pct(total['no_review'])}   "
              f"rows ok {total['rows_ok']}   review {total['rows_review']}   unverified {total['rows_unverified']}   "
              f"rows marked ok that are wrong {total['wrong_ok']}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--engine", help="the engine command, with {pdf} for the PDF path")
    ap.add_argument("--only", help="regex on statement ids")
    ap.add_argument("--no-private", action="store_true", help="skip eval/private/")
    ap.add_argument("--timeout", type=int, default=300)
    ap.add_argument("--save", metavar="NAME", help="write eval/baselines/NAME.json")
    ap.add_argument("--diff", action="store_true", help="print expected vs output row diffs")
    ap.add_argument("--check", action="store_true", help="only check that expected.csv files reconcile")
    ap.add_argument("--require", action="append", default=[], metavar="METRIC>=VALUE",
                    help="exit 1 unless the overall score meets this, e.g. row_accuracy>=0.99 or wrong_ok<=0 "
                         "(repeatable; for CI)")
    args = ap.parse_args()

    cases = load_cases(not args.no_private, args.only)
    if not cases:
        sys.exit("No statements found in eval/statements/ or eval/private/.")

    if args.check:
        bad = 0
        for c in cases:
            if c["meta"].get("reconcilable") is False:
                print(f"n/a  {c['id']}: {c['meta'].get('note', 'marked not reconcilable')}")
                continue
            ok, note = reconcile(c["header"], c["rows"], c["meta"])
            widths = {len(r) for r in c["rows"]} - {len(c["header"])}
            if widths:
                ok, note = False, f"rows with {sorted(widths)} cells, header has {len(c['header'])}"
            bad += not ok
            print(f"{'ok ' if ok else 'BAD'}  {c['id']}: {note}")
        sys.exit(1 if bad else 0)

    if not args.engine:
        ap.error('--engine is required, e.g. --engine "python -m engine {pdf}"')
    engine = command_engine(args.engine, args.timeout)
    scores, outputs, t0 = [], {}, time.time()
    for c in cases:
        result = engine(c["pdf"])
        outputs[c["id"]] = result
        scores.append(score_case(c, result))
        if args.diff and "error" not in result:
            _, body, _ = pick_table(result.get("tables") or [], c)
            exp = [" | ".join(norm(x) for x in r) for r in c["rows"]]
            got = [" | ".join(r) for r in body]
            diff = list(difflib.unified_diff(exp, got, "expected", "output", n=0, lineterm=""))
            if diff:
                print(f"--- {c['id']}", *diff[2:], sep="\n")
    total = summarize(scores)
    print_report(scores, total)
    print(f"({time.time() - t0:.0f}s)")

    if args.save:
        out = EVAL / "baselines"
        out.mkdir(exist_ok=True)
        public = [s for s in scores if not any(c["private"] and c["id"] == s["id"] for c in cases)]
        record = {"name": args.save, "engine": args.engine, "date": dt.date.today().isoformat(),
                  "overall": total, "public_only": summarize(public),
                  "private_only": summarize([s for s in scores if s not in public]), "statements": scores}
        (out / f"{args.save}.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
        print(f"Saved eval/baselines/{args.save}.json")

    failed = []
    for req in args.require:
        m = re.fullmatch(r"\s*(\w+)\s*(>=|<=)\s*([-\d.]+)\s*", req)
        if not m or m.group(1) not in total:
            sys.exit(f"Bad --require {req!r}; metrics: {', '.join(sorted(total))}")
        key, op, want = m.group(1), m.group(2), float(m.group(3))
        got = total[key]
        if got is None or (got < want if op == ">=" else got > want):
            failed.append(f"{key} is {got}, required {op} {want}")
    if failed:
        print("FAILED: " + "; ".join(failed))
        sys.exit(1)


if __name__ == "__main__":
    main()
