"""The square without Telegram: its hours, the call for a duel and the night guard."""

import random

import pytest

from hergomesh.game import square

DAY = 86_400
WAYS = ("door", "window", "roof")


# ---- the call, the hours and the guard's guess

@pytest.mark.parametrize("text, stake", [
    ("کُری", 1), ("کری", 1), ("كري", 1), ("  کُری   ۲ ", 2), ("کری۲", 2), ("کُری 3", 3), ("کُری ٣", 3), ("کُری\u200c۲", 2),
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
