"""What the journal tells about the players: visits, what is used, where people stop."""

import pytest

from hergomesh import behavior
from hergomesh.bot import controller

ONE, TWO = "بازیکن ۱ «گربه»", "بازیکن ۱۲ «موش»"
START = 1_000_000.0
MIN = 60


def entry(minutes, kind, text="", actor=ONE, **fields):
    return {"at": START + minutes * MIN, "kind": kind, "actor": actor, "text": text, **fields}


def study(entries, born=None, until=START + 86400):
    return behavior.study(entries, born or {}, START, until)


def test_a_silence_of_half_an_hour_ends_a_visit():
    found = study([entry(0, "player", "/start"), entry(29, "tap", "x", data="gym"),
                   entry(59, "tap", "x", data="gym"), entry(70, "page", "open", via="page")])
    assert [(v.start, v.seconds) for v in found.visits] == [(START, 29 * MIN), (START + 59 * MIN, 11 * MIN)]
    assert found.players == {1: found.players[1]} and len(found.players[1].visits) == 2


def test_only_what_a_player_does_counts():
    found = study([entry(0, "bot", "hi"), entry(1, "popup", "p"), entry(2, "dice", "۳"),
                   entry(3, "model", "", actor=ONE), entry(4, "log", "boom", actor="شهر")])
    assert not found.visits and not found.players


def test_a_group_line_belongs_to_the_player_who_wrote_it():
    found = study([entry(0, "player", "/top", actor="گروه محله‌ی ونک", by=TWO),
                   entry(1, "tap", "دعوا", actor="میدون"), entry(2, "tap", "x", actor="گروه محله‌ی ونک")])
    assert list(found.players) == [12] and len(found.visits) == 1


def test_new_players_returning_ones_and_who_blocked():
    found = study([entry(0, "player", "/start"), entry(1, "player", "/me", actor=TWO), entry(2, "block", actor=TWO)],
                  born={1: START - 5, 12: START + 1})
    assert (found.new, found.returning, found.blocked) == (1, 1, [12])


def test_what_is_used_is_grouped_by_what_it_is_not_by_what_it_said():
    found = study([entry(0, "tap", "کار اول", data="scene:1"), entry(1, "tap", "کار دوم", data="scene:2"),
                   entry(2, "player", "🎲 بریم خلاف"), entry(3, "player", "/plan بانک رو بزنم"),
                   entry(4, "player", "می‌خوام فرار کنم"), entry(5, "page", "tab:me", via="page")])
    assert found.used == {"دیدن یه کار": 2, "کلید «🎲 بریم خلاف»": 1, "دستور /plan": 1, "متن آزاد": 1}
    assert found.shown == {"تب «من»": 1}
    assert "بانک" not in str(found.used) + str(found.last)  # what a player wrote stays in the journal


def test_where_a_visit_ends_leaves_out_closing_the_page():
    found = study([entry(0, "tap", "x", data="gym"), entry(1, "page", "hide", via="page")])
    assert list(found.last) == ["باشگاه"] and found.visits[0].seconds == MIN


def test_where_actions_came_from():
    found = study([entry(0, "tap", "x", data="gym"), entry(1, "tap", "x", data="gym", via="page"),
                   entry(2, "page", "open", via="page")])
    assert (found.chat, found.page, found.opened) == (1, 1, 1)


def test_an_empty_time_has_nothing():
    found = study([])
    assert (found.visits, found.players, found.new, found.median) == ([], {}, 0, 0)


def test_every_button_has_a_name():
    assert set(controller.BUTTONS) - set(behavior.BUTTONS) == set()


def page(minutes, text, actor=ONE):
    return entry(minutes, "page", text, actor=actor, via="page")


def test_the_funnel_of_the_intro_counts_each_player_once():
    found = study([
        entry(0, "intro", "offered"), entry(0, "intro", "offered", actor=TWO),
        page(1, "intro:1"), page(2, "intro:2"), page(3, "intro:4"), page(4, "intro:way:run"), page(5, "intro:8"),
        page(6, "intro:done"), entry(7, "tap", "x", data="scout", via="page"),
        page(8, "intro:1"), page(9, "intro:8"), page(10, "intro:done"),  # watched again
        page(1, "intro:1", TWO), page(2, "intro:skip:1", TWO), page(3, "intro:way:write", TWO),
    ])
    assert found.intro["offered"] == found.intro["1"] == {1, 12}
    assert found.intro["8"] == found.intro["done"] == found.intro["run"] == found.intro["step"] == {1}
    assert found.intro["skipped"] == found.intro["write"] == {12}
    assert "معرفی، قاب ۸" not in found.shown and found.last["معرفی، انتخاب"] == 1


def test_the_offer_alone_is_no_visit_and_a_choice_in_the_chat_is_told_apart():
    found = study([entry(0, "intro", "offered")])
    assert found.intro == {"offered": {1}} and not found.visits
    found = study([entry(0, "intro", "offered"), entry(1, "tap", "x", data="open:run")])
    assert found.intro["chat"] == {1}
    assert not study([entry(0, "tap", "x", data="gym")]).intro


def test_who_came_back_on_another_day_after_the_intro():
    found = study([page(0, "intro:1"), entry(24 * 60, "tap", "x", data="gym")], until=START + 3 * 86400)
    assert found.intro["back"] == {1}
