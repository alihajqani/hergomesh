"""The square: one group for the whole city, open for half an hour every night.

Here are its hours, the word that starts a duel, and the night guard who sits down when nobody else
does. The duel itself is a dare, in `game/dares.py`.
"""

import re
from collections import Counter
from dataclasses import dataclass

from hergomesh.game.rules import HALF_SPACE, normalize

DAY = 86400
CALLS = 63_600  # seconds after midnight UTC: 21:10 in Tehran, when those who asked are called
OPENS = 63_900  # 21:15
CLOSES = 65_700  # 21:45
STAKES = (1, 2, 3)
CHAT = "square"  # what `dares.chat` says of its cards
HOUSE = 0  # the Telegram id of the night guard, which no person has
REMEMBERS = 10  # rounds of a player that the night guard keeps in mind

_CALL = re.compile(r"کری\s*(\d{1,3})?")
_UNSEEN = str.maketrans("", "", f"\u064f\u200d{HALF_SPACE}")  # the sign over the first letter, the joiner and the half-space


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


# ---- what an evening was like

@dataclass
class Night:
    people: int  # who played or voted, without the night guard
    rounds: int
    alone: int  # rounds against the night guard
    bluffs: int  # bluffs that got through


def _people(store, day) -> set:
    """Who played or voted, without the night guard."""
    when = _when(day)
    return {row[0] for row in store.all(
        f"SELECT attacker_id {_ROUNDS} UNION SELECT defender_id {_ROUNDS}"
        f" UNION SELECT person_id FROM dare_votes WHERE dare_id IN (SELECT id {_ROUNDS})", *when, *when, *when)
    } - {_house(store)}


# The rounds that were opened on one evening. `done_at` has an index: the table grows with every card in every chat.
_ROUNDS = ("FROM dares WHERE done_at>=? AND created_at>=? AND created_at<? AND chat=?"
           " AND state IN ('passed', 'caught')")


def _when(day) -> tuple:
    start = day * DAY + OPENS
    return start, start, day * DAY + CLOSES, CHAT


def _house(store):
    row = store.one("SELECT id FROM dare_people WHERE tg_id=?", HOUSE)
    return row and row["id"]


def night(store, day) -> Night:
    rounds, alone, bluffs = store.one(
        "SELECT COUNT(*), COUNT(CASE WHEN defender_id IS ? THEN 1 END),"
        f" COUNT(CASE WHEN state='passed' AND claim!=real THEN 1 END) {_ROUNDS}", _house(store), *_when(day))
    return Night(len(_people(store, day)), rounds, alone, bluffs)


def week(store, now) -> dict:
    """The last seven evenings that are over, the oldest first: how many people came to each, how many came
    more than once, and how many rounds there were among people and against the night guard."""
    last = int(now // DAY) - (now % DAY < CLOSES)
    days = range(last - 6, last + 1)
    came = [_people(store, day) for day in days]
    nights = [night(store, day) for day in days]
    evenings = Counter(person for people in came for person in people)
    return {"nights": [len(people) for people in came], "regulars": sum(count > 1 for count in evenings.values()),
            "together": sum(n.rounds - n.alone for n in nights), "alone": sum(n.alone for n in nights)}


# ---- who wants to hear that it opens

def call(store, player_id, now):
    """Call this player every night. Whoever asks when it is open already is called from tomorrow on."""
    told = int(now // DAY) if now % DAY >= OPENS else 0
    store.run("INSERT OR IGNORE INTO square_calls(player_id, told) VALUES(?,?)", player_id, told)


def toggle_call(store, player_id, now) -> bool:
    if store.run("DELETE FROM square_calls WHERE player_id=?", player_id).rowcount:
        return False
    call(store, player_id, now)
    return True


def to_call(store, now) -> list:
    """The Telegram ids of who should hear it now. It is noted before the message, so nobody hears it twice."""
    if not CALLS <= now % DAY < CLOSES:
        return []
    today = int(now // DAY)
    with store.tx():
        rows = store.all("SELECT p.id, p.tg_id FROM square_calls c JOIN players p ON p.id=c.player_id"
                         " WHERE c.told<? AND p.dm=1 AND p.banned=0 ORDER BY p.id", today)
        for row in rows:
            store.run("UPDATE square_calls SET told=? WHERE player_id=?", today, row["id"])
    return [row["tg_id"] for row in rows]
