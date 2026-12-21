import asyncio

from fakes import Dice, FakeReferee
from hergomesh.game.city import chain_step, join_city, open_city_event, resolve_city
from hergomesh.game.plans import submit_plan
from hergomesh.store import Store

NOW = 100_000.0


def world():
    store = Store(":memory:")
    a = store.neighborhood_for_chat(-1)["id"]
    b = store.neighborhood_for_chat(-2)["id"]
    players = [store.create_player(i, f"Player {i}", now=0, neighborhood_id=hood)["id"]
               for i, hood in ((1, a), (2, a), (3, b))]
    return store, a, b, players


def test_chain_grows_inside_the_window_and_resets():
    store, a, _, _ = world()
    assert [chain_step(store, a, t) for t in (NOW, NOW + 299, NOW + 599)] == [1, 2, 1]
    assert chain_step(store, 1, NOW) == 0  # private players have no chain


def test_second_success_in_a_neighborhood_gets_a_bonus():
    store, _, _, (first, second, _) = world()
    run = lambda p: asyncio.run(submit_plan(store, FakeReferee(), p, "a plan", lambda: NOW, Dice()))
    one, two = run(first), run(second)
    assert (one.delta, one.links, two.delta, two.links) == (120, 1, 132, 2)


def test_city_winner_is_drawn_by_taps_and_the_pot_is_split():
    store, a, _, (first, second, third) = world()
    event = open_city_event(store, NOW)
    assert open_city_event(store, NOW) is None
    for player in (first, second, third):
        assert join_city(store, event, player, NOW) == "joined"
    assert join_city(store, event, first, NOW) == "already"
    result = resolve_city(store, event, NOW + 300, Dice(0))
    assert result.winner == a and result.shares == {first: 1500, second: 1500}
    assert store.player(third)["coins"] == 500
    assert resolve_city(store, event, NOW + 301, Dice(0)) is None


def test_city_event_with_nobody():
    store, *_, (first, _, _) = world()
    event = open_city_event(store, NOW)
    assert join_city(store, event, first, NOW + 300) == "closed"
    assert resolve_city(store, event, NOW + 300, Dice()).winner is None
