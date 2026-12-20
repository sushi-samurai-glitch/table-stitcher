# Evaluation set

Phase 0 of the redesign plan. One command scores an extraction engine against
bank statements whose correct output is known.

```sh
python3 eval/run.py --engine "python3 -m engine {pdf}"          # score an engine
python3 eval/run.py --engine "..." --diff       # also show where each output differs from expected
python3 eval/run.py --engine "..." --save NAME  # record the result in eval/baselines/NAME.json
python3 eval/run.py --check      # check that every expected.csv reconciles by itself
```

`run.py` needs only Python 3.9+. To score the engine bundled in the app, point
`--engine` at `src-tauri/resources/engine/engine {pdf}` with
`TABLE_STITCHER_MODELS=src-tauri/resources/models` set.

`eval/baselines/rust.json` was recorded from the original Rust app (PDFium
text plus its own table detection and seam stitching). That app has been
removed, so the baseline can't be re-run; it stays as a reference score.

An engine is any command that takes a PDF path and prints one JSON line:
`{"tables": [[["cell", ...], ...], ...]}` or `{"error": "..."}`.

## Layout

```
eval/
  run.py                 runner and scorer (standard library only)
  synth/generate.py      makes eval/statements/synth_* (needs reportlab, dev only)
  statements/<id>/       public statements, committed to git
  private/<id>/          real statements, git-ignored, never published
  baselines/<name>.json  recorded scores
```

Each statement folder holds:

- `statement.pdf`
- `expected.csv`: the transaction table as a user wants it exported. The header
  row once, then every printed table row, with cell text exactly as printed.
  A description that wraps onto several lines is joined with single spaces.
  Left out: page-break artifacts (repeated headers, "balance carried / brought
  forward" rows at page breaks), section-heading lines inside the table (such
  as a card holder's name), subtotal and total lines, and watermark text. An
  opening or closing balance row that is part of the table stays.
- `meta.json`:

```json
{
  "id": "mybank_2025_03",
  "layout": "mybank",
  "pages": 3,
  "number_format": "us",
  "columns": {"date": "Date", "desc": "Description", "debit": "Withdrawals",
              "credit": "Deposits", "balance": "Balance"},
  "opening_balance": 1234.56,
  "closing_balance": 987.65
}
```

Add `"reconcilable": false` and a `"note"` when the statement itself does not
add up (for example a misprinted balance). It is then left out of the
reconciled score.

`columns` maps roles to the header text in `expected.csv`. Use either
`debit` + `credit` or a signed `amount`; `balance` is optional. `number_format`
is `us` (1,234.56) or `eu` (1.234,56). Negative amounts may be printed as
`-1.00`, `1.00-`, `(1.00)` or with a `DR`/`CR` suffix.

## Metrics

Per statement, then averaged over statements:

- **Row accuracy**: rows that exactly match an expected row, in order, divided
  by the larger of expected and output row count, so missing, split and extra
  rows all count against it. Cells are compared after collapsing whitespace.
- **Cell accuracy**: the same, counted per cell, with mismatched rows paired by
  position.
- **Reconciled**: the share of statements whose output numbers check out:
  opening balance plus each row's amount equals every printed running balance
  and the closing balance. This catches wrong, missing or misplaced numbers,
  but not a description split into an extra row, which row accuracy catches.

When an engine returns several tables, the one that best matches is scored.

## Adding real statements

Put each one in `eval/private/<id>/` (git-ignored), with the three files above.
Write `expected.csv` from the bank's own CSV export of the same period where
possible, then run `python3 eval/run.py --check`: a statement whose expected
file does not reconcile has a typo in it. Use neutral ids (for example
`bank_a_2025_03`), because ids appear in saved baselines.

To regenerate the synthetic set: `pip install reportlab && python3 eval/synth/generate.py`.
It is deterministic, so this reproduces the committed files.

## Downloaded samples

`eval/private/` holds 14 statements converted from `samples/bank_statements/`
(both folders are git-ignored; their licenses are unverified). Their
`expected.csv` files were rebuilt from each PDF's own text, so cells match what
is printed, then cross-checked against the downloaded CSVs: every description
and amount agrees, and every statement passes `--check`. The Chase sample is
left out because its one page has no transaction table.

| | Synthetic (35) | Downloaded (14) |
|---|---|---|
| Row accuracy | 89.7% | 54.5% |
| Cell accuracy | 92.9% | 58.6% |
| Reconciled | 88.6% | 53.8% (of 13; one statement is not reconcilable) |

On the downloaded set the Rust app fails on multi-line cells with watermark
text (astra, meridian, northstar: whole pages collapse into one or two rows),
adds empty columns on the European layouts (deutschebank, ing, santander), and
splits a description into sub-columns (statementsensei).

## Baseline: original Rust app (now removed) on the synthetic set (2026-12-18)

35 synthetic statements from 10 layouts, 1 to 4 pages each, 1,802 expected rows.
Run on Linux with PDFium build 161.0.8206. The Rust app has since been removed,
so this can no longer be re-run.

| Metric | Score |
|---|---|
| Row accuracy | 89.7% |
| Cell accuracy | 92.9% |
| Reconciled | 88.6% (31 of 35) |
| Crashes | 0 |

Perfect on the ruled-grid and fixed-width layouts. The failures are:

- Wrapped descriptions become extra rows instead of joining the row above
  (northwind, redwood, sterling, kestrel, ironbridge).
- Text from the end of a long description lands in the amount column.
- Two-line column headers become two rows, and are repeated on later pages.
- On some last pages the page header and footer are pulled into the table,
  which breaks reconciliation (meridian, harbor).

Details per statement are in `baselines/rust.json`. The synthetic layouts are
cleaner than real statements, so expect lower scores once real ones are added.
