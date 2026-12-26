"""The square without Telegram: its hours, the call for a duel and the night guard."""

import random

import pytest

from hergomesh.game import dares, square
from hergomesh.game.errors import Refused
from hergomesh.store import Store

DAY = 86_400
WAYS = ("door", "window", "roof")


# ---- the call, the hours and the guard's guess

@pytest.mark.parametrize("text, stake", [
    ("کُری", 1), ("کری", 1), ("كري", 1), ("  کُری   ۲ ", 2), ("کری۲", 2), ("کُری 3", 3), ("کُری ٣", 3), ("کُری\u200c۲", 2),
    ("\u200fکُری", 1), ("کُری\u200f ۲\u200e", 2), ("\u2068کُری\u2069", 1), ("ک\u200dری", 1),
    ("کُری ۵", 5), ("کُری ۰", 0),
    ("کُری سارا", None), ("بیا کُری", None), ("کُری ۲ ۳", None), ("کُری ۱۲۳۴", None), ("کُریخونی", None), ("", None)])
def test_a_call_is_read_however_it_is_written(text, stake):
    assert square.stake_of(text) == stake


def test_the_square_is_open_for_half_an_hour():
    day = 20_000 * DAY
    assert [square.is_open(day + s) for s in (63_899, 63_900, 65_699, 65_700)] == [False, True, True, False]


def test_the_guard_learns_a_habit():
    assert square.belief([]) == 1 / 2
    assert square.belief([True] * 10) == 11 / 12 and square.belief([False] * 10) == 1 / 12


@pytest.mark.parametrize("truth, low, high", [(1 / 3, .64, .69), (1, .06, .11), (0, .51, .57)])
def test_who_mixes_well_gets_through_two_times_in_three(truth, low, high):
    rng, history, through, rounds = random.Random(1), [], 0, 20_000
    for _ in range(rounds):
        claim = rng.choice(WAYS)
        honest = rng.random() < truth
        real = claim if honest else rng.choice([way for way in WAYS if way != claim])
        through += square.guess(history[-square.REMEMBERS:], claim, WAYS, rng) != real
        history.append(honest)
    assert low < through / rounds < high


# ---- the life of a card

NOW = 20_005 * DAY + 64_000  # a Wednesday, 21:16 in Tehran
NIMA, SARA, BABAK, MINA, DARA = 11, 12, 13, 14, 15
NAMES = {NIMA: "Nima", SARA: "Sara", BABAK: "Babak", MINA: "Mina", DARA: "Dara"}


class Plaza:
    def __init__(self, store=None):
        self.store, self.now, self.messages = store or Store(":memory:"), NOW, 100

    def id(self, who):
        return dares.person(self.store, who)

    def seat(self, who, stake=1, again=None):
        """A card that waits for the choice of its author."""
        self.messages += 1
        dare = dares.open_square(self.store, who, NAMES[who], stake, self.now, again)
        dares.posted(self.store, dare, self.messages, False)
        return dare

    def open(self, who, stake=1, honest=True, claim="door", again=None):
        dare = self.seat(who, stake, again)
        dares.pick(self.store, dare, who, claim, honest, self.now)
        return dare

    def row(self, dare):
        return self.store.one("SELECT * FROM dares WHERE id=?", dare)

    def guard(self, dare, who, right=True):
        real = self.row(dare)["real"]
        way = real if right else next(way for way in dares.WAYS if way != real)
        return dares.place(self.store, dare, who, NAMES[who], way, self.now)

    def later(self, seconds):
        self.now += seconds
        for dare in dares.due(self.store, self.now):
            dares.close(self.store, dare, self.now)

    def duel(self, attacker, rival, stake=1, honest=True, caught=True):
        dare = self.open(attacker, stake, honest)
        self.guard(dare, rival, caught)
        self.later(dares.SQUARE_VOTING)
        return self.card(dare)

    def alone(self, who, honest=True):
        dare = self.open(who, honest=honest)
        self.later(dares.SEAT)
        return self.card(dare)

    def card(self, dare):
        return dares.card(self.store, dare)

    def crew(self, *people):
        return tuple(dares.crew(self.store, self.id(who), self.now) for who in people)


@pytest.fixture
def plaza():
    return Plaza()


def refused(code, action, *args):
    with pytest.raises(Refused) as error:
        action(*args)
    assert error.value.code == code


def test_a_right_guard_wins_twice_the_stake(plaza):
    card = plaza.duel(NIMA, SARA, stake=2)
    assert (card.state, card.moved, card.stake, card.score) == ("caught", 4, 2, (0, 4))
    assert plaza.crew(NIMA, SARA) == (6, 14) == card.crew


