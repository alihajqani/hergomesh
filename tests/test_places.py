"""Each neighborhood has its own bank, and remembers how it was robbed."""

import json

import pytest

from fakes import Dice
from hergomesh.bot import texts as words
from hergomesh.game import body, operations as ops, places, seeds, world
from hergomesh.game.rules import fa
from hergomesh.store import CENTER_ID, Store
from hergomesh.web.state import picture
from test_operations import BANK, DAY, ENDS, NOW, ready, ref, scene_id
from test_screens import equip, tap, town_with
from test_world import cheapest

GUARD, KEY, CAMERA = 0, 1, 2
CHANGE = "نگهبان ساعت دو عوض می‌شه و پنج دقیقه کسی دم در نیست"
ROACH = "آقای وسواسی از سوسک وحشت داره"


def city():
    store = Store(":memory:")
    world.seed(store)
    return store


def newcomer(store, tg_id, hood=CENTER_ID):
    me = store.create_player(tg_id, f"Cat {tg_id}", 0, hood)["id"]
    body.ensure(store, me, Dice())
    store.run("UPDATE players SET coins=5000 WHERE id=?", me)
    return me


def secrets(card, index):
    return [s["text"] for s in card["obstacles"][index]["solutions"] if s["type"] == "secret"]


def rob(store, me, now=NOW, know=(), dice=None):
    """Win the bank, with a secret for the obstacles in `know` and a tool for the others."""
    ops.start(store, me, scene_id(store), now)
    claims = ready(store, me)
    open_job = ops.current(store, me, now)
    open_job.seen = list(range(len(open_job.card["obstacles"])))
    for index in know:
        place = next(p for p, s in enumerate(open_job.card["obstacles"][index]["solutions"])
                     if s["type"] == "secret")
        open_job.found.append(f"s{index}.{place}")
        claims[index] = f"s{index}.{place}"
    ops._save(store, open_job)
    return ops.go(store, me, claims, None, ENDS, 1, now, dice or Dice(5, 5))


def bank(store, hood=CENTER_ID, now=NOW):
    return places.card(store, scene_id(store), hood, now)


# ---- the hole is closed

def test_a_used_secret_does_not_work_for_the_next_player():
    store = city()
    rob(store, newcomer(store, 1), know=[GUARD])
    after = bank(store)
    assert CHANGE not in json.dumps(after["obstacles"], ensure_ascii=False)
    assert len(secrets(after, GUARD)) == 1  # a new weakness stands in its place
    other = newcomer(store, 2)
    assert CHANGE not in json.dumps(ops.start(store, other, scene_id(store), NOW).card["obstacles"],
                                    ensure_ascii=False)


def test_only_the_used_ways_are_closed():
    store = city()
    before = bank(store)
    rob(store, newcomer(store, 1), know=[GUARD])
    after = bank(store)
    assert [o["name"] for o in after["obstacles"]] == [o["name"] for o in before["obstacles"]]
    assert after["obstacles"][KEY:] == before["obstacles"][KEY:]


def test_without_a_secret_one_used_tool_stops_working():
    store = city()
    rob(store, newcomer(store, 1))
    closed = [o["closed"] for o in bank(store)["obstacles"] if o.get("closed")]
    assert len(closed) == 1 and len(closed[0]) == 1


def test_a_closed_tool_does_not_come_back_through_a_clever_plan():
    """The referee may find that a tool would work although the scene does not list it."""
    store = city()
    rob(store, newcomer(store, 1))
    index, closed = next((i, o["closed"][0]) for i, o in enumerate(bank(store)["obstacles"]) if o.get("closed"))
    other = newcomer(store, 2)
    ops.start(store, other, scene_id(store), NOW)
    body.give_tool(store, other, closed)
    assert ops.plan_odds(store, other, {index: f"t{closed}"}, None, NOW).marks[index].state == "open"


def test_a_skill_is_not_a_hole():
    store = city()
    rob(store, newcomer(store, 1), know=[GUARD])
    assert bank(store)["obstacles"][4] == world.card(store, scene_id(store))["obstacles"][4]


def test_a_lost_job_changes_nothing():
    store = city()
    rob(store, newcomer(store, 1), know=[GUARD], dice=Dice(0, 0))
    assert bank(store) == world.card(store, scene_id(store))


def test_a_job_that_was_open_keeps_the_scene_as_it_was():
    store = city()
    slow = newcomer(store, 2)
    before = ops.start(store, slow, scene_id(store), NOW).card
    rob(store, newcomer(store, 1), know=[GUARD])
    assert ops.current(store, slow, NOW).card == before


