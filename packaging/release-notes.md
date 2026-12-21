Table Stitcher 0.2.0 reads several statements at once. Everything still runs offline on your Mac.

**New: several statements at once**

- Drop in a whole year of monthly statements, or pick them all in Open. They are read one after another, and the first one opens for review while the rest are still loading.
- A sidebar lists the statements in order, with each one's dates and whether it has rows to review. When you finish one, "Next to review" takes you to the next.
- The app checks that each statement opens at the balance the previous one closed with. A missing month, overlapping dates or the same statement added twice is flagged, with the amount it is off by.
- Export one file per statement into a folder (existing files are never overwritten), or one combined CSV or Excel file with a column naming the statement. The Excel file also has a sheet for each statement and a sheet with the checks.
- Opening a single statement works exactly as before.

**Also:** clearer text sizes and dates in the new screens.

**Install**

Download `TableStitcher_…_aarch64.dmg` below, open it and drag TableStitcher into Applications. The app is signed ad hoc rather than with a paid Apple Developer ID, so the first time you open it, go to System Settings > Privacy & Security and click Open Anyway. The full steps are in "Read Me First.txt" inside the .dmg.

Requires a Mac with Apple Silicon (M1 or later) and macOS 13 or later.

**Accuracy:** unchanged from 0.1.0. On the test set of 49 statements from 24 layouts, 99.6% of rows and 99.8% of cells come out exactly right, every statement reconciles, and no row marked OK is wrong.

Found a layout it gets wrong? See CONTRIBUTING.md for how to add it as a test case without sharing real data.