def test_getting_through_wins_the_stake(plaza):
    card = plaza.duel(NIMA, SARA, stake=2, caught=False)
    assert (card.state, card.moved, card.score) == ("passed", 2, (2, 0)) and plaza.crew(NIMA, SARA) == (12, 8)


def test_one_person_takes_at_most_six_a_day(plaza):
    plaza.duel(NIMA, SARA, stake=3)
    second = plaza.duel(NIMA, SARA, stake=2)
    assert second.moved == 0 and plaza.crew(NIMA, SARA) == (4, 16)
    assert plaza.duel(NIMA, BABAK, stake=2).moved == 4  # another person may


def test_a_card_in_another_chat_keeps_its_limit(plaza):
    def inline(number):
        hand = dares.offer(plaza.store, NIMA, "Nima", "private", None, plaza.now)
        dare = dares.played(plaza.store, f"m{number}", hand.token, hand.slot("door", "door"), plaza.now)
        plaza.guard(dare, SARA)
        return plaza.card(dare)
    first = inline(1)
    assert (first.state, first.moved, first.stake, first.square) == ("caught", 2, 1, False)
    assert (inline(2).moved, inline(3).moved) == (1, 0)


@pytest.mark.parametrize("stake", [0, 4, 999])
def test_a_stake_is_one_to_three(plaza, stake):
    refused("square_range", plaza.seat, NIMA, stake)


def test_a_stake_needs_twice_the_crew(plaza):
    for has, stake, allowed in ((3, 2, False), (4, 2, True), (5, 3, False), (3, 1, True), (0, 1, True)):
        dares.add_crew(plaza.store, plaza.id(NIMA), has - plaza.crew(NIMA)[0], plaza.now)
        if allowed:
            dares.cancel(plaza.store, plaza.seat(NIMA, stake), NIMA, plaza.now)
        else:
            refused("square_poor", plaza.seat, NIMA, stake)


def test_one_open_card_each_and_four_in_the_square(plaza):
    first = plaza.seat(NIMA)
    refused("square_one", plaza.seat, NIMA)
    for who in (SARA, BABAK, MINA):
        plaza.open(who)
    assert dares.live(plaza.store) == 4
    refused("square_full", plaza.seat, DARA)
    dares.cancel(plaza.store, first, NIMA, plaza.now)
    assert plaza.seat(DARA) and dares.live(plaza.store) == 4


def test_a_card_in_another_chat_takes_no_place_in_the_square(plaza):
    hand = dares.offer(plaza.store, NIMA, "Nima", "group", None, plaza.now)
    dares.played(plaza.store, "m1", hand.token, 0, plaza.now)
    assert dares.live(plaza.store) == 0 and plaza.seat(NIMA)


def test_only_the_author_picks_and_cancels(plaza):
    dare = plaza.seat(NIMA)
    refused("square_own", dares.pick, plaza.store, dare, SARA, "door", True, plaza.now)
    refused("square_own", dares.cancel, plaza.store, dare, SARA, plaza.now)
    assert plaza.card(dare).state == "picking"


def test_the_first_pick_stays(plaza):
    dare = plaza.seat(NIMA)
    assert dares.pick(plaza.store, dare, NIMA, "door", True, plaza.now) is True
    assert dares.pick(plaza.store, dare, NIMA, "roof", False, plaza.now) is False
    assert (plaza.row(dare)["claim"], plaza.row(dare)["real"]) == ("door", "door")


def test_a_bluff_takes_one_of_the_other_two_ways(plaza):
    found = set()
    for _ in range(100):
        dare = plaza.open(NIMA, honest=False, claim="window")
        found.add(plaza.row(dare)["real"])
        assert plaza.card(dare).claim == "window" and plaza.card(dare).real is None
        dares.cancel(plaza.store, dare, NIMA, plaza.now)
    assert found == {"door", "roof"}


def test_a_card_without_a_pick_is_cancelled_after_60_seconds(plaza):
    dare = plaza.seat(NIMA)
    plaza.later(59)
    assert plaza.card(dare).state == "picking"
    plaza.later(1)
    assert plaza.card(dare).state == "cancelled" and plaza.crew(NIMA) == (10,)


def test_nobody_cancels_after_somebody_sat_down(plaza):
    dare = plaza.open(NIMA)
    plaza.guard(dare, SARA)
    refused("square_late", dares.cancel, plaza.store, dare, NIMA, plaza.now)
    plaza.later(30)
    refused("dare_over", dares.cancel, plaza.store, dare, NIMA, plaza.now)


