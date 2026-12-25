"""Putting a new version on the server: what stays when something goes wrong."""

import importlib.util
import io
import sqlite3
import tarfile
import time
from pathlib import Path

import pytest

from hergomesh.store import Store

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("update", ROOT / "deploy" / "update.py")
update = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(update)


class Server:
    """A folder like /opt/hergomesh, with a stand-in for systemd. `sick` are the versions that do not run."""

    def __init__(self, folder, sick=()):
        self.root, self.sick, self.calls, self.seen = folder / "opt", set(sick), [], []
        (self.root / "data").mkdir(parents=True)
        for name, text in {"hergomesh/code.py": "old", "hergomesh/gone.py": "x", "pyproject.toml": "deps 1",
                           ".env": "KEY=1", "VERSION": "aaa"}.items():
            (self.root / name).parent.mkdir(exist_ok=True)
            (self.root / name).write_text(text)
        self.store = Store(str(self.root / "data" / "hergomesh.db"))
        self.store.create_player(1, "سعید", 0)

    def archive(self, files=None):
        path = self.root.parent / "new.tgz"
        with tarfile.open(path, "w:gz") as tar:
            for name, text in ({"hergomesh/code.py": "new", "pyproject.toml": "deps 1"} | (files or {})).items():
                info = tarfile.TarInfo(name)
                info.size = len(text)
                tar.addfile(info, io.BytesIO(text.encode()))
        return path

    def code(self):
        return (self.root / "hergomesh" / "code.py").read_text()

    def systemctl(self, *words):
        self.calls.append((words[0], self.code()))

    def healthy(self, since):
        self.seen.append(since)
        return self.code() not in self.sick

    def run(self, files=None, **options):
        return update.update(self.root, self.archive(files), "bbb", systemctl=self.systemctl, healthy=self.healthy,
                             pip=lambda: self.calls.append(("pip", self.code())), sleep=lambda s: None, **options)

    def copies(self):
        return list((self.root / "data" / "backups").glob("update-*.db"))


def test_the_new_version_takes_the_place_of_the_old_one(tmp_path):
    server = Server(tmp_path)
    assert server.run() == "ok"
    assert server.code() == "new" and not (server.root / "hergomesh" / "gone.py").exists()
    assert (server.root / "VERSION").read_text() == "bbb" and (server.root / ".env").read_text() == "KEY=1"
    assert server.calls == [("stop", "old"), ("start", "new")]
    copy, = server.copies()
    assert sqlite3.connect(copy).execute("SELECT nickname FROM players").fetchone()[0] == "سعید"
    assert copy.stat().st_mode & 0o777 == 0o600


def test_a_version_that_does_not_run_is_taken_back_and_no_move_is_lost(tmp_path):
    server = Server(tmp_path, sick={"new"})
    start = server.systemctl

    def played_meanwhile(*words):
        start(*words)
        if words[0] == "start" and server.code() == "new":
            server.store.create_player(2, "مینا", 0)

    server.systemctl = played_meanwhile
    assert server.run() == "back"
    assert server.code() == "old" and (server.root / "hergomesh" / "gone.py").exists()
    assert (server.root / "VERSION").read_text() == "aaa" and server.calls[-1] == ("start", "old")
    assert server.store.one("SELECT COUNT(*) FROM players")[0] == 2


def test_when_the_old_version_cannot_read_the_city_any_more_the_copy_comes_back(tmp_path):
    server = Server(tmp_path, sick={"new"})
    start = server.systemctl

    def breaks_the_city(*words):
        start(*words)
        if words[0] == "start" and server.code() == "new":
            server.store.run("ALTER TABLE players RENAME TO people")

    def healthy(since):
        with sqlite3.connect(server.root / "data" / "hergomesh.db") as db:
            return server.code() == "old" and bool(db.execute("SELECT 1 FROM sqlite_master WHERE name='players'").fetchone())

    server.systemctl, server.healthy = breaks_the_city, healthy
    assert server.run() == "back with the copy of the database"
    assert healthy(0) and list((server.root / "data").glob("broken-*/hergomesh.db"))  # nothing is thrown away


def test_nothing_happens_while_the_referee_reads_a_plan(tmp_path):
    server = Server(tmp_path)
    server.store.run("INSERT INTO waiting(player_id, message_id) VALUES(1, 5)")
    assert server.run() == "refused: somebody waits for the referee"
    assert server.calls == [] and server.code() == "old" and server.copies() == []
    assert server.run(now=True) == "ok"


def test_new_packages_need_a_word_of_their_own(tmp_path):
    server = Server(tmp_path)
    assert server.run({"pyproject.toml": "deps 2"}).startswith("refused: other packages")
    assert server.calls == [] and server.code() == "old"
    assert server.run({"pyproject.toml": "deps 2"}, packages=True) == "ok"
    assert server.calls[0] == ("pip", "old")  # before the bot stops


def test_packages_that_cannot_be_installed_leave_the_bot_alone(tmp_path):
    server = Server(tmp_path)

    def fails():
        raise OSError("no network")

    assert update.update(server.root, server.archive({"pyproject.toml": "deps 2"}), "bbb", server.systemctl,
                         server.healthy, fails, packages=True).startswith("refused: the packages")
    assert server.calls == [] and server.code() == "old"


@pytest.mark.parametrize("step", ["stop", "copy", "swap", "start"])
def test_a_failure_at_any_step_leaves_the_old_version_running(tmp_path, monkeypatch, step):
    server, normal = Server(tmp_path), Server.systemctl

    def fails(*args):
        raise OSError("disk full")

    if step in ("stop", "start"):
        def once(*words):
            normal(server, *words)
            if words[0] == step and server.code() == ("old" if step == "stop" else "new"):
                if step == "start" or len(server.calls) == 1:
                    raise OSError("no")
        server.systemctl = once
    elif step == "copy":
        monkeypatch.setattr(update, "copy_city", fails)
    else:
        real, moved = update.move, []

        def half(source, target):
            moved.append(source)
            if len(moved) == 3:
                raise OSError("disk full")
            real(source, target)
        monkeypatch.setattr(update, "move", half)
    assert server.run() == "back"
    assert server.code() == "old" and (server.root / "pyproject.toml").exists() and server.calls[-1] == ("start", "old")
    assert (server.root / "VERSION").read_text() == "aaa"


def test_the_last_contact_of_the_old_version_does_not_count_for_the_new_one(tmp_path):
    """Seen in a rehearsal on 2026-12-25: a version that never reached Telegram was called fine."""
    server = Server(tmp_path)
    normal = server.systemctl

    def until_the_end(*words):
        if words[0] == "stop":
            server.store.meta_set("telegram_at", time.time())  # the old one, at its last moment
        normal(*words)

    server.systemctl = until_the_end
    server.run()
    assert not update.answered(server.root / "data" / "hergomesh.db", server.seen[0])


def test_healthy_means_telegram_answered_after_the_start(tmp_path):
    server = Server(tmp_path)
    database = server.root / "data" / "hergomesh.db"
    assert not update.answered(database, time.time())
    server.store.meta_set("telegram_at", time.time() - 100)
    assert not update.answered(database, time.time() - 50)
    server.store.meta_set("telegram_at", time.time())
    assert update.answered(database, time.time() - 50)
