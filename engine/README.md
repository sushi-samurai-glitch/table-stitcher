# Extraction engine

Phase 2 of the redesign plan: a bank statement PDF goes in, one transaction
table comes out as JSON. Fully offline.

```sh
python3 -m venv .venv && .venv/bin/pip install -r engine/requirements.txt
.venv/bin/python -m engine statement.pdf
.venv/bin/python eval/run.py --engine ".venv/bin/python -m engine {pdf}"
```

The first run needs the Docling models in the local Hugging Face cache
(`docling-project/docling-models` and `docling-project/docling-layout-heron`,
already there from the Phase 1 spike). At runtime the engine sets
`HF_HUB_OFFLINE=1`, so it never downloads anything. To point it at a bundled
model folder instead (Phase 4), set `TABLE_STITCHER_MODELS` to a Docling
artifacts folder:

```
$TABLE_STITCHER_MODELS/
  docling-project--docling-models/model_artifacts/tableformer/accurate/...
  docling-project--docling-layout-heron/{config.json,model.safetensors,preprocessor_config.json}
```

## Output

One JSON line on stdout:

```json
{"tables": [[["Date", "Description", "Debit", "Credit", "Balance"], ["03/01", "...", "", "12.00", "1,234.56"]]],
 "header_rows": 1,
 "rows": [{"page": 1, "y0": 225.4, "y1": 232.2}],
 "warnings": []}
```

- `tables[0]` is the transaction table: the header row (when one was found)
  and then every transaction row, with cell text exactly as printed.
