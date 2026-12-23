import pytest

from hergomesh import __main__ as start
from hergomesh.config import Config
from hergomesh.lock import AlreadyRunning, only_copy


def test_a_second_copy_on_the_same_city_is_refused_until_the_first_ends(tmp_path):
    path = str(tmp_path / "city.db")
    first = only_copy(path)
    with pytest.raises(AlreadyRunning):
        only_copy(path)
    first.close()
    only_copy(path).close()  # the file that is left behind locks nobody out


def test_the_same_city_by_another_path_is_the_same_city(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    with only_copy("city.db"), pytest.raises(AlreadyRunning):
        only_copy(str(tmp_path / "city.db"))


def test_two_different_cities_can_run_together(tmp_path):
    with only_copy(str(tmp_path / "a.db")), only_copy(str(tmp_path / "b.db")):
        pass


def test_the_bot_does_not_start_twice(tmp_path, monkeypatch):
    pytest.importorskip("aiogram")
    path = str(tmp_path / "city.db")
    logs = tmp_path / "logs"
    monkeypatch.setattr(start, "load_config",
                        lambda: Config("42:TEST", None, None, path, 3, [], str(logs)))
    monkeypatch.setattr(start, "supports_python", lambda version: True)
    monkeypatch.setattr(start.asyncio, "run", lambda work: (work.close(), pytest.fail("it started")))
    with only_copy(path), pytest.raises(SystemExit, match="already running"):
        start.main()
    assert not (tmp_path / "city.db").exists() and not logs.exists()
