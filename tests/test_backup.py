import asyncio
import logging
import sqlite3
import stat

import pytest

from hergomesh import backup
from hergomesh.store import Store
from test_controller import Town

DAY = 86400
NOON = 20_812 * DAY + 43_200.0  # 2026-12-25


@pytest.fixture
def city(tmp_path):
    store = Store(str(tmp_path / "city.db"))
    store.create_player(1, "شغال زرنگ", NOON)
    return store


def names(folder):
    return sorted(file.name for file in folder.iterdir())


def test_a_copy_holds_what_the_bot_has_just_written(city, tmp_path):
    made = backup.daily(tmp_path / "city.db", tmp_path / "backups", NOON)
    assert made.name == "hergomesh-2026-12-25.db"
    assert names(tmp_path / "backups") == ["hergomesh-2026-12-25.db"]  # one file is all there is to copy
    assert Store(str(made)).player_by_tg(1)["nickname"] == "شغال زرنگ"


def test_there_is_one_copy_a_day(city, tmp_path):
    path, folder = tmp_path / "city.db", tmp_path / "backups"
    assert backup.daily(path, folder, NOON)
    assert backup.daily(path, folder, NOON + 3600) is None
    assert backup.daily(path, folder, NOON + DAY).name == "hergomesh-2026-12-26.db"


def test_old_copies_are_deleted_and_other_files_stay(city, tmp_path):
    path, folder = tmp_path / "city.db", tmp_path / "backups"
    folder.mkdir()
    (folder / "before-the-party.db").write_text("mine")
    for day in range(backup.KEPT + 3):
        backup.daily(path, folder, NOON + day * DAY)
    kept = names(folder)
    assert kept[0] == "before-the-party.db"
    assert len(kept) == 1 + backup.KEPT and kept[1] == "hergomesh-2026-12-28.db"


def test_only_the_owner_of_the_computer_can_read_a_copy(city, tmp_path):
    made = backup.daily(tmp_path / "city.db", tmp_path / "backups", NOON)
    assert stat.S_IMODE(made.stat().st_mode) == 0o600
    assert stat.S_IMODE(made.parent.stat().st_mode) == 0o700


def test_a_copy_that_was_cut_off_does_not_count(city, tmp_path):
    folder = tmp_path / "backups"
    folder.mkdir()
    (folder / "hergomesh-2026-12-25.db.part").write_bytes(b"half a file")
    assert backup.daily(tmp_path / "city.db", folder, NOON)
    assert names(folder) == ["hergomesh-2026-12-25.db"]


def test_a_broken_database_does_not_push_out_the_good_copies(city, tmp_path):
    path, folder = tmp_path / "city.db", tmp_path / "backups"
    backup.daily(path, folder, NOON)
    broken = tmp_path / "broken.db"
    broken.write_bytes(b"SQLite format 3\0" + b"x" * 8000)
    with pytest.raises(sqlite3.Error):
        backup.daily(broken, folder, NOON + DAY)
    assert names(folder) == ["hergomesh-2026-12-25.db"]


def test_a_missing_database_is_an_error_and_makes_no_empty_file(tmp_path):
    with pytest.raises(sqlite3.Error):
        backup.daily(tmp_path / "nothing.db", tmp_path / "backups", NOON)
    assert not (tmp_path / "nothing.db").exists() and names(tmp_path / "backups") == []


# ---- in the bot

def test_the_bot_makes_the_copy_by_itself_and_looks_again_every_hour():
    asked = []
    town = Town(start=NOON, backup=asked.append)
    town.tick()
    town.tick(after=3)
    assert asked == [NOON]
    town.tick(after=3600)
    assert len(asked) == 2


def test_overlapping_ticks_make_one_copy():
    asked = []
    town = Town(start=NOON, backup=asked.append)

    async def both():
        await asyncio.gather(town.app.tick(), town.app.tick())

    town.run(both())
    assert asked == [NOON]


def test_a_failed_copy_is_an_error_for_the_owner_and_the_game_goes_on(caplog):
    def full(now):
        raise OSError("No space left on device")

    town = Town(start=NOON, backup=full)
    with caplog.at_level(logging.ERROR):
        town.tick()
        town.tick(after=3)
    assert [r.message for r in caplog.records] == ["the daily copy of the database failed"]
    town.dm(1, "/start")
    assert town.sent


def test_copies_from_before_an_update_go_after_the_same_time(tmp_path):
    """Players are told that a deleted account is in no copy after that many days."""
    import os
    Store(str(tmp_path / "city.db")).db.close()
    folder, now = tmp_path / "copies", 1_800_000_000.0
    folder.mkdir()
    for name, days in (("update-old.db", backup.KEPT + 1), ("update-new.db", 2)):
        (folder / name).write_bytes(b"x")
        os.utime(folder / name, (now - days * 86400,) * 2)
    backup.daily(str(tmp_path / "city.db"), folder, now)
    assert [path.name for path in folder.glob("update-*")] == ["update-new.db"]
