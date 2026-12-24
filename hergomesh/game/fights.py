"""A player against a player: a fight, a burglary, a con or a prank, and the pursuit after it.

There are no obstacles here, because the other player is the obstacle. The attack waits in
`fights` until the other one has answered, at most ten minutes; without an answer the standing
guard (`watch`) decides. Both sides get points from what they really have, and the difference
moves the chance. The stories may come from the referee, but nothing here needs a model.
"""

import json
import random
from dataclasses import dataclass, field

from hergomesh.game import body, plans, seeds, watch, world
from hergomesh.game.errors import Refused, check_free
from hergomesh.game.plans import Outcome
from hergomesh.game.rules import DISASTER, ENERGY_MAX, HOSPITAL_SECONDS, JAIL_SECONDS, ODDS, Odds, needed, roll, won

ANSWER_SECONDS = 600  # to answer an attack, and to run after somebody who won
COST, STUDY_COST, PURSUIT_COST = 2, 1, 1  # energy
STUDY_CHANCE = 50
EVEN, STEP, LEAST, MOST = 50, 5, 10, 85  # percent; one point more or less moves it by STEP
SKILL, TOOL, WEAK, WRITTEN, AWAKE = 2, 2, 2, 1, 1  # points; a skill gives them for each level
HEAD_START = 2  # running away is easier than winning, but the attacker is not hurt
MOST_COINS = ODDS[plans.ROB_DIFFICULTY][1]
OPEN = "('wait', 'ready', 'rolling')"
# What the referee calls a plan, as a kind of attack.
OF_PLAN = {"attack": "fight", "theft": "burglary", "sabotage": "prank", "other": "con"}


@dataclass
class Points:
    total: int = 0
    parts: list = field(default_factory=list)  # (what, name, level), for the player to read
    tool: int | None = None  # the thing that is used

    def add(self, points, what, name="", level=0):
        self.total += points
        self.parts.append((what, name, level))


@dataclass
class Weighed:
    odds: Odds
    attack: Points
    defence: Points
    weak: str | None  # the weakness of the other one, if the attacker knows it


@dataclass
class Result(Outcome):
    fight_id: int = 0
    kind: str = ""  # of the attack
    way: str = ""  # how the other one answered
    weak: str | None = None  # the weakness that was used up
    missed: str = ""  # how the written answer of the other one went wrong


def chance(attack, defence) -> int:
    return max(LEAST, min(MOST, EVEN + STEP * (attack - defence)))


# ---- the points

def _skill(store, player_id, names, points):
    levels = {row["name"]: row["level"] for row in body.skills(store, player_id)}
    best = max(names, key=lambda name: levels.get(name, 0))
    if levels.get(best):
        points.add(SKILL * levels[best], "skill", best, levels[best])


def _tool(store, player_id, names, points, only=None):
    """One tool that fits, the cheapest, because the attacker wears it out."""
    fitting = [row for row in body.tools(store, player_id)
               if row["name"] in names and (only is None or row["id"] in only)]
    if fitting:
        best = min(fitting, key=lambda row: (row["cost"], row["id"]))
        points.add(TOOL, "tool", best["name"])
        points.tool = best["id"]


def strength(store, attacker_id, target_id, kind, written=False) -> Points:
    """What the attacker brings."""
    points, ready = Points(), seeds.FIGHTS[kind]
    _skill(store, attacker_id, ready["skills"], points)
    _tool(store, attacker_id, ready["tools"], points)
    if known(store, attacker_id, target_id):
        points.add(WEAK, "weak")
    if written:
        points.add(WRITTEN, "written")
    return points


def defence(store, player_id, kind, way, written=False) -> Points:
    """What stands against it: `stand` in the way, `run` from it, or only the `guard`."""
    points, ready = Points(), seeds.FIGHTS[kind]
    if way == "run":
        _skill(store, player_id, ("نفس",), points)
        _tool(store, player_id, ready["ride"], points)
        points.add(HEAD_START, "start")
        return points
    _skill(store, player_id, ready["shield"], points)
    _tool(store, player_id, ready["cover"], points, watch.tools(store, player_id) if way == "guard" else None)
    if way == "stand":
        points.add(AWAKE, "awake")
    if written:
        points.add(WRITTEN, "written")
    return points