def test_votes_last_30_seconds(plaza):
    dare = plaza.open(NIMA)
    plaza.guard(dare, SARA)
    dares.vote(plaza.store, dare, plaza.id(BABAK), True)
    plaza.later(29)
    assert plaza.card(dare).state == "guarded" and plaza.card(dare).votes == (1, 0)
    plaza.later(1)
    assert plaza.card(dare).state == "caught"


def test_the_night_guard_sits_down_after_90_seconds(plaza):
    dare = plaza.open(NIMA, stake=3)
    plaza.later(89)
    assert plaza.card(dare).state == "open"
    plaza.later(1)
    card = plaza.card(dare)
    assert card.house and card.state in ("passed", "caught") and card.moved == (card.state == "passed")
    assert plaza.crew(NIMA) == (10 + card.moved,)
    assert card.score == ((3, 0) if card.state == "passed" else (0, 6))


def test_the_first_win_of_a_night_against_the_night_guard_brings_one(plaza, monkeypatch):
    stands = {"way": "door"}
    monkeypatch.setattr(dares.square, "guess", lambda *_: stands["way"])
    assert plaza.alone(NIMA).moved == 0 and plaza.crew(NIMA) == (10,)  # caught: it costs nothing
    stands["way"] = "roof"
    assert plaza.alone(NIMA).moved == 1 and plaza.crew(NIMA) == (11,)
    assert plaza.alone(NIMA).moved == 0 and plaza.crew(NIMA) == (11,)
    assert plaza.alone(SARA).moved == 1  # everybody has a first win
    plaza.later(DAY)
    assert plaza.alone(NIMA).moved == 1
    assert dares.crew(plaza.store, dares.house(plaza.store), plaza.now) == 10


def test_the_night_guard_pays_one_whatever_the_stake(plaza, monkeypatch):
    monkeypatch.setattr(dares.square, "guess", lambda *_: "roof")
    dare = plaza.open(NIMA, stake=3)
    plaza.later(dares.SEAT)
    assert plaza.card(dare).moved == 1 and plaza.card(dare).crew[0] == 11


def test_a_win_against_a_person_is_not_the_first_against_the_night_guard(plaza, monkeypatch):
    monkeypatch.setattr(dares.square, "guess", lambda *_: "roof")
    plaza.duel(NIMA, SARA, caught=False)
    assert plaza.alone(NIMA).moved == 1 and plaza.crew(NIMA) == (12,)


def test_who_used_the_crew_meanwhile_pays_what_is_left(plaza):
    dare = plaza.open(NIMA, stake=3)
    dares.add_crew(plaza.store, plaza.id(NIMA), -8, plaza.now)
    plaza.guard(dare, SARA)
    plaza.later(dares.SQUARE_VOTING)
    card = plaza.card(dare)
    assert card.moved == 2 and card.crew == (0, 12) == plaza.crew(NIMA, SARA)


def test_the_night_guard_also_answers_a_revenge_that_nobody_took(plaza):
    lost = plaza.duel(NIMA, SARA)
    dare = plaza.open(NIMA, again=lost.id)
    assert plaza.card(dare).targeted and plaza.card(dare).rival == "Sara"
    refused("dare_not_yours", plaza.guard, dare, BABAK)
    plaza.later(90)
    card = plaza.card(dare)
    assert card.house and plaza.crew(NIMA, SARA) == (8 + card.moved, 12)


def test_after_the_white_flag_a_revenge_is_an_ordinary_card(plaza):
    lost = plaza.duel(NIMA, SARA)
    dares.flag(plaza.store, lost.id, SARA, "Sara", plaza.now)
    assert not plaza.card(plaza.open(NIMA, again=lost.id)).targeted


def test_nobody_takes_revenge_on_the_night_guard_or_for_others(plaza):
    lost = plaza.alone(NIMA)
    assert not plaza.card(plaza.open(NIMA, again=lost.id)).targeted
    assert not plaza.card(plaza.open(BABAK, again=plaza.duel(MINA, SARA).id)).targeted


