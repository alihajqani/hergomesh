import pytest

from fakes import Dice
from hergomesh.game.court import open_lawsuit, resolve_trial, vote
from hergomesh.game.errors import Refused
from hergomesh.game.heist import resolve_heist
from test_heist import NOW, coins, crew, world

LATER = NOW + 240


def betrayed():
    """Three players; the first one will get all 600 coins if the court does not find out."""
    store, hood, players = world()
    event = crew(store, hood, players, betray=players[:1])
    trial = resolve_heist(store, event, LATER, Dice()).trial_id
    return store, hood, players, trial


def test_nothing_shows_who_the_traitor_is_before_the_verdict():
    store, hood, players, trial = betrayed()
    rows = [store.player(p) for p in players]
    assert {(r["coins"], r["betrayals"], r["thefts"], r["jail_until"]) for r in rows} == {(500, 0, 0, 0)}
    resolve_trial(store, trial, LATER + 300)
    traitor = store.player(players[0])
    assert (traitor["coins"], traitor["betrayals"], traitor["thefts"]) == (1100, 1, 1)


def test_right_vote_returns_the_loot_and_jails_the_traitor():
    store, hood, (traitor, a, b), trial = betrayed()
    assert vote(store, trial, a, traitor, LATER, hood) == "ok"
    assert vote(store, trial, b, traitor, LATER, hood) == "ok"
    result = resolve_trial(store, trial, LATER + 300)
    assert (result.punished, result.correct, result.returned) == (traitor, True, 600)
    assert coins(store, [traitor, a, b]) == [500, 800, 800]
    assert store.player(traitor)["jail_until"] > LATER


def test_wrong_vote_jails_the_innocent():
    store, hood, (traitor, a, b), trial = betrayed()
    vote(store, trial, traitor, a, LATER, hood)
    result = resolve_trial(store, trial, LATER + 300)
    assert (result.punished, result.correct) == (a, False)
    assert store.player(a)["jail_until"] > LATER and coins(store, [traitor]) == [1100]


def test_tie_punishes_nobody():
    store, hood, (traitor, a, b), trial = betrayed()
    vote(store, trial, a, traitor, LATER, hood)
    vote(store, trial, traitor, a, LATER, hood)
    result = resolve_trial(store, trial, LATER + 300)
    assert result.punished is None and coins(store, [traitor]) == [1100]
    assert resolve_trial(store, trial, LATER + 301) is None


def test_who_may_vote_in_a_betrayal_trial():
    store, hood, (traitor, a, b), trial = betrayed()
    outsider = store.create_player(9, "Stranger", now=0, neighborhood_id=hood)["id"]
    assert vote(store, trial, outsider, traitor, LATER, hood) == "not_allowed"
    assert vote(store, trial, a, outsider, LATER, hood) == "not_allowed"
    assert vote(store, trial, a, traitor, LATER, hood) == "ok"
    assert vote(store, trial, a, b, LATER, hood) == "already"
    assert vote(store, trial, b, traitor, LATER + 300, hood) == "closed"


def robbed():
    """The thief took 100 coins from the victim; two neighbours can judge."""
    store, hood, (thief, victim, a) = world()
    b = store.create_player(4, "Witness", now=0, neighborhood_id=hood)["id"]
    action = store.run(
        "INSERT INTO actions(player_id, target_id, kind, success, delta, story, layer, created_at)"
        " VALUES(?,?,'theft',1,100,'x',1,?)", thief, victim, NOW).lastrowid
    store.run("UPDATE players SET coins=600 WHERE id=?", thief)
    store.run("UPDATE players SET coins=400 WHERE id=?", victim)
    return store, hood, thief, victim, a, b, action


def refused(code, *args):
    with pytest.raises(Refused) as error:
        open_lawsuit(*args)
    assert error.value.code == code


def test_guilty_verdict_jails_and_returns_the_coins():
    store, hood, thief, victim, a, b, action = robbed()
    trial = open_lawsuit(store, victim, action, NOW)
    assert vote(store, trial, thief, 0, NOW, hood) == "not_allowed"
    assert vote(store, trial, victim, 1, NOW, hood) == "not_allowed"
    assert vote(store, trial, a, 1, NOW, 1) == "not_allowed"
    assert vote(store, trial, a, 7, NOW, hood) == "not_allowed"
    assert vote(store, trial, a, 1, NOW, hood) == "ok"
    result = resolve_trial(store, trial, NOW + 300)
    assert (result.punished, result.returned) == (thief, 100)
    assert coins(store, [thief, victim]) == [500, 500]


def test_equal_votes_mean_not_guilty():
    store, hood, thief, victim, a, b, action = robbed()
    trial = open_lawsuit(store, victim, action, NOW)
    vote(store, trial, a, 1, NOW, hood)
    vote(store, trial, b, 0, NOW, hood)
    assert resolve_trial(store, trial, NOW + 300).punished is None
    assert coins(store, [thief, victim]) == [600, 400]


def test_only_the_victim_sues_and_one_case_a_day():
    store, hood, thief, victim, a, b, action = robbed()
    refused("not_victim", store, a, action, NOW)
    refused("not_victim", store, victim, 999, NOW)
    open_lawsuit(store, victim, action, NOW)
    refused("used", store, victim, action, NOW)
    other = store.run(
        "INSERT INTO actions(player_id, target_id, kind, success, delta, story, layer, created_at)"
        " VALUES(?,?,'theft',1,50,'x',1,?)", thief, a, NOW).lastrowid
    refused("already_today", store, a, other, NOW + 100)
    assert open_lawsuit(store, a, other, NOW + 86401)


def test_no_lawsuit_without_a_group():
    store, hood, thief, victim, a, b, action = robbed()
    store.run("UPDATE players SET neighborhood_id=1 WHERE id=?", victim)
    refused("no_group", store, victim, action, NOW)


def test_a_big_crew_gets_a_lineup_of_eight_and_everyone_votes():
    store, hood, players = world(30)
    traitor = players[25]
    trial = resolve_heist(store, crew(store, hood, players, betray=[traitor]), LATER, Dice()).trial_id
    suspects = store.event_data(trial)["suspects"]
    assert len(suspects) == 8 and traitor in suspects
    outsider_of_lineup = next(p for p in players if p not in suspects)
    assert vote(store, trial, outsider_of_lineup, traitor, LATER, hood) == "ok"
    assert vote(store, trial, outsider_of_lineup, outsider_of_lineup, LATER, hood) == "not_allowed"
    result = resolve_trial(store, trial, LATER + 300)
    assert result.correct and result.returned == 2000
    assert store.player(players[0])["coins"] == 500 + 2000 // 29
