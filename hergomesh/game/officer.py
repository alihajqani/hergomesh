"""The officer who remembers. Every player has one, always the same, who brings up the last meeting.

Who gets away makes the officer angry, and an angry officer is harder to outrun. An arrest or some
quiet days calm them again. What the officer says is in the texts; no model is needed.
"""

import json

from hergomesh.game import seeds

TOP = 3  # how angry an officer can get
WARY = 5  # percent less for a flight, for each step of anger
COOL = 2 * 86400  # one step less after so long
FRESH = 600  # seconds after which there is no point in saying it any more
ESCAPES = ("away", "out", "unsolved")  # the other meetings end well for the officer


def _row(store, player_id) -> dict:
    row = store.one("SELECT * FROM officers WHERE player_id=?", player_id)
    if row:
        return dict(row)
    return {"player_id": player_id, "officer": player_id % len(seeds.OFFICERS), "met": 0, "heat": 0, "at": 0,
            "last": None, "word": None}


def _heat(row, now) -> int:
    return max(0, row["heat"] - int(max(0, now - row["at"]) // COOL))


def meet(store, player_id, kind, place, now):
    """The two met again: jail, caught, away, out (of jail), exposed or unsolved. `place` is the
    title of the job, or empty."""
    row = _row(store, player_id)
    heat = min(TOP, _heat(row, now) + 1) if kind in ESCAPES else 0
    this = {"kind": kind, "place": place}
    word = this | {"before": row["last"] and json.loads(row["last"]), "met": row["met"] + 1}
    store.run("INSERT OR REPLACE INTO officers(player_id, officer, met, heat, at, last, word) VALUES(?,?,?,?,?,?,?)",
              player_id, row["officer"], row["met"] + 1, heat, now, json.dumps(this, ensure_ascii=False),
              json.dumps(word, ensure_ascii=False))


def about(store, player_id, now) -> dict:
    row = _row(store, player_id)
    return {"name": seeds.OFFICERS[row["officer"] % len(seeds.OFFICERS)], "met": row["met"], "heat": _heat(row, now)}


def word(store, player_id, now) -> dict | None:
    """What the officer has to say about the meeting of a moment ago, once."""
    row = _row(store, player_id)
    if not row["word"]:
        return None
    store.run("UPDATE officers SET word=NULL WHERE player_id=?", player_id)
    return json.loads(row["word"]) | about(store, player_id, now) if now - row["at"] < FRESH else None
