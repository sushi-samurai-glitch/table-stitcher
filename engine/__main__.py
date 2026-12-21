"""Command line: `python -m engine statement.pdf` prints one JSON line.

`python -m engine --recheck` reads a fixed table as JSON on stdin and prints
it with fresh row statuses (see engine.recheck).

`python -m engine --sequence` reads several statements' results as JSON on
stdin and prints how they follow on from each other (see engine.sequence).

`python -m engine --batch a.pdf b.pdf ...` reads several statements in one run
(the models load once) and prints {"statements": [result, ...], "sequence": ...};
a statement that can't be read has {"error": "..."} in its place.

Output: {"tables": [[[cell, ...], ...]], "header_rows": 0|1, "rows": [...],
"warnings": [...]}, or {"error": "..."} with exit status 1.
"""
import json
import logging
import sys


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    batch = bool(argv) and argv[0] == "--batch"
    if (len(argv) < 2 if batch else len(argv) != 1) or argv[0] in ("-h", "--help"):
        print("usage: engine <statement.pdf>\n       engine --batch <a.pdf> <b.pdf> ...\n"
              "       engine --recheck < fixed.json\n       engine --sequence < statements.json",
              file=sys.stderr)
        return 2
    logging.disable(logging.WARNING)  # keep stdout clean; Docling logs a lot
    try:
        if argv[0] == "--recheck":
            from . import recheck
            result = recheck(json.loads(sys.stdin.read()))
        elif argv[0] == "--sequence":
            from .sequence import check_sequence
            result = check_sequence(json.loads(sys.stdin.read()))
        elif batch:
            from . import extract_batch
            result = extract_batch(argv[1:])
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
