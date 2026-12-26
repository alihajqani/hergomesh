"""The square: one group for the whole city, open for half an hour every night.

Here are its hours, the word that starts a duel, and the night guard who sits down when nobody else
does. The duel itself is a dare, in `game/dares.py`.
"""

import re

from hergomesh.game.rules import HALF_SPACE, normalize

DAY = 86400
CALLS = 63_600  # seconds after midnight UTC: 21:10 in Tehran, when those who asked are called
OPENS = 63_900  # 21:15
CLOSES = 65_700  # 21:45
STAKES = (1, 2, 3)
HOUSE = 0  # the Telegram id of the night guard, which no person has
REMEMBERS = 10  # rounds of a player that the night guard keeps in mind

_CALL = re.compile(r"کری\s*(\d{1,3})?")
_UNSEEN = str.maketrans("", "", f"\u064f{HALF_SPACE}")  # the sign over the first letter, and the half-space


def is_open(now) -> bool:
    return OPENS <= now % DAY < CLOSES


def stake_of(text) -> int | None:
    """The stake that somebody calls out, also one that is not allowed. None: this is no call for a duel."""
    call = _CALL.fullmatch(normalize(text).translate(_UNSEEN))
    return call and int(call[1] or STAKES[0])


# ---- the night guard

def belief(history) -> float:
    """How likely the guard takes the next claim for true. `history` says which of the last ones were."""
    return (sum(history) + 1) / (len(history) + 2)


def guess(history, claim, ways, rng) -> str:
    """Where the night guard stands. Who always does the same gets caught; who mixes well does not."""
    if rng.random() < belief(history):
        return claim
    return rng.choice([way for way in ways if way != claim])
