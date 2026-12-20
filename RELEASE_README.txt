Table Stitcher - first launch on macOS
======================================

Table Stitcher is free, open-source software. It is signed "ad hoc" rather
than with a paid Apple Developer ID, so macOS asks you to confirm it once.

1. Drag TableStitcher.app into the Applications folder, then double-click it.
   macOS says it can't verify the developer. Click Done (or Cancel).

2. Open System Settings > Privacy & Security. Scroll to the Security section,
   find the line about TableStitcher, and click "Open Anyway". Confirm with
   your password or Touch ID. From now on the app opens normally.

3. Only if macOS says the app "is damaged and can't be opened" and shows no
   Open Anyway button: open Terminal and run

       xattr -cr /Applications/TableStitcher.app

   then double-click the app again.

The app works fully offline. It never sends your statements anywhere, has no
telemetry and downloads nothing after installation.

Requirements: a Mac with Apple Silicon (M1 or later) running macOS 13 or later.
The first statement after launch takes a little longer while the models load.
