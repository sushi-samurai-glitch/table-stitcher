# Contributing

Thanks for helping. Bug reports, fixes and new test statements are all welcome.

The single most useful contribution is **a statement layout that Table
Stitcher gets wrong**, added as a test case. Every pull request is scored
against these test cases in CI, so once a layout is in the set it stays fixed.

## Never upload a real statement

A real bank statement holds names, addresses, account numbers and spending
history. Please don't attach one to an issue or a pull request, even with a
few lines blacked out: black boxes in a PDF often leave the text underneath
readable. Instead, add a **synthetic copy of the layout**, as described below.
Issues and pull requests that contain real statements will be deleted.

## Add a test statement

Each test case is a folder in `eval/statements/<id>/` with three files:

| File | What it holds |
|---|---|
| `statement.pdf` | The statement, with a real text layer (not a scan) |
| `expected.csv` | The transaction table exactly as it should be exported |
| `meta.json` | Column roles, number format, opening and closing balances |

The exact rules for `expected.csv` and `meta.json` are in
[eval/README.md](eval/README.md). In short: the header row once, then every
transaction row with cell text exactly as printed, wrapped descriptions joined
with single spaces, and no page-break leftovers (repeated headers, "carried
forward" lines, subtotals).

### Option A: add a layout to the generator (preferred)

`eval/synth/generate.py` draws fictional statements that copy real-world
layouts: where the columns sit, how dates and amounts are printed, ruling
lines, wrapped descriptions, page breaks. It writes all three files for you,
and they are correct by construction.

1. Look at your statement and note what makes it different: column order and
   titles, number format (`1,234.56` or `1.234,56`), how debits are shown
   (`-`, `( )`, `DR`, a separate column), where lines wrap, what repeats at a
   page break.
2. Add a layout to `generate.py` that reproduces those features with made-up
   names and transactions. The existing layouts (`harbor`, `kestrel`,
   `sterling` and others) are good starting points. Add the new layout to
   `PLAN` near the end of the file so it gets generated.
3. Regenerate: `pip install reportlab && python3 eval/synth/generate.py`.
   The output is deterministic, so existing files don't change.
4. Check the new files add up: `python3 eval/run.py --check --no-private`.

### Option B: hand-make a fictional statement

If a layout is too unusual for the generator, make the PDF any way you like
(a word processor, a spreadsheet exported to PDF) using only made-up names,
addresses, account numbers and transactions. Then write `expected.csv` and
`meta.json` by hand and run `--check` as above. A typo in `expected.csv`
almost always shows up as a balance that doesn't reconcile.

Use a neutral id such as `synth_<layout>_01`. Don't name a real bank in the id
or the PDF.

### Testing with your own real statements, privately

You can still score the engine on your own statements without sharing them:
put them in `eval/private/<id>/` with the same three files. That folder is in
`.gitignore` and is never committed. `eval/run.py` includes it automatically;
pass `--no-private` to leave it out.

## Run the checks locally

```sh
python3.13 -m venv .venv && .venv/bin/pip install -r engine/requirements.txt
.venv/bin/python -m unittest discover engine/tests
HF_HUB_OFFLINE=0 .venv/bin/python eval/run.py --engine ".venv/bin/python -m engine {pdf}" --diff
```

`--diff` shows exactly which rows differ from `expected.csv`. CI runs the same
scorer on `eval/statements/` and fails if any statement stops reconciling, if
any row marked OK is wrong, or if row accuracy drops below 98%.

## Ground rules for code changes

- **The app stays 100% offline.** No network calls at runtime, no telemetry,
  no cloud or AI services, no model downloads after install. A pull request
  that adds any of these won't be merged.
- **Permissive licenses only** (MIT, Apache 2.0, BSD and similar), for code
  and model weights. No GPL, AGPL or LGPL dependencies in the shipped app; in
  particular, not PyMuPDF or Marker. Add any new dependency to
  [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md) in the same pull request.
- **No per-bank templates.** Fix a layout by improving the general logic, and
  add a test statement that shows the fix.
- Keep cell text exactly as printed. Models may decide where things are, but
  the text always comes from the PDF.

## Reporting a bug

Open an issue with the app version, your macOS version, what you expected and
what you got. Describe the layout (column titles, number format, how many
pages) rather than attaching the statement.
