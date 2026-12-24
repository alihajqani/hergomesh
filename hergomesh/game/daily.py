"""The plan of the day: one puzzle for the whole city, with the same things for everybody.

No dice, no energy and nothing of the player's own, so results can be compared. A player has three
tries, by buttons or in own words. The buttons know the ways that stand in `cases`; the referee may
also accept another use of a thing. Marks are "g" for solved, "y" for close and "r" for no.
"""

import json
import random
from dataclasses import dataclass
from functools import lru_cache
from itertools import permutations

from hergomesh import judge
from hergomesh.game import cases, tale
from hergomesh.game.errors import Refused
from hergomesh.game.freetext import FINAL_TOKENS, PLAN_LIMIT, TEXT_SECONDS, _clean, _colour, busy
from hergomesh.game.operations import Mark

DAY = 86400
FIRST_DAY = 20811  # 2026-12-24, the day of puzzle 1
TRIES = 3
COINS = (300, 200, 120)  # for solving it on the first, second or third try
IDLE = 3  # texts in a day that are no plan; later ones do not reach the model
STATES = {"g": "solved", "y": "idea", "r": "open"}


@dataclass(frozen=True)
class Case:
    number: int
    title: str
    line: str
    kit: tuple  # things: {"ref", "type", "name"}
    obstacles: tuple  # (name, the places in the kit that open it)
    win: str


@dataclass
class Board:
    """What a player has done with the puzzle of a day."""
    case: Case
    day: int
    tries: list  # {"marks": "gyrr", "picks": [places in the kit or None], "written": bool}
    draft: list  # the plan so far: for each obstacle a place in the kit, or None
    solved: bool
    coins: int
    idle: int
    shared: bool

    @property
    def over(self) -> bool:
        return self.solved or len(self.tries) >= TRIES


@dataclass
class End:
    """How one try went."""
    marks: str = ""
    solved: bool = False
    over: bool = False
    coins: int = 0
    story: str = ""
    status: str = "done"  # or nothing, rejected, no_model: then no try was lost