def test_the_night_guard_knows_only_the_last_rounds_in_the_square(plaza, monkeypatch):
    asked = []
    monkeypatch.setattr(square, "guess", lambda history, claim, ways, rng: asked.append(history) or claim)
    hand = dares.offer(plaza.store, NIMA, "Nima", "private", None, plaza.now)
    plaza.guard(dares.played(plaza.store, "m1", hand.token, hand.slot("roof", "door"), plaza.now), SARA)
    dares.cancel(plaza.store, plaza.open(NIMA), NIMA, plaza.now)
    for honest in [False, False] + [True] * 10:
        plaza.alone(NIMA, honest)
    assert asked[0] == [] and sorted(asked[2]) == [False, False] and asked[3].count(True) == 1
    plaza.alone(NIMA)
    assert asked[-1] == [True] * 10
    plaza.alone(BABAK)
    assert asked[-1] == []


def test_rounds_against_the_guard_are_not_in_the_revenge_rate(plaza):
    plaza.duel(NIMA, SARA)
    plaza.alone(NIMA)
    plaza.now += 2 * DAY
    assert dares.rate(plaza.store, plaza.now) == (0, 1) and dares.numbers(plaza.store)["people"] == 2


def test_nobody_is_told_in_private_about_a_round_in_the_square(plaza):
    player = plaza.store.create_player(NIMA, "Fox", plaza.now)
    plaza.store.run("UPDATE players SET dm=1 WHERE id=?", player["id"])
    plaza.duel(NIMA, SARA)
    plaza.now += 15 * 3600
    assert dares.to_nudge(plaza.store, plaza.now) == []


def test_after_an_outage_an_empty_seat_gets_two_more_minutes(plaza):
    waiting, open_card = plaza.seat(NIMA), plaza.open(SARA)
    plaza.now += 600
    dares.wait_for_taps(plaza.store, plaza.now)
    plaza.later(119)
    assert (plaza.card(waiting).state, plaza.card(open_card).state) == ("picking", "open")


@pytest.mark.parametrize("state", ["picking", "open", "guarded"])
def test_who_leaves_ends_the_open_card_and_takes_the_name_along(plaza, state):
    dare = plaza.seat(NIMA) if state == "picking" else plaza.open(NIMA)
    if state == "guarded":
        plaza.guard(dare, SARA)
    dares.leave(plaza.store, NIMA, plaza.now)
    card = plaza.card(dare)
    assert (card.state, card.attacker) == ("peace", None) and dares.live(plaza.store) == 0
    assert "Nima" not in plaza.row(dare)["names"] and dare in dares.waiting(plaza.store, plaza.now)


def test_a_card_that_did_not_arrive_leaves_no_trace(plaza):
    dare = dares.open_square(plaza.store, NIMA, "Nima", 1, plaza.now)
    dares.drop(plaza.store, dare)
    assert plaza.row(dare) is None and plaza.seat(NIMA)


def test_a_card_without_a_message_number_is_not_edited(plaza):
    dare = dares.open_square(plaza.store, NIMA, "Nima", 1, plaza.now)
    dares.pick(plaza.store, dare, NIMA, "door", True, plaza.now)
    assert dares.waiting(plaza.store, plaza.now) == []
    dares.posted(plaza.store, dare, 7, True)
    assert dares.waiting(plaza.store, plaza.now) == [dare]
    assert (plaza.card(dare).message_id, plaza.card(dare).pictured, plaza.card(dare).square) == (7, True, True)


# ---- the numbers

def test_the_week_counts_people_of_each_evening(plaza):
    plaza.duel(NIMA, SARA)  # tonight: not over yet
    assert square.week(plaza.store, plaza.now)["nights"] == [0] * 7
    plaza.now += DAY
    dare = plaza.open(NIMA)
    dares.vote(plaza.store, dare, plaza.id(MINA), True)
    plaza.guard(dare, BABAK)
    plaza.later(30)
    plaza.alone(DARA)
    plaza.now = NOW + DAY + 7200  # the second evening is over
    week = square.week(plaza.store, plaza.now)
    assert week == {"nights": [0, 0, 0, 0, 0, 2, 4], "regulars": 1, "together": 2, "alone": 1}
    plaza.now += 6 * DAY
    assert square.week(plaza.store, plaza.now)["nights"] == [4, 0, 0, 0, 0, 0, 0]
    assert square.week(plaza.store, plaza.now)["regulars"] == 0


def test_cards_in_other_chats_are_not_in_the_week(plaza):
    hand = dares.offer(plaza.store, NIMA, "Nima", "private", None, plaza.now)
    plaza.guard(dares.played(plaza.store, "m1", hand.token, 0, plaza.now), SARA)
    assert square.week(plaza.store, plaza.now + 7200) == {"nights": [0] * 7, "regulars": 0, "together": 0, "alone": 0}