# ---- the weakness of somebody else

def known(store, player_id, target_id) -> str | None:
    """The weakness of the target, when this player found it and nobody has used it up since."""
    row = store.one("SELECT used FROM studied WHERE player_id=? AND target_id=?", player_id, target_id)
    return body.weakness(store, target_id) if row and row["used"] == body.weaknesses_used(store, target_id) else None


def learn(store, player_id, target_id):
    store.run("INSERT OR REPLACE INTO studied(player_id, target_id, used) VALUES(?,?,?)",
              player_id, target_id, body.weaknesses_used(store, target_id))


def study_odds(store, player_id, target_id, now) -> Odds:
    check_free(store.player(player_id), now)
    target = store.player(target_id)
    if not target or target["banned"]:
        raise Refused("unknown_target")
    if target_id == player_id:
        raise Refused("self_target")
    if known(store, player_id, target_id):
        raise Refused("weak_known")
    if store.energy(player_id, now) < STUDY_COST:
        raise Refused("no_energy")
    return Odds(needed(STUDY_CHANCE), move="study", about=target["nickname"])


def study(store, player_id, target_id, now, rng, dice=None) -> Outcome:
    """Ask around about somebody. The story is the weakness."""
    need = study_odds(store, player_id, target_id, now).need
    with store.tx():
        body.spend_energy(store, player_id, STUDY_COST, now)
        rolled = dice or roll(rng)
        result = Outcome("done", success=won(rolled, need), roll=rolled, need=need, target_id=target_id)
        if result.success:
            learn(store, player_id, target_id)
            result.story = body.weakness(store, target_id)
        elif rolled == DISASTER:
            result.penalty = "jail"
            store.run("UPDATE players SET jail_until=? WHERE id=?", now + JAIL_SECONDS, player_id)
    return result


# ---- the attack

def get(store, fight_id):
    return store.one("SELECT * FROM fights WHERE id=?", fight_id)


def is_away(player, now) -> bool:
    return player["jail_until"] > now or player["hospital_until"] > now


def check(store, attacker_id, now, kind=None, target_id=None, text=""):
    """The other player, when this attack may begin now. The target is given or named in the text
    after '#'; without a kind the referee still has to read the text."""
    attacker = store.player(attacker_id)
    check_free(attacker, now)
    if _busy(store, attacker_id):
        raise Refused("in_fight")
    target = plans.find_target(store, attacker, text, target_id, now)
    if not target:
        raise Refused("unknown_target")
    if kind is not None and kind not in seeds.FIGHTS:
        raise Refused("unknown_fight")
    if _busy(store, target["id"]):
        raise Refused("target_in_fight")
    if kind and kind != "burglary" and is_away(target, now):
        raise Refused("target_away")
    if store.energy(attacker_id, now) < COST:
        raise Refused("no_energy")
    return target


def _busy(store, player_id):
    return store.one(f"SELECT 1 FROM fights WHERE ? IN (attacker_id, target_id) AND state IN {OPEN}", player_id)


def ready_endings(kind, actor, target) -> tuple:
    """A won and a lost ending without a model."""
    return tuple(random.choice(seeds.FIGHTS[kind][end]).format(actor=actor, target=target) for end in ("win", "lose"))


def begin(store, attacker_id, target_id, kind, endings, layer, now, written=False) -> int:
    """Pay for the attack. It waits for an answer, or not when the other one cannot give any."""
    target = check(store, attacker_id, now, kind, target_id)
    waits = watch.can_answer(store, target, now)
    data = {"endings": list(endings), "layer": layer, "written": written}
    with store.tx():
        body.spend_energy(store, attacker_id, COST, now)
        store.run("UPDATE players SET protected_until=0 WHERE id=?", attacker_id)
        return store.run(
            "INSERT INTO fights(attacker_id, target_id, kind, state, ends_at, data, created_at)"
            " VALUES(?,?,?,?,?,?,?)", attacker_id, target_id, kind, "wait" if waits else "ready",
            now + ANSWER_SECONDS, json.dumps(data, ensure_ascii=False), now).lastrowid