def test_two_winners_with_the_same_old_card_close_it_once():
    store = city()
    first, second = newcomer(store, 1), newcomer(store, 2)
    ops.start(store, second, scene_id(store), NOW)
    rob(store, first, know=[GUARD])
    new = secrets(bank(store), GUARD)
    old = ops.current(store, second, NOW)
    old.found = ["s0.0"]
    ops._save(store, old)
    result = ops.go(store, second, {**ready(store, second), GUARD: "s0.0"}, None, ENDS, 1, NOW, Dice(5, 5))
    assert result.success and secrets(bank(store), GUARD) == new and bank(store)["wins"] == 2


def test_a_win_with_a_chase_closes_the_hole_when_the_chase_ends():
    store = city()
    me = newcomer(store, 1)
    ops.start(store, me, scene_id(store), NOW)
    claims = ready(store, me)
    open_job = ops.current(store, me, NOW)
    open_job.found = ["s0.0"]
    ops._save(store, open_job)
    del claims[CAMERA]
    result = ops.go(store, me, claims | {GUARD: "s0.0"}, None, ENDS, 1, NOW, Dice(5, 5))
    assert result.chase and bank(store) == world.card(store, scene_id(store))
    fled = ops.flee(store, ops.current(store, me, NOW).id, False, ENDS, 1, NOW, Dice(5, 5))
    assert CHANGE not in secrets(bank(store), GUARD) and fled.change["closed"]


def test_a_chase_from_before_this_change_still_ends():
    store = city()
    me = newcomer(store, 1)
    ops.start(store, me, scene_id(store), NOW)
    claims = ready(store, me)
    del claims[CAMERA]
    ops.go(store, me, claims, None, ENDS, 1, NOW, Dice(5, 5))
    row = store.one("SELECT id, data FROM jobs WHERE player_id=?", me)
    data = json.loads(row["data"])
    del data["chase"]["ways"], data["hood"]
    store.run("UPDATE jobs SET data=? WHERE id=?", json.dumps(data), row["id"])
    assert ops.flee(store, row["id"], False, ENDS, 1, NOW, Dice(5, 5)).success


# ---- each neighborhood on its own

def test_another_neighborhood_keeps_its_own_bank():
    store = city()
    here, there = (store.neighborhood_for_chat(chat)["id"] for chat in (-1, -2))
    rob(store, newcomer(store, 1, here), know=[GUARD])
    assert CHANGE not in secrets(bank(store, here), GUARD)
    assert CHANGE in secrets(bank(store, there), GUARD) and bank(store, there).get("wins", 0) == 0


def test_a_player_who_moves_ends_the_job_where_it_began():
    store = city()
    here, there = (store.neighborhood_for_chat(chat)["id"] for chat in (-1, -2))
    me = newcomer(store, 1, here)
    ops.start(store, me, scene_id(store), NOW)
    claims = ready(store, me)
    store.run("UPDATE players SET neighborhood_id=? WHERE id=?", there, me)
    ops.go(store, me, claims, None, ENDS, 1, NOW, Dice(5, 5))
    assert bank(store, here)["wins"] == 1 and not bank(store, there).get("wins")


# ---- harder, and better paid

def test_each_win_pays_ten_percent_more_up_to_half():
    store = city()
    assert world.reward(bank(store)) == 1000
    pays = []
    for _ in range(7):
        places.harden(store, scene_id(store), CENTER_ID, [], NOW)
        pays.append(world.reward(bank(store)))
    assert pays == [1100, 1200, 1300, 1400, 1500, 1500, 1500]


def test_the_player_is_paid_what_the_card_said():
    store = city()
    places.harden(store, scene_id(store), CENTER_ID, [], NOW)
    assert rob(store, newcomer(store, 1), dice=Dice(5, 4)).reward == 1100


def test_every_second_win_adds_an_obstacle_at_most_two():
    store, counts = city(), []
    for _ in range(7):
        places.harden(store, scene_id(store), CENTER_ID, [], NOW)
        counts.append(len(bank(store)["obstacles"]))
    assert counts == [5, 6, 6, 7, 7, 7, 7]
    names = [o["name"] for o in bank(store)["obstacles"]]
    assert len(set(names)) == len(names)


def test_the_guards_relax_after_a_quiet_week():
    store = city()
    for _ in range(4):
        places.harden(store, scene_id(store), CENTER_ID, [], NOW)
    sizes = [len(bank(store, now=NOW + days * DAY)["obstacles"]) for days in (0, 6, 7, 13, 14, 60)]
    assert sizes == [7, 7, 6, 6, 5, 5]


