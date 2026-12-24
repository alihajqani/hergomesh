"""The officer of a player: always the same one, and with a good memory."""

from fakes import Dice
from hergomesh.bot import texts as words
from hergomesh.game import officer, operations as ops, plans, seeds
from hergomesh.web.state import picture
from test_controller import Town
from test_operations import BANK, DAY, NOW, chased, job, ready, world_with_job


def test_a_player_keeps_the_same_officer():
    store, me = world_with_job()
    first = officer.about(store, me, NOW)
    officer.meet(store, me, "jail", BANK, NOW)
    assert first["name"] in seeds.OFFICERS and officer.about(store, me, NOW + DAY)["name"] == first["name"]
    assert (first["met"], officer.about(store, me, NOW)["met"]) == (0, 1)


def test_the_officer_mentions_the_last_meeting():
    store, me = world_with_job()
    officer.meet(store, me, "away", BANK, NOW)
    officer.word(store, me, NOW)
    officer.meet(store, me, "jail", "", NOW + 60)
    text = words.officer_word(officer.word(store, me, NOW + 60))
    assert BANK in text and officer.about(store, me, NOW)["name"] in text


def test_a_word_is_said_once_and_not_much_later():
    store, me = world_with_job()
    officer.meet(store, me, "jail", BANK, NOW)
    assert officer.word(store, me, NOW) and officer.word(store, me, NOW) is None
    officer.meet(store, me, "jail", BANK, NOW)
    assert officer.word(store, me, NOW + 3600) is None


def test_getting_away_makes_the_officer_angry_and_an_arrest_or_time_calms_him():
    store, me = world_with_job()
    for _ in range(5):
        officer.meet(store, me, "away", BANK, NOW)
    assert officer.about(store, me, NOW)["heat"] == officer.TOP
    assert officer.about(store, me, NOW + officer.COOL)["heat"] == officer.TOP - 1
    assert officer.about(store, me, NOW + 9 * officer.COOL)["heat"] == 0
    officer.meet(store, me, "caught", BANK, NOW)
    assert officer.about(store, me, NOW)["heat"] == 0


def test_an_angry_officer_is_harder_to_escape():
    store, me, running = chased()
    calm = ops.flight_odds(store, running.id, False, NOW).chance
    for _ in range(3):
        officer.meet(store, me, "away", BANK, NOW)
    assert ops.flight_odds(store, running.id, False, NOW).chance < calm


def test_the_chase_is_remembered_both_ways():
    store, me, running = chased()
    ops.flee(store, running.id, False, ("a", "b"), 1, NOW, Dice(5, 5))
    assert officer.word(store, me, NOW)["kind"] == "away"
    store, me, running = chased()
    ops.flee(store, running.id, False, ("a", "b"), 1, NOW, Dice(0, 0))
    assert officer.word(store, me, NOW)["kind"] == "caught"


def test_breaking_out_and_a_quick_job_count_too():
    town = Town()
    town.job(20)
    me = town.player(20)["id"]
    town.app.rng = Dice(0, 0)  # a double one is always jail
    town.job(20, 3)
    name = officer.about(town.store, me, town.now)["name"]
    assert name in town.sent[-1].text
    town.sent.clear()
    town.app.rng = Dice(5, 5)
    town.tap(20, "escape", chat=20)
    assert name in town.sent[-1].text and officer.about(town.store, me, town.now)["heat"] == 1


def test_the_player_sees_the_officer_in_the_status_and_on_the_page():
    town = Town()
    town.dm(20, "/start")
    me = town.player(20)["id"]
    town.dm(20, "/me")
    name = officer.about(town.store, me, town.now)["name"]
    assert name not in town.sent[-1].text  # they have not met
    officer.meet(town.store, me, "away", BANK, town.now)
    town.dm(20, "/me")
    assert name in town.sent[-1].text
    assert picture(town.app, town.player(20))["me"]["officer"]["name"] == name


def test_there_is_a_line_for_every_meeting():
    kinds = ("jail", "caught", "away", "out", "exposed", "unsolved")
    for kind in kinds:
        for before in (None, *({"kind": k, "place": place} for k in kinds for place in ("", BANK))):
            for met in range(1, 5):
                text = words.officer_word({"name": "X", "kind": kind, "before": before, "met": met})
                assert "{" not in text and "X" in text
