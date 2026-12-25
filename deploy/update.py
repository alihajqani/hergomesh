"""Put a new version of the bot on this server. scripts/deploy.py uploads this and starts it as root.

It runs by itself, so a lost connection does not stop it halfway. The new version has to run and reach
Telegram, or the old one comes back. Only the standard library, because it runs outside of the bot.
"""

import argparse
import fcntl
import os
import shutil
import sqlite3
import subprocess
import tarfile
import time
from contextlib import closing
from pathlib import Path

QUIET = 60  # seconds to wait for the referee to finish a plan
HEALTHY = 90  # seconds that a version gets to reach Telegram
STEADY = 15  # seconds that it then has to stay up
WAITING = ("open_plans", "waiting")  # players who wait for the referee


def move(source, target):
    source.rename(target)


def copy_city(root, version) -> Path:
    """The database as it is while the bot is stopped. The bot deletes this copy after 14 days."""
    city = root / "data" / "hergomesh.db"
    folder = root / "data" / "backups"
    folder.mkdir(mode=0o700, exist_ok=True)
    copy = folder / f"update-{version[:12]}-{int(time.time())}.db"
    os.close(os.open(copy, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
    with (closing(sqlite3.connect(f"{city.as_uri()}?mode=ro", uri=True)) as live,
          closing(sqlite3.connect(copy)) as made):
        live.backup(made)
        made.execute("PRAGMA journal_mode=DELETE")
        if made.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise sqlite3.DatabaseError("the copy is broken")
    _same_owner(city, folder, copy)
    return copy


def _same_owner(city, *paths):
    owner = city.stat()
    for path in paths:
        os.chown(path, owner.st_uid, owner.st_gid)


def _somebody_waits(root) -> bool:
    with closing(sqlite3.connect(f"{(root / 'data' / 'hergomesh.db').as_uri()}?mode=ro", uri=True)) as db:
        return any(db.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone() for table in WAITING)


def answered(city, since) -> bool:
    """Whether Telegram has answered the bot after this moment."""
    try:
        with closing(sqlite3.connect(f"{Path(city).as_uri()}?mode=ro", uri=True)) as db:
            row = db.execute("SELECT value FROM meta WHERE key='telegram_at'").fetchone()
    except sqlite3.Error:
        return False
    return row is not None and float(row[0]) >= since


def _put_back(root, moved, added):
    for name in reversed(added):
        path = root / name
        shutil.rmtree(path) if path.is_dir() else path.unlink()
    for name in reversed(moved):
        move(root / ".previous" / name, root / name)


def _city_back(root, copy):
    """The new version changed the database so that the old one cannot use it. Keep the changed one."""
    data = root / "data"
    broken = data / f"broken-{int(time.time())}"
    broken.mkdir(mode=0o700)
    for path in data.glob("hergomesh.db*"):
        path.rename(broken / path.name)
    shutil.copyfile(copy, data / "hergomesh.db")
    (data / "hergomesh.db").chmod(0o600)
    _same_owner(broken / "hergomesh.db", broken, data / "hergomesh.db")


def _restart(systemctl, healthy, change=lambda: None) -> bool:
    """Stop, change something, start. Only what happens after the stop counts for the version that starts."""
    systemctl("stop")
    since = time.time()
    change()
    systemctl("start")
    return healthy(since)


def update(root, archive, version, systemctl, healthy, pip, now=False, packages=False, sleep=time.sleep) -> str:
    fresh, previous = root / ".next", root / ".previous"
    shutil.rmtree(fresh, ignore_errors=True)
    with tarfile.open(archive) as tar:
        tar.extractall(fresh, filter="data")
    (fresh / "VERSION").write_text(version)
    other = (fresh / "pyproject.toml").read_bytes() != (root / "pyproject.toml").read_bytes()
    if other and not packages:
        return "refused: other packages in pyproject.toml, this needs --packages"
    for left in range(QUIET, -1, -5):
        if now or not _somebody_waits(root):
            break
        if left:
            sleep(5)
    else:
        return "refused: somebody waits for the referee"
    if other:
        try:
            pip()
        except Exception as error:
            return f"refused: the packages were not installed: {error}"
    copy, moved, added = None, [], []

    def swap():
        nonlocal copy
        copy = copy_city(root, version)
        shutil.rmtree(previous, ignore_errors=True)
        previous.mkdir()
        for path in sorted(fresh.iterdir()):
            if (root / path.name).exists():
                move(root / path.name, previous / path.name)
                moved.append(path.name)
            move(path, root / path.name)
            added.append(path.name)

    try:
        if _restart(systemctl, healthy, swap):
            return "ok"
        print("the new version does not run or does not reach Telegram", flush=True)
    except Exception as error:
        print(f"the update failed: {type(error).__name__}: {error}", flush=True)
    try:
        systemctl("stop")
    except Exception as error:  # the old code has to come back anyway
        print(f"stopping failed: {error}", flush=True)
    since = time.time()
    _put_back(root, moved, added)
    systemctl("start")
    if healthy(since):
        return "back"
    if copy and _restart(systemctl, healthy, lambda: _city_back(root, copy)):
        return "back with the copy of the database"
    return "BROKEN: the old version does not run either"


# ---- on the real server

def _systemctl(unit):
    return lambda word: subprocess.run(["systemctl", word, unit], check=True)


def _watch(unit, city):
    """Whether the version that was just started reaches Telegram and stays up."""
    def show():
        shown = subprocess.run(["systemctl", "show", unit, "-p", "ActiveState", "-p", "MainPID", "--value"],
                               capture_output=True, text=True, check=True).stdout.split()
        return shown if "active" in shown else None

    def healthy(since):
        until = time.time() + HEALTHY
        while time.time() < until:
            time.sleep(2)
            if answered(city, since) and (first := show()):
                time.sleep(STEADY)
                return show() == first  # the same process
        return False
    return healthy


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("archive", type=Path)
    parser.add_argument("version")
    parser.add_argument("--root", type=Path, default=Path("/opt/hergomesh"))
    parser.add_argument("--unit", default="hergomesh")
    parser.add_argument("--now", action="store_true")
    parser.add_argument("--packages", action="store_true")
    wish = parser.parse_args()
    root = wish.root
    with open(root / ".update.lock", "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("RESULT refused: another update is running", flush=True)
            return
        pip = [str(root / ".venv/bin/pip"), "install", "-q", "--disable-pip-version-check"]
        try:
            result = update(
                root, wish.archive, wish.version, _systemctl(wish.unit), _watch(wish.unit, root / "data/hergomesh.db"),
                lambda: subprocess.run([*pip, *_packages(root / ".next/pyproject.toml")], check=True),
                wish.now, wish.packages)
        except Exception as error:
            result = f"BROKEN: {type(error).__name__}: {error}"
        print(f"RESULT {result}", flush=True)


def _packages(path) -> list:
    import tomllib
    return tomllib.loads(path.read_text())["project"]["dependencies"]


if __name__ == "__main__":
    main()
