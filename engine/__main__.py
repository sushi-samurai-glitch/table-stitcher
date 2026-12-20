"""Command line: `python -m engine statement.pdf` prints one JSON line.

`python -m engine --recheck` reads a fixed table as JSON on stdin and prints
it with fresh row statuses (see engine.recheck).

Output: {"tables": [[[cell, ...], ...]], "header_rows": 0|1, "rows": [...],
"warnings": [...]}, or {"error": "..."} with exit status 1.
"""
import json
import logging
import sys


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1 or argv[0] in ("-h", "--help"):
        print("usage: engine <statement.pdf>\n       engine --recheck < fixed.json", file=sys.stderr)
        return 2
    logging.disable(logging.WARNING)  # keep stdout clean; Docling logs a lot
    try:
        if argv[0] == "--recheck":
            from . import recheck
            result = recheck(json.loads(sys.stdin.read()))
        else:
            from . import extract_tables
            result = extract_tables(argv[0])
    except Exception as e:  # report, don't crash: the app shows the message
        print(json.dumps({"error": f"{type(e).__name__}: {e}"}))
        return 1
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
