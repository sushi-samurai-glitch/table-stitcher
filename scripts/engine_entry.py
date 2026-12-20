"""PyInstaller entry point for the bundled engine: same as `python -m engine`.

Set TABLE_STITCHER_DEBUG=1 to send every library's debug log to stderr (the
engine normally silences logging to keep stdout clean). Useful when a frozen
build fails on an import that works in the venv.
"""
import logging
import multiprocessing
import os
import sys

from engine.__main__ import main

if __name__ == "__main__":
    # torch starts multiprocessing's resource tracker, which re-runs this
    # executable; without this the child runs main() and prints the usage line.
    multiprocessing.freeze_support()
    if os.environ.get("TABLE_STITCHER_DEBUG"):
        logging.basicConfig(level=logging.DEBUG, stream=sys.stderr)
        logging.disable = lambda *a, **k: None  # keep main() from muting it
        os.environ.setdefault("TRANSFORMERS_VERBOSITY", "debug")
    sys.exit(main())
