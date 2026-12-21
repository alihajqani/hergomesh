import itertools

from fakes import Dice
from hergomesh.game.errors import Refused
from hergomesh.game.heist import choose, close_join, join, open_heist, resolve_heist
from hergomesh.game.rules import ROLES
from hergomesh.store import Store

NOW = 100_000.0


def world(count=3):
    store = Store(":memory:")
    hood = store.neighborhood_for_chat(-100)["id"]
    players = [store.create_player(i, f"Player {i}", now=0, neighborhood_id=hood)["id"]
               for i in range(1, count + 1)]
    return store, hood, players


def crew(store, hood, players, betray=()):
    event = open_heist(store, hood, NOW)
    for player, role in zip(players, itertools.cycle(ROLES)):
        join(store, event, player, role, NOW)
    assert close_join(store, event, NOW + 180)
    for player in betray:
        assert choose(store, event, player, "betray", NOW + 200) == "ok"
    return event


def coins(store, players):
    return [store.player(p)["coins"] for p in players]


def test_one_open_heist_and_a_gap_between_them():
    store, hood, _ = world()
    event = open_heist(store, hood, NOW)
    assert event and open_heist(store, hood, NOW + 3600) is None
    store.run("UPDATE events SET state='done' WHERE id=?", event)
    assert open_heist(store, hood, NOW + 60) is None
    assert open_heist(store, hood, NOW + 1800)


def test_no_heist_without_a_group_or_when_turned_off():
    store, hood, _ = world()
    assert open_heist(store, 1, NOW) is None
    store.run("UPDATE neighborhoods SET events_on=0 WHERE id=?", hood)
    assert open_heist(store, hood, NOW) is None


def test_two_members_cancel_and_refund():
    store, hood, players = world(2)
    event = open_heist(store, hood, NOW)
    for player in players:
        join(store, event, player, "driver", NOW)
    assert close_join(store, event, NOW + 180) is False
    assert [store.player(p)["energy"] for p in players] == [10, 10]
    assert store.event(event)["state"] == "done"


def test_join_twice_charges_once():
    store, hood, (first, *_) = world()
    event = open_heist(store, hood, NOW)
    assert join(store, event, first, "driver", NOW) == "joined"
    assert join(store, event, first, "hacker", NOW) == "role"
    assert store.player(first)["energy"] == 9
    assert [m["role"] for m in store.members(event)] == ["hacker"]


def test_join_after_the_deadline_is_closed():
    store, hood, (first, *_) = world()
    event = open_heist(store, hood, NOW)
    assert join(store, event, first, "driver", NOW + 180) == "closed"
    assert join(store, 999, first, "driver", NOW) == "closed"
    assert join(store, event, first, "cook", NOW) == "closed"
    assert store.player(first)["energy"] == 10


def test_jailed_player_cannot_join():
    store, hood, (first, *_) = world()
    store.run("UPDATE players SET jail_until=? WHERE id=?", NOW + 60, first)
    event = open_heist(store, hood, NOW)
    try:
        join(store, event, first, "driver", NOW)
    except Refused as error:
        assert error.code == "jail"
    else:
        raise AssertionError("joined from jail")


def test_only_members_choose_and_only_in_time():
    store, hood, players = world(4)
    event = crew(store, hood, players[:3])
    assert choose(store, event, players[3], "betray", NOW + 200) == "not_member"
    assert choose(store, event, players[0], "betray", NOW + 240) == "closed"


def test_loyal_crew_splits_the_loot():
    store, hood, players = world()
    result = resolve_heist(store, crew(store, hood, players), NOW + 240, Dice())
    assert (result.success, result.loot, result.traitors, result.trial_id) == (True, 600, [], None)
    assert coins(store, players) == [700, 700, 700]


def test_single_traitor_opens_a_trial_that_holds_the_loot():
    store, hood, players = world()
    event = crew(store, hood, players, betray=players[:1])
    result = resolve_heist(store, event, NOW + 240, Dice())
    assert result.traitors == players[:1] and result.trial_id
    assert coins(store, players) == [500, 500, 500]
    assert store.event_data(result.trial_id)["loot"] == 600
    assert store.player(players[0])["betrayals"] == 0  # the court counts it with the verdict
    assert store.event(result.trial_id)["ends_at"] == NOW + 240 + 300


def test_two_traitors_go_to_jail():
    store, hood, players = world()
    result = resolve_heist(store, crew(store, hood, players, betray=players[:2]), NOW + 240, Dice())
    assert result.jailed == players[:2] and result.trial_id is None
    assert coins(store, players) == [500, 500, 1100]
    assert store.player(players[0])["jail_until"] == NOW + 240 + 1800


def test_failed_heist_can_jail():
    store, hood, players = world()
    result = resolve_heist(store, crew(store, hood, players), NOW + 240, Dice(0, 1, 0, 99, 99))
    assert (result.success, result.jailed) == (False, players[:1])
    assert coins(store, players) == [500, 500, 500]


def test_a_heist_resolves_once():
    store, hood, players = world()
    event = crew(store, hood, players)
    assert resolve_heist(store, event, NOW + 240, Dice())
    assert resolve_heist(store, event, NOW + 241, Dice()) is None
    assert close_join(store, event, NOW + 241) is False
    assert coins(store, players) == [700, 700, 700]


def test_a_failed_heist_knows_its_traitors_but_nobody_pays_for_it():
    store, hood, players = world()
    event = crew(store, hood, players, betray=players[:1])
    result = resolve_heist(store, event, NOW + 240, Dice(0, 1, 99, 99, 99))
    assert (result.success, result.traitors, result.trial_id) == (False, players[:1], None)
    assert coins(store, players) == [500] * 3
    assert [store.player(p)["betrayals"] for p in players] == [0] * 3


def test_a_player_may_start_the_next_heist_sooner_than_the_clock():
    store, hood, _ = world()
    event = open_heist(store, hood, NOW)
    store.run("UPDATE events SET state='done' WHERE id=?", event)
    assert open_heist(store, hood, NOW + 299, by_hand=True) is None
    assert open_heist(store, hood, NOW + 300) is None
    assert open_heist(store, hood, NOW + 300, by_hand=True)