- `rows[i]` says where body row `i` sits: page number and its top and bottom
  in PDF points from the top of the page (for the review cards' page crops).
- `ocr_pages` lists pages read with Apple Vision; `warnings` lists anything
  the app should show.
- On failure: `{"error": "..."}` and exit status 1.

Each `rows[i]` also carries the result of the balance checks (Phase 3):

```json
{"page": 1, "y0": 225.4, "y1": 232.2,
 "status": "ok", "reason": "balance adds up", "amount": "-12.00", "balance": "1234.56"}
```

- `status` is `ok` (its numbers are confirmed by the statement's own
  arithmetic), `review` (a check failed or a cell can't be read; `reason`
  says which) or `unverified` (nothing to check it against, such as the first
  row of a statement that prints no opening balance).
- `amount` is the row's money as one signed number, credits positive, and
  `balance` the running balance, both as plain decimals (`"-1105.30"`),
  whatever the statement's number format.
- `join_uncertain: true` marks a row next to a description line that sat
  evenly between two transactions; such rows are always `review`.

Rows the app shows as review cards carry two more keys:

- `crop`: `{"src": "data:image/png;base64,...", "top": 203.4, "bottom": 254.2}`,
  a strip of the page around a `review` row (top and bottom in PDF points from
  the top of the page). At most 150 per statement.
- `split`: on the upper row of a `join_uncertain` pair, `{"keep": [...], "move":
  [...]}`: the row's cells without the uncertain description line, and that
  line's cells. Moving the line to the row below is the card's quick fix.

and the result has a `verification` block:

```json
{"number_format": "us",
 "columns": {"date": "Date", "description": "Description", "balance": "Balance",
             "debit": "Paid out", "credit": "Paid in"},
 "opening_balance": "5245.42", "opening_source": "table",
 "closing_balance": "4,983.19", "closing_matches": true,
 "reconciled": true, "rows": {"ok": 21, "review": 0, "unverified": 0}, "notes": []}
```

It also holds `column_index` (the same roles as column numbers, plus `sign`)
and `printed` (the opening and closing balances read from the statement text,
as `[value, printed text]`), which a re-check reuses.

`reconciled` is true only when every row is `ok`. The cell text in `tables`
stays exactly as printed, except that an amount the checks show is in the
wrong one of the debit and credit columns is moved to the other one.

## How it works

| File | Job |
|---|---|
| `extract.py` | Every word with its exact position, from the PDF text layer (pypdfium2). Rotated text such as diagonal watermarks is skipped. Pages with no text layer are read with Apple Vision through `ocrmac` on macOS. |
| `structure.py` | Docling's layout model and TableFormer (accurate mode) find tables, their columns, rows and header rows. Only the geometry is used, never the model's text. |
| `semantics.py` | Reads the table's meaning. Detects US or European number format, then tries every way the number columns can be a balance plus a signed amount or a debit and credit pair, and keeps the one under which the most balances add up. Header words only break ties, so it works on any language and on columns with no titles. Amounts are parsed as `Decimal` (`1,234.56`, `1.234,56`, `(1.00)`, `1.00-`, `1.00 DR`, currency codes and symbols). |
| `verify.py` | Checks every row: the previous balance plus the amounts since equals the balance printed on the row. The opening balance comes from a "Balance brought forward" style first row or from a labelled amount in the statement text (Opening balance, Alter Saldo, Saldo anterior...), and the last balance is checked against the printed closing balance. With no balance column, opening plus every amount must equal the printed closing balance. A failed check first tries moving one amount to the other of the debit and credit columns. |
| `stitch.py` | Builds the one table. The model table with the most date-and-amount lines sets the column layout for every page. Words are split into those columns line by line. A line starts a new row when it brings a second date or a second line of amounts; other lines (wrapped descriptions, a lone `CR`) join their row, including a description's first line printed above a centred date. Repeated headers, page-break "carried/brought forward" lines and subtotal lines are dropped. DR/CR-only and untitled columns merge into the column on their left. Pages where the model found no table use the same layout. |

## Score (eval set, 49 statements, run in a Linux workspace)

| Engine | Row accuracy | Cell accuracy | Reconciled | Crashes |
|---|---|---|---|---|
| Rust app (baseline) | 79.7% | 83.1% | 79.2% | 0 |
| Docling spike, naive stitching (`docling_v1m`) | 85.8% | 87.9% | 83.3% | 0 |
| This engine (`engine_v1`) | 99.6% | 99.8% | 100.0% | 0 |

The only statement below 98% rows is `transtractor_sample`, a parser torture
test: when a description's first line sits above a line with the amount and
the spacing is even, the engine joins it to the row above instead. Phase 3's
balance check is the place to fix that (try the other join when a row fails).

## Balance checks (Phase 3)

Run with `python3 eval/run.py --engine ...`; the scorer reads the row statuses
and prints a ROW CHECKS line. Unit tests: `python -m unittest discover engine/tests`.

| Measure (48 statements that add up by themselves) | Result |
|---|---|
| Statements where no row needs review | 100% (48 of 48) |
| Statements where every row is `ok` | 87.5% (42 of 48) |
| Rows marked `ok` that are wrong | 0 of 2,170 |

The six statements that are not fully `ok` print no opening balance
(`synth_northwind_*`, `icici_in`, `sbi_in`), so their first row's amount
can't be checked and is `unverified`; every other row in them is `ok`.
It was decided (2026-12-18) that `unverified` rows get a badge in the app but no
review card, so the Phase 3 gate counts statements where no row needs review:
48 of 48, which passes.
On `transtractor_sample` (not counted above, because the statement itself
misprints a balance) the checks flag the misprinted balance, the rows whose
description lines were joined to the wrong transaction, and a stray second
table on the last page, and mark none of its wrong rows `ok`.

## Notes for Phase 3 and 4

- Docling uses its pypdfium2 backend on purpose. With the default
  docling-parse backend, the layout model found almost no tables on Linux
  because of how that backend renders pages. Re-run the eval on the Mac to
  confirm the scores there.
- TableFormer gives up on very long tables (more than about 40 rows on one
  page hit its 1,024-step decode limit). The engine then uses the table's box
  with the layout from the other pages, which handled the one case in the set.
- Speed: the full set took 854 s on 4 CPU cores, about 17 s per statement
  including loading the models in each new process. Long pages are the slow
  ones. Phase 4 can keep one sidecar process alive to load the models once.

## Re-check after a fix (Phase 5)

```sh
.venv/bin/python -m engine --recheck < fixed.json
```

The app sends the table the user fixed on a review card: `{"pdf": path,
"tables": [table], "header_rows": 1, "rows": [...], "verification": <the first
run's block>}`. The engine re-runs only `verify.py`, reusing the first run's
column roles, number format and printed balances, so a fix can't make it read
the columns differently. It loads no model. Keys the app adds to rows (such as
`confirmed`, for "It's right as printed") are kept. New `review` rows get crops.

## Several statements at once

```sh
.venv/bin/python -m engine --batch jan.pdf feb.pdf mar.pdf   # models load once
.venv/bin/python -m engine --sequence < statements.json      # no model
```

`--batch` reads each PDF as usual and prints `{"statements": [result, ...],
"sequence": ...}`; a PDF that can't be read gets `{"error": ...}` in its place
and is left out of the sequence check. The app reads a batch one PDF per
engine run, so the first statement can be reviewed while the rest are read,
then sends the results to `--sequence` (`[{"name": file name, "result": engine
result}, ...]`). `sequence.py` puts the statements in order and checks each
step between two of them:

- **Order:** by the dates in the date column when every statement has dates
  with a year (`03/04/2025` is read day first or month first, whichever fits
  every date of the statement; a part that changes from row to row is the day).
  Otherwise by the balances: a statement whose opening balance is another one's
  closing balance comes right after it. Then the order given.
- **Each step:** `continues` when the next statement opens at this one's
  closing balance (the printed closing balance when the table falls short of
  it, else the table's last balance), `gap` when it doesn't (a statement may be
  missing, or they are from different accounts), `overlap` when the next one
  starts before this one ends, `duplicate` when every row is the same, and
  `unchecked` when a balance is missing. Amounts are Decimal: a step matches to
  the cent or not at all.

It only reads results: a statement's own table and row checks don't change, so
the eval set scores the same.
