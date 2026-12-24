"""What a player can do and carry: skills, training, coaches and tools."""

import random
from dataclasses import dataclass

from hergomesh.game import seeds, world
from hergomesh.game.errors import Refused, check_free

DAY = 86400
TOP_LEVEL = 5
BODY_POINTS = 3
BODY_MAX = 2  # at the start
TRAININGS = 3  # for one level
TRAIN_EVERY = 20 * 3600  # a little less than a day, so that the hour does not drift
FORGET_AFTER = 3 * DAY
COACH_EVERY = 3 * DAY
COACH_COST = 400  # times the next level
STRONG_USES = 3


@dataclass
class Training:
    level: int
    progress: int
    raised: bool


def _body_skills(store):
    return [world.find_thing(store, "skill", name)["id"] for name in seeds.BODY]


def ensure(store, player_id, rng):
    """Give a player a body, once."""
    ids = _body_skills(store)
    if store.one("SELECT 1 FROM skills WHERE player_id=? AND thing_id=?", player_id, ids[0]):
        return
    levels = dict.fromkeys(ids, 0)
    for _ in range(BODY_POINTS):
        room = [thing_id for thing_id in ids if levels[thing_id] < BODY_MAX]
        levels[room[rng.randrange(len(room))]] += 1
    with store.tx():
        for thing_id, points in levels.items():  # a skill trained before keeps the better level
            store.run("INSERT INTO skills(player_id, thing_id, level) VALUES(?,?,?)"
                      " ON CONFLICT DO UPDATE SET level=MAX(level, excluded.level)",
                      player_id, thing_id, points)


def _row(store, player_id, thing_id):
    return store.one("SELECT * FROM skills WHERE player_id=? AND thing_id=?", player_id, thing_id)


def level(store, player_id, thing_id) -> int:
    row = _row(store, player_id, thing_id)
    return row["level"] if row else 0


def skills(store, player_id) -> list:
    return store.all("SELECT things.id, things.name, skills.* FROM skills"
                     " JOIN things ON things.id=thing_id WHERE player_id=? ORDER BY things.id", player_id)


def tools(store, player_id) -> list:
    return store.all("SELECT things.*, tools.uses FROM tools JOIN things ON things.id=thing_id"
                     " WHERE player_id=? ORDER BY things.id", player_id)


def weakness(store, player_id) -> str:
    """What this player is weak against: the end of a sentence that starts with their name. Each
    player has an own order of the list, so only the number of used ones is stored."""
    order = list(seeds.WEAKNESSES)
    random.Random(f"weakness:{player_id}").shuffle(order)
    return order[weaknesses_used(store, player_id) % len(order)]


def weaknesses_used(store, player_id) -> int:
    row = store.one("SELECT used FROM weaknesses WHERE player_id=?", player_id)
    return row["used"] if row else 0


def new_weakness(store, player_id):
    """Somebody used the old one."""
    store.run("INSERT INTO weaknesses(player_id, used) VALUES(?,1)"
              " ON CONFLICT DO UPDATE SET used=used+1", player_id)


def spend_energy(store, player_id, cost, now):
    if store.energy(player_id, now) < cost:
        raise Refused("no_energy")
    store.run("UPDATE players SET energy=energy-? WHERE id=?", cost, player_id)


def spend_coins(store, player_id, cost):
    if store.player(player_id)["coins"] < cost:
        raise Refused("no_coins")
    store.run("UPDATE players SET coins=coins-? WHERE id=?", cost, player_id)


def _learn(store, player_id, thing_id, now, jailed=False):
    """The skill of a player who may learn it now."""
    if not jailed:
        check_free(store.player(player_id), now)
    thing = world.thing(store, thing_id)
    if not thing or thing["type"] != "skill":
        raise Refused("unknown_thing")
    store.run("INSERT OR IGNORE INTO skills(player_id, thing_id) VALUES(?,?)", player_id, thing_id)
    row = _row(store, player_id, thing_id)
    if row["level"] >= TOP_LEVEL:
        raise Refused("top_level")
    return row


def train(store, player_id, thing_id, now, jailed=False) -> Training:
    """One training. In a cell (`jailed`) it costs no energy."""
    row = _learn(store, player_id, thing_id, now, jailed)
    if now - row["trained_at"] < TRAIN_EVERY:
        raise Refused("trained")
    progress = (row["progress"] if now - row["trained_at"] <= FORGET_AFTER else 0) + 1
    raised = progress >= TRAININGS
    result = Training(row["level"] + raised, 0 if raised else progress, raised)
    with store.tx():
        spend_energy(store, player_id, 0 if jailed else 1, now)
        store.run("UPDATE skills SET level=?, progress=?, trained_at=? WHERE player_id=? AND thing_id=?",
                  result.level, result.progress, now, player_id, thing_id)
    return result


def coach(store, player_id, thing_id, now) -> int:
    """Buy the next level."""
    row = _learn(store, player_id, thing_id, now)
    if now - row["coached_at"] < COACH_EVERY:
        raise Refused("coached")
    with store.tx():
        spend_coins(store, player_id, COACH_COST * (row["level"] + 1))
        store.run("UPDATE skills SET level=level+1, coached_at=? WHERE player_id=? AND thing_id=?",
                  now, player_id, thing_id)
    return row["level"] + 1


def give_tool(store, player_id, thing_id):
    uses = STRONG_USES if world.thing(store, thing_id)["strong"] else 1
    store.run("INSERT OR REPLACE INTO tools(player_id, thing_id, uses) VALUES(?,?,?)",
              player_id, thing_id, uses)


def use_tools(store, player_id, ids, lost):
    """One operation wears the tools it used. A lost operation takes them all."""
    for thing_id in ids:
        store.run("UPDATE tools SET uses=uses-? WHERE player_id=? AND thing_id=?",
                  STRONG_USES if lost else 1, player_id, thing_id)
    store.run("DELETE FROM tools WHERE player_id=? AND uses<=0", player_id)