def alarm(store, player_id, now):
    """The attack that this player can still answer."""
    return store.one("SELECT * FROM fights WHERE target_id=? AND state='wait' AND ends_at>?", player_id, now)


def strike(store, player_id):
    """The attack of this player that has not ended yet."""
    return store.one(f"SELECT * FROM fights WHERE attacker_id=? AND state IN {OPEN}", player_id)


def answer(store, fight_id, player_id, way, now, endings=None, written=False):
    """What the other one does, once. `endings` are the referee's for an answer in own words, if
    it read them."""
    fight = get(store, fight_id)
    if not fight or (fight["target_id"], fight["state"]) != (player_id, "wait") or way not in ("stand", "run"):
        raise Refused("fight_late")
    check_free(store.player(player_id), now)
    data = json.loads(fight["data"]) | {"answered": written, **({"answer": list(endings)} if endings else {})}
    store.run("UPDATE fights SET state='ready', way=?, data=? WHERE id=?",
              way, json.dumps(data, ensure_ascii=False), fight_id)


def let_guard(store, fight_id):
    """Nobody will answer."""
    store.run("UPDATE fights SET state='ready' WHERE id=? AND state='wait'", fight_id)


def due(store, now) -> list:
    """The attacks whose dice can fall. One whose answer the referee is reading waits for it."""
    return [row["id"] for row in store.all(
        "SELECT * FROM fights WHERE state='ready' OR state='wait' AND ends_at<=? ORDER BY ends_at", now)
        if row["state"] == "ready" or row["target_id"] not in store.busy]


def claim(store, fight_id, now):
    """The attack whose dice fall now, for the first who asks; None for the others."""
    taken = store.run("UPDATE fights SET state='rolling' WHERE id=?"
                      " AND (state='ready' OR state='wait' AND ends_at<=?)", fight_id, now).rowcount
    return get(store, fight_id) if taken else None


def later(store, fight_id):
    store.run("UPDATE fights SET state='ready' WHERE id=? AND state='rolling'", fight_id)


def recover(store):
    """The bot stopped while dice were falling: they fall again."""
    store.run("UPDATE fights SET state='ready' WHERE state='rolling'")


def release(store, fight_id):
    """The attack cannot go on: give its energy back, once."""
    with store.tx():
        if store.run(f"UPDATE fights SET state='void' WHERE id=? AND state IN {OPEN}", fight_id).rowcount:
            store.run("UPDATE players SET energy=MIN(?, energy+?) WHERE id=?",
                      ENERGY_MAX, COST, get(store, fight_id)["attacker_id"])


def check_on(store, fight, now):
    """Ten minutes are long: the attacker may be in jail by now, or somebody may be banned."""
    attacker, target = store.player(fight["attacker_id"]), store.player(fight["target_id"])
    if attacker["banned"] or is_away(attacker, now) or target["banned"]:
        raise Refused("interrupted")


def weigh(store, fight) -> Weighed:
    """The points of both sides and the odds, for the attacker to read while the dice fall."""
    data, attacker_id, target_id = json.loads(fight["data"]), fight["attacker_id"], fight["target_id"]
    attack = strength(store, attacker_id, target_id, fight["kind"], data["written"])
    against = defence(store, target_id, fight["kind"], fight["way"], data.get("answered", False))
    return Weighed(Odds(needed(chance(attack.total, against.total))), attack, against,
                   known(store, attacker_id, target_id))


