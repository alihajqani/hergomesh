"""Turn the journal into one readable text, to give to an AI that helps improve the game.

    python3 scripts/journal_export.py                       # every day kept
    python3 scripts/journal_export.py 2026-12-21            # one day
    python3 scripts/journal_export.py 2026-12-20 2026-12-21 -o week.md

The journal is in LOG_DIR (default: logs). Telegram ids and phone numbers are not in it.
"""

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # to run without installing

from hergomesh import digest
from hergomesh.config import load_config
from hergomesh.journal import DAY, Journal


def _day(text):
    return time.mktime(time.strptime(text, "%Y-%m-%d"))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("first", nargs="?", help="first day, YYYY-MM-DD (default: the oldest)")
    parser.add_argument("last", nargs="?", help="last day, YYYY-MM-DD (default: the first day,"
                                                " or today without a first day)")
    parser.add_argument("-o", "--out", help="write here instead of the screen")
    parser.add_argument("--folder", help="the journal folder (default: LOG_DIR)")
    args = parser.parse_args()

    folder = Path(args.folder or load_config().log_dir)
    days = sorted(folder.glob("journal-*.jsonl"))
    if not days:
        sys.exit(f"no journal in {folder}")
    oldest = days[0].stem.removeprefix("journal-")
    since = _day(args.first or oldest)
    last = args.last or args.first or time.strftime("%Y-%m-%d")
    text = digest.export(Journal(folder).read(since, _day(last) + DAY))
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
        print(f"written: {args.out}")
    else:
        print(text)


if __name__ == "__main__":
    main()
