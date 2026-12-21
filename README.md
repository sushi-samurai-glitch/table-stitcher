# Table Stitcher

[![Buy me a coffee](https://img.shields.io/badge/Buy%20me%20a%20coffee-support-FFDD00?logo=buymeacoffee&logoColor=black)](https://buymeacoffee.com/sushi_samurai)

Turn bank statement PDFs into clean transaction tables, fully offline.

Table Stitcher is a free, open-source Mac app. Drop in a digital bank
statement and it gives you one table of transactions, with every page merged,
repeated headers removed and wrapped descriptions joined. It then checks its
own work with the statement's arithmetic: each row's balance must equal the
previous balance plus the row's amount, and the last balance must match the
printed closing balance. When everything adds up, you go straight to export.
When a row doesn't, the app shows you only that row, next to a crop of the
page, with one-click fixes.

- **Private by design.** Nothing leaves your Mac. No cloud, no AI service, no
  telemetry, no downloads after install.
- **No templates.** It works on layouts it has never seen, in any language,
  with US (`1,234.56`) or European (`1.234,56`) numbers.
- **Exports** CSV, TSV and Excel (XLSX), or copy straight to the clipboard.
- **Several statements at once.** Drop a year of monthly statements in one go.
  They are read one after another, you review flagged rows statement by
  statement, and the app checks that each statement opens at the balance the
  one before it closed with, so a missing or duplicated month stands out.
  Export one file per statement, or one combined spreadsheet with a column
  naming the statement (the Excel version also has a sheet per statement and
  a sheet with the checks).

![A statement opened in Table Stitcher: all 51 rows check out](docs/screenshot-table.png)

## Install

1. Download `TableStitcher_<version>_aarch64.dmg` from the
   [latest release](https://github.com/sushi-samurai-glitch/table-stitcher/releases/latest).
2. Open it and drag **TableStitcher** into **Applications**.
3. The app is free and isn't signed with a paid Apple Developer ID, so macOS
   blocks it the first time:

   ![Opening the app the first time: click Done, open System Settings → Privacy & Security, click Open Anyway, then confirm](docs/first-launch.gif)

   1. When macOS says it can't check the app, click **Done**.
   2. Open **System Settings → Privacy & Security** and scroll down to **Security**.
   3. Click **Open Anyway** next to TableStitcher.
   4. Confirm with your password or Touch ID. After that it opens normally.

   If macOS instead says the app "is damaged and can't be opened" and shows no
   Open Anyway button, run `xattr -cr /Applications/TableStitcher.app` in
   Terminal, then open the app again. The same steps are in
   [RELEASE_README.txt](RELEASE_README.txt), which is also inside the `.dmg`.

Needs a Mac with Apple Silicon and macOS 13 or later.

## How it works

```
PDF ─► text with positions ─► table structure ─► column meaning ─► one table ─► balance checks ─► review & export
       pypdfium2               Docling layout       dates, amounts,    pages merged,   every row OK,       React UI
       (Apple Vision OCR        model + TableFormer  debit/credit,      headers         Needs review or
        for scanned pages)                           balance            dropped         Unverified
```

The cell text always comes from the PDF itself, never from a model, so numbers
are exactly as printed. The models only decide where the table, its rows and
its columns are. Details: [engine/README.md](engine/README.md).

The app is a [Tauri](https://tauri.app) shell with a React UI. The extraction
engine is a Python program, frozen with PyInstaller and bundled inside the app
with its models.

| Folder | What's in it |
|---|---|
| `engine/` | The Python extraction engine (`python -m engine statement.pdf` prints JSON) |
| `eval/` | Test statements with known-correct output, and the scorer |
| `src/` | React UI: drop zone, table preview, review cards |
| `src-tauri/` | Tauri shell: runs the engine, file dialogs, exports |
| `scripts/` | Build scripts for the engine, the app and the `.dmg` |

## Accuracy

Measured with `eval/run.py` on 49 statements from 24 layouts (35 synthetic
ones in this repo, 14 public samples kept out of it because their licenses are
unclear):

| | Rows exactly right | Cells exactly right | Statements that reconcile | Rows marked OK that are wrong |
|---|---|---|---|---|
| Table Stitcher | 99.6% | 99.8% | 100% | 0 of 2,170 |

Every pull request runs the public part of this set in CI.

## Build from source

You need a Mac with Apple Silicon, Xcode command line tools, Rust (stable),
Node 22 with pnpm, and Python 3.13.

```sh
git clone https://github.com/sushi-samurai-glitch/table-stitcher.git
cd table-stitcher
pnpm install

# Engine only: install it and try it on a statement
python3.13 -m venv .venv && .venv/bin/pip install -r engine/requirements.txt
HF_HUB_OFFLINE=0 .venv/bin/python -m engine eval/statements/synth_harbor_01/statement.pdf
```

The first engine run with `HF_HUB_OFFLINE=0` downloads the Docling models
into your Hugging Face cache. After that the engine never touches the network.

```sh
pnpm build:app   # freeze the engine, build the .app, re-sign it
pnpm build:dmg   # the same, then package src-tauri/target/release/bundle/dmg/*.dmg
pnpm tauri dev   # run the UI in development (after build-engine.sh has run once)
```

`scripts/build-engine.sh` needs the network once for `pip install` and copies
the models from your Hugging Face cache into the app.

To release, push a version tag (`git tag v0.1.1 && git push origin v0.1.1`). The
[Mac app workflow](.github/workflows/release.yml) builds the `.dmg` on GitHub and
drafts a release with [packaging/release-notes.md](packaging/release-notes.md), to
check and publish by hand.

## Contributing

The most useful contribution is a statement layout the app gets wrong. See
[CONTRIBUTING.md](CONTRIBUTING.md) for how to add one as a test case without
sharing anyone's real data.

## Support

Table Stitcher is free and always will be. If it's useful to you, you can
[buy me a coffee](https://buymeacoffee.com/sushi_samurai) to support my free apps. The app itself never asks: the only
link is a Buy me a coffee button on the About page (TableStitcher > About TableStitcher).

## License

MIT, see [LICENSE](LICENSE). Table Stitcher bundles third-party libraries and
model weights under their own permissive licenses, listed in
[THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md).

Copyright © 2026 sushi_samurai.

Table Stitcher is not affiliated with any bank. Always check exported figures
before you rely on them.