def finish(store, fight, weighed, now, rng, dice=None) -> Result:
    """Let the dice decide, and move the coins."""
    check_on(store, fight, now)
    data, ready = json.loads(fight["data"]), seeds.FIGHTS[fight["kind"]]
    attacker, target = store.player(fight["attacker_id"]), store.player(fight["target_id"])
    names = {"actor": attacker["nickname"], "target": target["nickname"]}
    rolled, need = dice or roll(rng), weighed.odds.need
    result = Result("done", success=won(rolled, need), layer=data["layer"], target_id=target["id"], roll=rolled,
                    need=need, fight_id=fight["id"], kind=fight["kind"], way=fight["way"])
    with store.tx():
        if result.success:
            result.story, result.missed = data["endings"][0], data.get("answer", ("", ""))[1]
            if fight["way"] == "run" and data["layer"] == 3:  # a ready story knows nothing of the running
                result.story = random.choice(ready["cornered"]).format(**names)
            most = min(MOST_COINS, int(target["coins"] * ready["share"]))
            plans.pay(store, result, attacker, target["id"], most, ready["plan"], now)
            if weighed.weak:
                result.weak = weighed.weak
                body.new_weakness(store, target["id"])
        elif fight["way"] == "run":
            result.story = random.choice(ready["gone"]).format(**names)
        else:  # who wrote the answer reads how it worked
            result.story = data["answer"][0] if "answer" in data else data["endings"][1]
            if ready["risky"]:
                plans.punish(store, result, attacker["id"], ready["plan"], now, rng)
        if weighed.attack.tool:
            body.use_tools(store, attacker["id"], [weighed.attack.tool], lost=not result.success)
        result.action_id = store.run(
            "INSERT INTO actions(player_id, target_id, kind, success, delta, story, layer, created_at)"
            " VALUES(?,?,?,?,?,?,?,?)", attacker["id"], target["id"], ready["plan"], result.success, result.delta,
            result.story, result.layer, now).lastrowid
        store.run("UPDATE fights SET state=?, ends_at=?, action_id=? WHERE id=?",
                  "chase" if result.delta else "done", now + ANSWER_SECONDS, result.action_id, fight["id"])
    return result


# ---- the pursuit

def pursuit(store, player_id, now):
    """Who this player can still run after."""
    return store.one("SELECT f.*, a.delta, p.nickname FROM fights f JOIN actions a ON a.id=action_id"
                     " JOIN players p ON p.id=attacker_id WHERE f.target_id=? AND state='chase' AND ends_at>?"
                     " AND p.banned=0 AND NOT EXISTS(SELECT 1 FROM events WHERE kind='trial'"
                     " AND json_extract(events.data, '$.action')=action_id) ORDER BY ends_at", player_id, now)


def race(store, fight_id, player_id, now) -> Odds:
    """What it takes to catch the one who won: breath and wheels against breath and wheels."""
    fight = get(store, fight_id)
    if not fight or (fight["target_id"], fight["state"]) != (player_id, "chase") or fight["ends_at"] <= now:
        raise Refused("chase_over")
    check_free(store.player(player_id), now)
    if store.one("SELECT 1 FROM events WHERE kind='trial' AND json_extract(data, '$.action')=?", fight["action_id"]):
        raise Refused("in_court")
    if store.energy(player_id, now) < PURSUIT_COST:
        raise Refused("no_energy")
    speed = [_speed(store, runner) for runner in (player_id, fight["attacker_id"])]
    return Odds(needed(chance(*speed)))


def _speed(store, player_id) -> int:
    breath = body.level(store, player_id, world.find_thing(store, "skill", "نفس")["id"])
    return SKILL * breath + TOOL * any(row["vehicle"] for row in body.tools(store, player_id))


def catch(store, fight_id, player_id, now, rng, dice=None) -> Outcome:
    """Run after the attacker, once. The coins come back, as far as they are still there."""
    need, fight = race(store, fight_id, player_id, now).need, get(store, fight_id)
    names = {"actor": store.player(fight["attacker_id"])["nickname"], "target": store.player(player_id)["nickname"]}
    rolled = dice or roll(rng)
    result = Outcome("done", success=won(rolled, need), roll=rolled, need=need, target_id=fight["attacker_id"])
    result.story = random.choice(seeds.PURSUIT["caught" if result.success else "away"]).format(**names)
    with store.tx():
        body.spend_energy(store, player_id, PURSUIT_COST, now)
        if result.success:
            taken = store.one("SELECT delta FROM actions WHERE id=?", fight["action_id"])["delta"]
            result.delta = min(taken, store.player(fight["attacker_id"])["coins"])
            store.run("UPDATE players SET coins=coins-?, hospital_until=MAX(hospital_until, ?) WHERE id=?",
                      result.delta, now + HOSPITAL_SECONDS, fight["attacker_id"])
            store.run("UPDATE players SET coins=coins+? WHERE id=?", result.delta, player_id)
        store.run("UPDATE fights SET state=? WHERE id=?", "caught" if result.success else "done", fight_id)
    return result