@pytest.mark.parametrize("title", [scene["title"] for scene in seeds.SCENES])
def test_every_ready_scene_stays_playable_after_many_wins(title):
    store = city()
    place = scene_id(store, title)
    for turn in range(12):
        card = places.card(store, place, CENTER_ID, NOW)
        for index, o in enumerate(card["obstacles"]):
            assert o["solutions"], (title, o["name"])
            texts_ = [s["text"] for s in o["solutions"] if s["type"] == "secret"]
            assert len(set(texts_)) == len(texts_)
        assert cheapest(store, card) <= world.reward(card), title
        ways = []
        for index, o in enumerate(card["obstacles"]):
            solution = o["solutions"][turn % len(o["solutions"])]
            ways.append(places.way(index, o, solution))
        places.harden(store, place, CENTER_ID, [w for w in ways if w], NOW)


def test_the_first_operation_of_a_new_player_never_changes():
    """The suit from the first minute must solve its first obstacle for everyone."""
    store = city()
    place = scene_id(store, seeds.OPENING[1])
    before = places.card(store, place, CENTER_ID, NOW)
    suit = int(ref(store, seeds.OPENING[0])[1:])
    assert places.harden(store, place, CENTER_ID, [{"obstacle": 0, "id": suit}], NOW) is None
    assert places.card(store, place, CENTER_ID, NOW) == before


# ---- a new person

def test_who_was_beaten_by_their_own_weakness_loses_the_office():
    store = city()
    change = rob(store, newcomer(store, 1), know=[KEY]).change
    after = bank(store)
    assert after["who"]["name"] != "آقای وسواسی" and after["who"]["role"] == "رئیس بانک"
    assert after["who"]["name"] in after["obstacles"][KEY]["name"]
    assert "آقای وسواسی" not in json.dumps({k: after[k] for k in ("obstacles", "who", "line")}, ensure_ascii=False)
    assert change["person"] == after["who"]["name"]


def test_who_has_no_office_stays():
    store = city()
    place = scene_id(store, "زدن طلافروشی راسته‌بازار")
    text = "حاج‌نقره کلید ویترین رو تو قوطی چایی می‌ذاره"
    places.harden(store, place, CENTER_ID, [{"obstacle": 0, "text": text}], NOW)
    after = places.card(store, place, CENTER_ID, NOW)
    assert after["who"]["name"] == "حاج‌نقره" and text not in secrets(after, 0)


# ---- what the player sees

def test_the_result_says_what_the_neighborhood_changed():
    town = town_with()
    equip(town)
    town.app.rng.numbers = [5, 5]
    tap(town, "go")
    tap(town, "went")
    shown = town.sent[-1].text
    assert "یادش می‌مونه" in shown and fa(1100) in shown


def test_the_card_says_where_it_is_and_what_no_longer_works():
    town = town_with()
    place = scene_id(town.store)
    guard = int(ref(town.store, "لباس نگهبان")[1:])
    tap(town, "drop")
    places.harden(town.store, place, CENTER_ID, [{"obstacle": GUARD, "id": guard}], town.now)
    tap(town, f"scene:{place}")
    shown = town.sent[-1].text
    assert "مرکز شهر" in shown and "دیگه جواب نمی‌ده: لباس نگهبان" in shown and fa(1100) in shown


def test_the_page_shows_the_change_without_the_new_weakness():
    town = town_with()
    tap(town, "drop")
    place = scene_id(town.store)
    places.harden(town.store, place, CENTER_ID, [{"obstacle": GUARD, "text": CHANGE}], town.now)
    new = secrets(places.card(town.store, place, CENTER_ID, town.now), GUARD)[0]
    shown = picture(town.app, town.player(20))
    assert shown["changes"][0]["title"] == BANK and shown["changes"][0]["closed"]
    assert new not in json.dumps(shown, ensure_ascii=False)


def test_a_hidden_scene_leaves_the_page():
    town = town_with()
    place = scene_id(town.store)
    places.harden(town.store, place, CENTER_ID, [], town.now)
    world.hide_scene(town.store, place)
    assert picture(town.app, town.player(20))["changes"] == []


def test_nothing_closed_is_not_called_harder():
    """A win with skills alone leaves the same way open, so the texts must not say otherwise."""
    town = town_with()
    place = scene_id(town.store)
    tap(town, "drop")
    change = places.harden(town.store, place, CENTER_ID, [], town.now)
    assert "سخت‌تر" not in "\n".join(words.remembered(change))
    tap(town, f"scene:{place}")
    assert "بستن" not in town.sent[-1].text
    assert picture(town.app, town.player(20))["job"]["closed"] is False
