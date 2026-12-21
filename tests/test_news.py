import asyncio

import pytest

from fakes import Dice, FakeReferee
from hergomesh import news
from hergomesh.game.errors import Refused
from hergomesh.game.plans import submit_plan
from hergomesh.store import Store

NOW = 100_000.0


def world(stories=1):
    store = Store(":memory:")
    hood = store.neighborhood_for_chat(-1)["id"]
    player = store.create_player(1, "Cat", now=0, neighborhood_id=hood)["id"]
    ids = [news.record(store, player, "other", f"story {i}", i * 10, NOW) for i in range(stories)]
    return store, player, ids


def refused(code, *args):
    with pytest.raises(Refused) as error:
        news.share_story(*args)
    assert error.value.code == code


def test_share_gives_the_group_and_the_story_once():
    store, player, (story,) = world()
    assert news.share_story(store, story, player, NOW) == (-1, "story 0")
    refused("already", store, story, player, NOW)
    refused("not_yours", store, story, 99, NOW)


def test_share_limit_per_group_and_minute():
    store, player, ids = world(5)
    for story in ids[:3]:
        news.share_story(store, story, player, NOW)
    refused("limit", store, ids[3], player, NOW + 59)
    assert news.share_story(store, ids[3], player, NOW + 61)


def test_share_needs_a_group():
    store, player, (story,) = world()
    store.run("UPDATE players SET neighborhood_id=1 WHERE id=?", player)
    refused("no_group", store, story, player, NOW)


def test_three_reports_hide_a_story():
    store, player, (story,) = world()
    assert [news.report(store, story, who) for who in (5, 5, 6, 7, 8)] == [
        False, False, False, True, False]
    refused("hidden", store, story, player, NOW)


def test_titles():
    store, player, _ = world()
    assert news.title(store.player(player)) is None
    store.run("UPDATE players SET thefts=10 WHERE id=?", player)
    assert news.title(store.player(player)) == "thief"
    store.run("UPDATE players SET betrayals=2 WHERE id=?", player)
    assert news.title(store.player(player)) == "traitor"


def test_newspaper_takes_the_five_best_and_skips_hidden():
    store, _, ids = world(7)
    news.hide(store, ids[6])
    paper = asyncio.run(news.newspaper(store, FakeReferee(story=None), NOW + 10))
    assert paper.splitlines() == [f"• story {i}" for i in (5, 4, 3, 2, 1)]
    assert asyncio.run(news.newspaper(store, FakeReferee(story="Headline"), NOW + 10)) == "Headline"
    assert asyncio.run(news.newspaper(store, FakeReferee(), NOW + 90_000)) is None


def test_ban_blocks_the_player_and_hides_the_stories():
    store, player, (story,) = world()
    heist = news.record(store, player, "heist", "a heist", 0, NOW)  # belongs to the whole crew
    assert news.ban(store, player) == [story]
    assert store.one("SELECT hidden FROM actions WHERE id=?", heist)["hidden"] == 0
    assert store.one("SELECT hidden FROM actions WHERE id=?", story)["hidden"] == 1
    with pytest.raises(Refused) as error:
        asyncio.run(submit_plan(store, FakeReferee(), player, "a plan", lambda: NOW, Dice()))
    assert error.value.code == "banned"


def test_newspaper_fits_in_one_telegram_message():
    store, player, _ = world(0)
    for i in range(5):
        news.record(store, player, "heist", "b" * 1500, i, NOW)
    paper = asyncio.run(news.newspaper(store, FakeReferee(story=None), NOW + 10))
    assert len(paper) < 4000


def test_the_author_of_a_story_is_known_but_a_heist_has_none():
    store, player, (story,) = world()
    heist = news.record(store, player, "heist", "a heist", 0, NOW)
    assert news.author(store, story) == player
    assert news.author(store, heist) is None and news.author(store, 999) is None


def test_an_undelivered_share_can_be_tried_again():
    store, player, (story,) = world()
    news.share_story(store, story, player, NOW)
    news.unshare(store, story)
    assert news.share_story(store, story, player, NOW)
