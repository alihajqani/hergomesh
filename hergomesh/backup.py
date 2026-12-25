"""A copy of the database, once a day, for when the disk, the program or a person breaks the real one.

SQLite copies a database that is in use, so the game does not stop. A copy gets its final name only
after it was read back, so a half or broken one never takes the place of a good one.
"""

import os
import sqlite3
import time
from contextlib import closing
from pathlib import Path

KEPT = 14  # days
NAME = "hergomesh-%Y-%m-%d.db"


def daily(db_path, folder, now, kept=KEPT) -> Path | None:
    """Make the copy of this day; None when it is there already."""
    folder = Path(folder)
    copy = folder / time.strftime(NAME, time.gmtime(now))
    if copy.exists():
        return None
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    part = copy.with_name(copy.name + ".part")
    try:
        part.unlink(missing_ok=True)  # from a copy that was cut off
        os.close(os.open(part, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))  # it holds Telegram ids
        _copy(Path(db_path), part)
        part.replace(copy)
    finally:
        part.unlink(missing_ok=True)
    for old in sorted(folder.glob("hergomesh-????-??-??.db"))[:-kept]:
        old.unlink()
    for old in folder.glob("update-*.db"):  # from deploy/update.py
        if old.stat().st_mtime < now - kept * 86400:
            old.unlink()
    return copy


def _copy(source, target):
    # Read-only, because a plain connect would make an empty database of a wrong path.
    with (closing(sqlite3.connect(f"{source.resolve().as_uri()}?mode=ro", uri=True)) as live,
          closing(sqlite3.connect(target)) as made):
        live.backup(made)
        made.execute("PRAGMA journal_mode=DELETE")  # so that the copy is one file, without a -wal
        found = made.execute("PRAGMA integrity_check").fetchone()[0]
        if found != "ok":
            raise sqlite3.DatabaseError(f"the copy is broken: {found}")
