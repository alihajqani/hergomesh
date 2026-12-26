"""The pictures of the square: which ones the bot uses, and how their ids are saved."""

import asyncio
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import banners
from hergomesh.bot.square import load_pictures

ALL = {"seat": "a", "passed": "b", "caught": "c"}


@pytest.mark.parametrize("text, found", [
    (json.dumps(ALL), ALL), ("{}", {}), (json.dumps({"seat": "a"}), {}), (json.dumps(ALL | {"seat": ""}), {}),
    (json.dumps(ALL | {"seat": 5}), {}), ("[]", {}), ("not json", {}), (None, {})])
def test_all_pictures_or_none(tmp_path, text, found):
    path = tmp_path / "pictures.json"
    if text is not None:
        path.write_text(text, encoding="utf-8")
    assert load_pictures(path) == found


def test_the_file_in_the_repository_can_be_read():
    assert set(load_pictures()) in (set(), set(ALL))


class Bot:
    def __init__(self, fails_at=None):
        self.fails_at, self.sent = fails_at, []

    async def send_photo(self, chat_id, photo, caption):
        self.sent.append((chat_id, Path(photo.path).stem))
        if len(self.sent) == self.fails_at:
            raise ConnectionError
        size = len(self.sent)
        return SimpleNamespace(photo=[SimpleNamespace(file_id=f"small{size}", width=90),
                                      SimpleNamespace(file_id=f"big{size}", width=1280),
                                      SimpleNamespace(file_id=f"middle{size}", width=800)])


def test_the_biggest_size_of_each_picture_is_saved(tmp_path):
    bot, path = Bot(), tmp_path / "pictures.json"
    asyncio.run(banners.upload(bot, 99, tmp_path, path))
    assert bot.sent == [(99, "seat"), (99, "passed"), (99, "caught")]
    assert load_pictures(path) == {"seat": "big1", "passed": "big2", "caught": "big3"}


def test_when_one_picture_fails_the_old_ones_stay(tmp_path):
    path = tmp_path / "pictures.json"
    path.write_text(json.dumps(ALL), encoding="utf-8")
    with pytest.raises(ConnectionError):
        asyncio.run(banners.upload(Bot(fails_at=3), 99, tmp_path, path))
    assert load_pictures(path) == ALL
