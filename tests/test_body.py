import pytest

from fakes import Dice
from hergomesh.game import body, seeds, world
from hergomesh.game.errors import Refused
from hergomesh.store import Store

NOW = 1_000_000.0
DAY = 86400


def player():
    store = Store(":memory:")
    world.seed(store)
    me = store.create_player(1, "Cat", now=0)["id"]
    body.ensure(store, me, Dice())
    return store, me


def skill(store, name="زور"):
    return world.find_thing(store, "skill", name)["id"]


def tool(store, name="موتور"):
    return world.find_thing(store, "tool", name)["id"]


def refused(code, call, *args):
    with pytest.raises(Refused) as error:
        call(*args)
    assert error.value.code == code


def test_a_new_body_has_three_points_and_at_most_two_in_one_skill():
    store, me = player()
    levels = [body.level(store, me, skill(store, name)) for name in seeds.BODY]
    assert levels == [2, 1, 0]  # the dice always picked the first skill with room
    body.ensure(store, me, Dice(2, 2, 2))
    assert [body.level(store, me, skill(store, name)) for name in seeds.BODY] == levels


def test_three_trainings_on_different_days_raise_a_level():
    store, me = player()
    strength = skill(store)
    results = [body.train(store, me, strength, NOW + day * DAY) for day in range(3)]
    assert [(r.level, r.progress, r.raised) for r in results] == [(2, 1, False), (2, 2, False), (3, 0, True)]
    assert store.player(me)["energy"] == 9  # it refilled between the days


def test_one_training_a_day():
    store, me = player()
    body.train(store, me, skill(store), NOW)
    refused("trained", body.train, store, me, skill(store), NOW + 19 * 3600)
    assert store.player(me)["energy"] == 9
    body.train(store, me, skill(store, "نفس"), NOW)  # another skill is free
    assert body.train(store, me, skill(store), NOW + 20 * 3600).progress == 2


def test_a_long_break_loses_the_progress_but_not_the_level():
    store, me = player()
    for day in (0, 1):
        body.train(store, me, skill(store), NOW + day * DAY)
    result = body.train(store, me, skill(store), NOW + 4 * DAY + 1)
    assert (result.level, result.progress) == (2, 1)


def test_a_skill_from_a_scene_starts_at_zero():
    store, me = player()
    forging = skill(store, "جعل")
    assert body.level(store, me, forging) == 0
    for day in range(3):
        result = body.train(store, me, forging, NOW + day * DAY)
    assert result.level == 1


def test_level_five_is_the_top():
    store, me = player()
    store.run("UPDATE skills SET level=5 WHERE player_id=?", me)
    refused("top_level", body.train, store, me, skill(store), NOW)
    refused("top_level", body.coach, store, me, skill(store), NOW)


def test_a_coach_costs_more_for_each_level_and_comes_every_three_days():
    store, me = player()
    strength = skill(store)
    refused("no_coins", body.coach, store, me, strength, NOW)
    store.run("UPDATE players SET coins=5000 WHERE id=?", me)
    assert body.coach(store, me, strength, NOW) == 3
    assert store.player(me)["coins"] == 5000 - 1200
    refused("coached", body.coach, store, me, strength, NOW + 3 * DAY - 1)
    assert body.coach(store, me, strength, NOW + 3 * DAY) == 4


def test_training_needs_energy_and_freedom():
    store, me = player()
    store.run("UPDATE players SET energy=0, energy_at=? WHERE id=?", NOW, me)
    refused("no_energy", body.train, store, me, skill(store), NOW)
    store.run("UPDATE players SET jail_until=? WHERE id=?", NOW + 1, me)
    refused("jail", body.train, store, me, skill(store), NOW)
    refused("jail", body.coach, store, me, skill(store), NOW)


def test_only_skills_can_be_trained():
    store, me = player()
    refused("unknown_thing", body.train, store, me, tool(store), NOW)
    refused("unknown_thing", body.train, store, me, 9999, NOW)


def test_simple_tools_last_once_and_strong_ones_three_times():
    store, me = player()
    moto, paint = tool(store), tool(store, "اسپری رنگ")
    for thing_id in (moto, paint):
        body.give_tool(store, me, thing_id)
    assert {row["id"]: row["uses"] for row in body.tools(store, me)} == {moto: 3, paint: 1}
    body.use_tools(store, me, [moto, paint], lost=False)
    assert {row["id"]: row["uses"] for row in body.tools(store, me)} == {moto: 2}
    body.use_tools(store, me, [moto], lost=True)
    assert body.tools(store, me) == []