def today(now) -> int:
    return int(now // DAY)


@lru_cache(maxsize=8)
def case(day) -> Case:
    raw = cases.CASES[(day - FIRST_DAY) % len(cases.CASES)]
    names = list(raw["kit"])
    random.Random(f"kit:{day}").shuffle(names)  # so that their order says nothing
    kit = tuple({"ref": f"k{i}", "type": type_, "name": name}
                for i, (type_, _, name) in enumerate(entry.partition(":") for entry in names))
    place = {thing["name"]: i for i, thing in enumerate(kit)}
    return Case(day - FIRST_DAY + 1, raw["title"], raw["line"], kit,
                tuple((name, frozenset(place[thing] for thing in fits)) for name, fits in raw["obstacles"]), raw["win"])


def solution(case_) -> tuple:
    """A plan that solves everything: a place in the kit for each obstacle."""
    return next(way for way in permutations(range(len(case_.kit)), len(case_.obstacles))
                if all(thing in fits for thing, (_, fits) in zip(way, case_.obstacles)))


def board(store, player_id, day) -> Board:
    row, puzzle = store.one("SELECT * FROM daily WHERE player_id=? AND day=?", player_id, day), case(day)
    if not row:
        return Board(puzzle, day, [], [None] * len(puzzle.obstacles), False, 0, 0, False)
    return Board(puzzle, day, json.loads(row["tries"]), json.loads(row["draft"]), bool(row["solved"]), row["coins"],
                 row["idle"], bool(row["shared"]))


def _save(store, player_id, found, now=None):
    store.run("INSERT INTO daily(player_id, day, tries, draft, solved, coins, idle, shared, done_at)"
              " VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(player_id, day) DO UPDATE SET tries=excluded.tries,"
              " draft=excluded.draft, solved=excluded.solved, coins=excluded.coins, idle=excluded.idle,"
              " shared=excluded.shared, done_at=COALESCE(excluded.done_at, done_at)",
              player_id, found.day, json.dumps(found.tries), json.dumps(found.draft), found.solved, found.coins,
              found.idle, found.shared, now)


def _open(store, player_id, day) -> Board:
    found = board(store, player_id, day)
    if found.over:
        raise Refused("daily_over")
    return found


# ---- by buttons

def put(store, player_id, day, thing) -> Board:
    """Use this thing for the first obstacle that has none yet."""
    found = _open(store, player_id, day)
    if thing not in range(len(found.case.kit)) or thing in found.draft or None not in found.draft:
        raise Refused("daily_used")
    found.draft[found.draft.index(None)] = thing
    _save(store, player_id, found)
    return found


def clear(store, player_id, day) -> Board:
    found = _open(store, player_id, day)
    found.draft = [None] * len(found.draft)
    _save(store, player_id, found)
    return found


def crack(store, player_id, day, now) -> End:
    """Try the plan that the buttons made."""
    found = _open(store, player_id, day)
    if None in found.draft:
        raise Refused("daily_open")
    proved = {(i, thing) for old in found.tries for i, thing in enumerate(old["picks"]) if old["marks"][i] == "g"}
    marks = ""
    for i, thing in enumerate(found.draft):
        elsewhere = any(thing in fits for _, fits in found.case.obstacles)
        marks += "g" if thing in found.case.obstacles[i][1] or (i, thing) in proved else "y" if elsewhere else "r"
    end = _commit(store, player_id, found, marks, found.draft, False, now)
    end.story = found.case.win if end.solved else ""
    return end


def _commit(store, player_id, found, marks, picks, written, now) -> End:
    """Count a try, and pay for the one that solves it. What was right stays in the plan."""
    found.tries.append({"marks": marks, "picks": list(picks), "written": written})
    found.draft = [thing if mark == "g" else None for thing, mark in zip(picks, marks)]
    found.solved = set(marks) == {"g"}
    if found.solved:
        found.coins = COINS[len(found.tries) - 1]
    with store.tx():
        _save(store, player_id, found, now if found.over else None)
        store.run("UPDATE players SET coins=coins+? WHERE id=?", found.coins, player_id)
    return End(marks, found.solved, found.over, found.coins)


# ---- in the player's own words

def _read(puzzle, data) -> tuple:
    """The marks and the picks of a written plan. A thing works once: first where it is listed."""
    count = len(puzzle.obstacles)
    uses = [(i, int(ref[1:])) for i, ref in data["uses"]
            if i < count and ref in {thing["ref"] for thing in puzzle.kit}]
    uses.sort(key=lambda use: use[1] not in puzzle.obstacles[use[0]][1])
    picks = [None] * count
    for i, thing in uses:
        if picks[i] is None and thing not in picks:
            picks[i] = thing
    marks = "".join("g" if picks[i] is not None else "y" if i in data["ideas"] else "r" for i in range(count))
    return marks, picks


def _keep(found, marks, picks) -> tuple:
    """Who writes only about the rest does not lose what was right in an earlier try."""
    right = [(i, thing) for old in reversed(found.tries) for i, thing in enumerate(old["picks"]) if old["marks"][i] == "g"]
    for i, thing in right:
        if marks[i] != "g" and thing not in picks:
            marks, picks[i] = marks[:i] + "g" + marks[i + 1:], thing
    return marks, picks


def _idle(store, player_id, day, status) -> End:
    """A text that is no plan costs no try, but only a few of them are read."""
    found = _open(store, player_id, day)
    found.idle += 1
    _save(store, player_id, found)
    return End(status=status)


async def write(store, referee, player_id, text, clock) -> End:
    """Try a plan in the player's own words. It counts for the day on which it was sent."""
    day, text = today(clock()), _clean(text, PLAN_LIMIT)
    found = _open(store, player_id, day)
    if found.idle >= IDLE:
        raise Refused("daily_idle")
    puzzle = found.case
    facts = {
        "player": store.player(player_id)["nickname"], "plan": text,
        "scene": {"title": puzzle.title, "line": puzzle.line, "who": None},
        "obstacles": [{"n": i + 1, "name": name} for i, (name, _) in enumerate(puzzle.obstacles)],
        "have": list(puzzle.kit), **_colour(store, player_id)}
    with busy(store, player_id):
        answer = await referee.ask(judge.FINAL_PROMPT, facts, judge.parse_final(text), timeout=TEXT_SECONDS,
                                   max_tokens=FINAL_TOKENS, task="داوری نقشه‌ی روز")
    if not answer:
        return End(status="no_model")
    data = answer[0]
    if not data["allowed"]:
        return _idle(store, player_id, day, "rejected")
    marks, picks = _read(puzzle, data)
    if set(marks) == {"r"}:
        return _idle(store, player_id, day, "nothing")
    found = _open(store, player_id, day)  # a button may have used the last try meanwhile
    marks, picks = _keep(found, marks, picks)
    end = _commit(store, player_id, found, marks, picks, True, clock())
    end.story = _story(puzzle, data, marks, end.solved)
    return end


def _story(puzzle, data, marks, solved) -> str:
    if not data["tale"]:
        return data["success_text" if solved else "fail_text"]
    states = [Mark(name, STATES[mark]) for (name, _), mark in zip(puzzle.obstacles, marks)]
    telling = tale.tell(data["tale"], states, "")
    return telling.win if solved else telling.lose


# ---- the city together

def grid(found) -> str:
    """The tries as squares, from right to left like the obstacles in the text."""
    squares = str.maketrans({"g": "🟩", "y": "🟨", "r": "🟥"})
    return "\n".join(f"\u200f{one['marks'].translate(squares)}{' ✍️' if one['written'] else ''}" for one in found.tries)


def crowd(store, day) -> tuple:
    """How many players have tried the puzzle of this day, and how many solved it."""
    return tuple(store.one("SELECT COUNT(*), COALESCE(SUM(solved), 0) FROM daily WHERE day=? AND tries!='[]'", day))


def rank(store, player_id, day) -> int:
    """The place of a player among those who solved it, by time."""
    return 1 + store.one("SELECT COUNT(*) FROM daily WHERE day=? AND solved=1 AND done_at<"
                         " (SELECT done_at FROM daily WHERE day=? AND player_id=?)", day, day, player_id)[0]


def streak(store, player_id, day) -> int:
    """Days in a row with a solved puzzle. Today may still be open."""
    days = {row["day"] for row in store.all("SELECT day FROM daily WHERE player_id=? AND solved=1", player_id)}
    last = day if day in days else day - 1
    count = 0
    while last - count in days:
        count += 1
    return count


def best_hood(store, day) -> str | None:
    """The neighborhood where most players solved it; with as many, the one with fewer tries."""
    row = store.one("SELECT n.name FROM daily d JOIN players p ON p.id=d.player_id"
                    " JOIN neighborhoods n ON n.id=p.neighborhood_id WHERE d.day=? AND d.solved=1 AND p.banned=0"
                    " GROUP BY n.id ORDER BY COUNT(*) DESC, SUM(json_array_length(d.tries)), MIN(d.done_at) LIMIT 1", day)
    return row and row["name"]


def share(store, player_id, day):
    """Mark the result as shown in the group of the player, once; returns that group."""
    found = board(store, player_id, day)
    if not found.over:
        raise Refused("daily_first")
    hood = store.neighborhood(store.player(player_id)["neighborhood_id"])
    if hood["chat_id"] is None:
        raise Refused("no_group")
    if not store.run("UPDATE daily SET shared=1 WHERE player_id=? AND day=? AND shared=0", player_id, day).rowcount:
        raise Refused("already")
    return hood["chat_id"]


def unshare(store, player_id, day):
    """The card did not reach the group, so it may be tried again."""
    store.run("UPDATE daily SET shared=0 WHERE player_id=? AND day=?", player_id, day)
