import random

import pytest

from hergomesh.game.rules import (DISASTER, LEGEND, chain_bonus, clean_text, energy_now, fa, heist_chance,
                                  heist_loot, needed, nickname_ok, normalize, odds, random_nickname, roll,
                                  won)
from hergomesh.store import Store


def test_energy_refills_and_caps():
    assert energy_now(0, 0, 3600) == (2, 3600)
    assert energy_now(0, 0, 3599) == (1, 1800)
    assert energy_now(9, 0, 10**6) == (10, 10**6)


def test_clean_text_removes_contacts():
    out = clean_text(f"see @ali at https://x.ir/a or t.me/abc, call {fa('09123456789')}")
    for bad in ("@", "http", "t.me", fa("0912")):
        assert bad not in out
    assert len(clean_text("a" * 999)) == 300


def test_nickname_rules():
    assert nickname_ok("گربه‌ی مشکوک ۴۷")
    for bad in ("a", "a" * 21, "@x", "#x", "x.com/y", "/start", "a\nb", "a‮b"):
        assert not nickname_ok(bad), repr(bad)


def test_every_random_nickname_is_valid():
    assert all(nickname_ok(random_nickname(random.Random(i))) for i in range(500))


def test_heist_numbers():
    assert heist_chance(3, False) == 30
    assert heist_chance(5, True) == 55
    assert heist_chance(30, True) == 85
    assert heist_loot(3) == 600 and heist_loot(50) == 2000


def test_chain_bonus():
    assert [chain_bonus(n) for n in (1, 2, 11, 40)] == [0, 10, 100, 100]


def test_persian_digits():
    assert fa(1200) == "\u06f1\u06f2\u06f0\u06f0"


def test_phone_numbers_are_removed_however_they_are_written():
    for number in ("0912  345  6789", "0912.345.6789", "0912/345/6789", "0912 - 345 - 6789",
                   fa("0912\u200c345\u200c6789"), "(0912) 345_6789"):
        out = clean_text(f"call {number} tonight")
        assert not any(c.isdigit() for c in out), (number, out)
    assert clean_text("3 people with 2 cars and 100 coins") == "3 people with 2 cars and 100 coins"


def test_nicknames_are_visible_and_cannot_hide_a_difference():
    for bad in ("\u200c\u200c", "علی\u200c", "\u200cعلی", "ع\u200c\u200cلی", "\u3164\u3164",
                "علی\u3164", "علی\u115f", "\u2800\u2800\u2800", "علی\ufe0f", "علی\u034f",
                "ﻋﻠﯽ", "..", "آ."):
        assert not nickname_ok(bad), repr(bad)
    for good in ("کله‌خراب", "گربه‌ی ۴۲", "Ali 2", "محمّد", "ali.k"):
        assert nickname_ok(good), good
    assert normalize("على") == normalize("علي") == "علی"


@pytest.mark.parametrize("mark", ["\u200f", "\u200e", "\u061c", "\u200b", "\u2068", "\u2069", "\u202b", "\u2060", "\ufeff", "\u00ad"])
def test_marks_that_show_nothing_make_no_difference(mark):
    for text in (f"{mark}علی ۲", f"علی ۲{mark}", f"علی{mark} ۲", f"ع{mark}لی ۲", f" {mark} علی ۲ {mark} "):
        assert normalize(text) == "علی ۲", ascii(text)


def test_a_name_that_was_copied_with_a_mark_finds_its_player():
    store = Store(":memory:")
    player = store.create_player(1, "علی ۲", 0)
    assert store.player_by_nick("\u200fعلی ۲\u200e")["id"] == player["id"]
    assert store.nick_prefix("\u2068علی ۲\u2069 رو بزنیم")["id"] == player["id"]


def test_marks_that_change_what_people_see_stay():
    for text in ("کله\u200cخراب", "👨\u200d👩\u200d👧", "محمّد", "❤\ufe0f"):
        assert normalize(text) == text


def test_two_dice_need_the_total_whose_odds_are_closest():
    assert [needed(c) for c in (85, 80, 75, 70, 65, 60, 50, 45, 35, 30, 25, 20, 15, 10, 5)] == \
        [5, 5, 6, 6, 7, 7, 7, 8, 8, 9, 9, 10, 10, 11, 12]


def test_the_odds_of_a_total_are_out_of_thirty_six():
    assert [odds(need) for need in range(2, 13)] == [100, 97, 92, 83, 72, 58, 42, 28, 17, 8, 3]


def test_two_dice_are_rolled():
    rolls = {roll(random.Random(seed)) for seed in range(300)}
    assert all(len(dice) == 2 and set(dice) <= set(range(1, 7)) for dice in rolls)
    assert len(rolls) == 36


def test_double_six_always_wins_and_double_one_always_loses():
    assert won((3, 4), 7) and not won((3, 3), 7)
    assert won(LEGEND, 12) and LEGEND == (6, 6)
    assert not won(DISASTER, 2) and DISASTER == (1, 1)
