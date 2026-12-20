
The first public release. Table Stitcher turns digital bank statement PDFs into one clean transaction table, fully offline on your Mac.

**What it does**

- Finds the transaction table on every page with a local table model (Docling), and fills the cells with the PDF's own text, so numbers are exactly as printed.
- Merges the pages into one table, drops repeated headers and page-break lines, and joins wrapped descriptions.
- Checks every row against the statement's running balance and the printed opening and closing balances. When everything adds up, you go straight to export. When a row doesn't, you see only that row next to a crop of the page, with one-click fixes.
- Exports CSV, TSV and Excel, or copies straight into Excel or Google Sheets.
- Reads scanned pages with Apple Vision OCR, on your Mac.

**Private by design:** no cloud, no AI service, no account, no telemetry and no downloads after install.

**Install**

Download `TableStitcher_…_aarch64.dmg` below, open it and drag TableStitcher into Applications. The app is signed ad hoc rather than with a paid Apple Developer ID, so the first time you open it, go to System Settings > Privacy & Security and click Open Anyway. The full steps are in "Read Me First.txt" inside the .dmg.

Requires a Mac with Apple Silicon (M1 or later) and macOS 13 or later.

**Accuracy:** on the test set of 49 statements from 24 layouts, 99.6% of rows and 99.8% of cells come out exactly right, every statement reconciles, and no row marked OK is wrong.

Found a layout it gets wrong? See CONTRIBUTING.md for how to add it as a test case without sharing real data.
