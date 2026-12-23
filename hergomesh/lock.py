"""One copy of the bot for each city.

A second copy would give back the energy of plans that the first one is still playing, and
both would close the same events.
"""

import os
from pathlib import Path

try:
    import fcntl
except ImportError:  # Windows: no lock there
    fcntl = None


class AlreadyRunning(Exception):
    pass


def only_copy(db_path):
    """Lock this city until the returned file is closed. The system also frees the lock when the
    process ends in any way, so the file may stay behind; deleting it would break the lock."""
    path = Path(db_path).resolve()
    file = path.with_name(path.name + ".lock").open("a+", encoding="utf-8")
    try:
        if fcntl:
            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        file.seek(0)
        pid = file.read().strip()
        file.close()
        raise AlreadyRunning(f"process {pid}" if pid else "unknown process") from None
    file.truncate(0)
    file.write(str(os.getpid()))
    file.flush()
    return file
