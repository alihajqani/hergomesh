"""Operations: a job in a scene of the city, its preparation, the big moment and the chase.

Every rule and number is here, and none of it needs a model. A thing a player has is named
by a short reference: "t7" is thing 7, and "s1.0" is the secret in solution 0 of obstacle 1.
"""

import json
import random
from dataclasses import dataclass, field

from hergomesh.game import body, officer, offices, places, seeds, whodunit, world
from hergomesh.game.city import chain_step
from hergomesh.game.errors import Refused, check_free
from hergomesh.game.rules import (DISASTER, ENERGY_MAX, JAIL_CHANCE, JAIL_SECONDS, LEGEND, Odds, chain_bonus, needed,
                                  roll, won)

DAY = 86400
JOB_SECONDS = 7 * DAY  # after the last step, so that days in the gym do not end a job
REST_SECONDS = 7 * DAY  # before the same player can win the same scene again
CHASE_SECONDS = 600
STEP_COST, GO_COST = 1, 2  # energy
SCOUT_CHANCE, GRAB_CHANCE = 70, 50
BASE_CHANCE, PREPARED = 5, 80  # percent: with nothing, and what full preparation adds
RUN_CHANCE, RUN_BREATH, RUN_RIDE, RUN_IDEA, RUN_MAX = 35, 10, 20, 10, 85
WRITTEN_BONUS = 10  # percent more coins for a written plan; coins, as two dice move in big steps
UNLISTED_SKILL = 2  # the level a skill needs where the scene does not mention it
DECOYS = 4
DOORS = 2  # ways that a job can get from outside after a loss


@dataclass
class Job:
    id: int
    player_id: int
    scene_id: int
    state: str  # open, chase, done or dropped
    ends_at: float
    card: dict
    seen: list  # obstacles the player knows about
    found: list = field(default_factory=list)  # references of secrets
    hints: list = field(default_factory=list)  # solutions the player has heard of, "1.0"
    helpers: list = field(default_factory=list)  # ids of things
    steps: int = 0  # what was done in it, the plan too; 0 means that the player only looked
    chase: dict | None = None
    hood: int | None = None  # where it happens; None in a job from before the neighborhoods had places
    early: str | None = None  # a whole plan that came as a step, waiting for its button
    plans: int = 0  # how many such plans came, so that an old button is known
    offers: dict = field(default_factory=dict)  # thing id -> the player's name for it, a story, its obstacle
    todo: list = field(default_factory=list)  # several moves of one text, waiting for their button
    lists: int = 0  # how many such lists came, so that an old button is known
    story: str | None = None  # how the last lost plan ended
    doors: int = 0


@dataclass
class Lead:
    """Something new about the job that did not come from a scout."""
    what: str  # obstacle, secret or hint
    text: str  # the obstacle, the secret, or the thing that helps
    obstacle: str


@dataclass
class Step:
    ok: bool
    roll: tuple  # two dice
    need: int
    what: str | None = None  # obstacle, secret or hint
    text: object = None  # a hint is a pair: the thing and the obstacle
    jailed: bool = False


@dataclass
class Mark:
    """How one obstacle went: solved, idea (half), weak (the skill was too low) or open."""
    name: str
    state: str
    how: str | None = None


@dataclass
class Result:
    chance: int
    need: int
    roll: tuple  # two dice
    success: bool
    story: str
    layer: int
    marks: list = field(default_factory=list)
    reward: int = 0  # what the player carries, before the chase
    chase: bool = False
    caught: bool = False
    delta: int = 0
    links: int = 0
    penalty: str | None = None
    action_id: int | None = None
    target_id: int | None = None
    bounty: int = 0
    doubled: bool = False  # a double six for a plan that was at least half prepared
    near: bool = False  # a full plan that missed by one: the player carries the loot into a chase
    bonus: int = 0  # the part of the reward that a written plan added
    door: Lead | None = None  # what a lost plan gave away, for the next try
    before: str = ""  # the part of the story that was told above the dice
    broke: int | None = None  # the obstacle where the story turned
    change: dict | None = None  # what the neighborhood did after a win
    ousted: dict | None = None  # the player who lost the office because of it
    freed: dict | None = None  # the friend in jail that the job was for
    case: int | None = None  # the event where others look for who did it


# ---- jobs in the database

def _job(row) -> Job:
    return Job(row["id"], row["player_id"], row["scene_id"], row["state"], row["ends_at"],
               **json.loads(row["data"]))


def _data(job) -> str:
    return json.dumps({name: getattr(job, name) for name in
                       ("card", "seen", "found", "hints", "helpers", "steps", "chase", "hood", "early", "plans",
                        "offers", "todo", "lists", "story", "doors")},
                      ensure_ascii=False)


def touch(store, player_id, now):
    """A step was taken: the open job of this player lasts another week."""
    store.run("UPDATE jobs SET ends_at=? WHERE player_id=? AND state='open' AND ends_at>?",
              now + JOB_SECONDS, player_id, now)


def _save(store, job, won=False):
    store.run("UPDATE jobs SET state=?, ends_at=?, data=?, won=? WHERE id=?",
              job.state, job.ends_at, _data(job), won, job.id)


def current(store, player_id, now) -> Job | None:
    """The job this player is busy with. An old one is dropped on the way."""
    row = store.one("SELECT * FROM jobs WHERE player_id=? AND state IN ('open', 'chase')", player_id)
    if row and row["state"] == "open" and row["ends_at"] <= now:
        store.run("UPDATE jobs SET state='dropped' WHERE id=?", row["id"])
        return None
    return _job(row) if row else None


def _open(store, player_id, now, held=False) -> Job:
    """The job of a player who may work on it now. A plan that waits for the answer of somebody
    who holds the office stops everything else; only its own dice (`held`) go on."""
    check_free(store.player(player_id), now)
    job = current(store, player_id, now)
    if not job:
        raise Refused("no_job")
    if job.state == "chase":
        raise Refused("in_chase")
    if not held and offices.raid(store, job.id):
        raise Refused("in_raid")
    check_friend(store, job, now)
    return job


def check_friend(store, job, now):
    """A job for a friend in jail is over when the friend is out."""
    friend = job.card.get("frees")
    if friend and store.player(friend["id"])["jail_until"] <= now:
        raise Refused("friend_out")


def may_start(store, player_id, scene_id, now, friend=None):
    player = store.player(player_id)
    if player["banned"] or player["jail_until"] <= now:  # a prisoner may look at a card and make plans
        check_free(player, now)
    if current(store, player_id, now):
        raise Refused("job_open")
    scene = world.scene(store, scene_id)
    if not scene or scene["hidden"]:
        raise Refused("unknown_scene")
    if friend is not None:
        if friend == player_id:
            raise Refused("self_target")
        if store.player(friend)["jail_until"] <= now:
            raise Refused("not_jailed")
    elif store.one("SELECT 1 FROM jobs WHERE player_id=? AND scene_id=? AND won=1 AND ends_at>?",
                   player_id, scene_id, now - REST_SECONDS):
        raise Refused("won_recently")
    own = offices.mine(store, player_id, now)
    if own and own["scene_id"] == scene_id:
        raise Refused("own_office")


def start(store, player_id, scene_id, now, friend=None) -> Job:
    """Open the card of a scene. Looking is free: only steps cost energy. With a `friend`, a player
    in jail, it is the scene of the jail, and winning frees them."""
    may_start(store, player_id, scene_id, now, friend)
    hood = store.player(player_id)["neighborhood_id"]
    card = offices.card(store, scene_id, hood, now)
    if friend is not None:
        name = store.player(friend)["nickname"]
        for part in ("title", "line"):
            card[part] = card[part].replace(seeds.PRISONER, name)
        card["frees"] = {"id": friend, "name": name}
    seen = [i for i, obstacle in enumerate(card["obstacles"]) if not obstacle["hidden"]]
    job = Job(0, player_id, scene_id, "open", now + JOB_SECONDS, card, seen, hood=hood)
    job.id = store.run("INSERT INTO jobs(player_id, scene_id, state, ends_at, data, created_at)"
                       " VALUES(?,?,?,?,?,?)", player_id, scene_id, job.state, job.ends_at,
                       _data(job), now).lastrowid
    return job


def movable(job) -> bool:
    """Nothing was done in this job yet and nobody told anything about it, so it can still happen somewhere else."""
    told = job.found or job.hints or any(job.card["obstacles"][index]["hidden"] for index in job.seen)
    return job.state == "open" and not (job.card.get("frees") or job.steps or told or job.helpers)


def known(job) -> int:
    """How much this player knows about the job. It only grows, so an old button is known by it."""
    return len(job.seen) + len(job.found) + len(job.hints)


def relocate(store, player_id, hood_id, now) -> Job:
    """Take a new job to another neighborhood."""
    job = _open(store, player_id, now)
    if not movable(job):
        raise Refused("job_begun")
    if not store.neighborhood(hood_id):
        raise Refused("unknown_hood")
    job.card, job.hood = offices.card(store, job.scene_id, hood_id, now), hood_id
    job.seen = [i for i, obstacle in enumerate(job.card["obstacles"]) if not obstacle["hidden"]]
    _save(store, job)
    return job


def keep_plan(store, player_id, text, now) -> Job:
    """Keep a whole plan that the player sent too early; costs nothing."""
    job = _open(store, player_id, now)
    job.early, job.plans = text, job.plans + 1
    _save(store, job)
    return job


def early_plan(store, player_id, job_id, number, now) -> str:
    """The text behind a button, while its job is open and no newer plan has replaced it."""
    job = current(store, player_id, now)
    if not job or (job.id, job.state, job.plans) != (job_id, "open", number) or not job.early:
        raise Refused("old_plan")
    check_free(store.player(player_id), now)
    return job.early


def keep_moves(store, player_id, moves, now) -> Job:
    """Keep several moves of one text until the player says yes; costs nothing."""
    job = _open(store, player_id, now)
    job.todo, job.lists = moves, job.lists + 1
    _save(store, job)
    return job


def take_moves(store, player_id, job_id, number, now) -> list:
    """The moves behind a button, once."""
    job = _open(store, player_id, now)
    if (job.id, job.lists) != (job_id, number) or not job.todo:
        raise Refused("old_plan")
    moves, job.todo = job.todo, []
    _save(store, job)
    return moves


def open_door(store, player_id, job_id, index, secret, now) -> bool:
    """Add a way past this obstacle to this job alone. False when the job went on without it, has
    had its doors, or knows this way."""
    job = current(store, player_id, now)
    if not job or job.id != job_id or job.state != "open" or job.doors >= DOORS:
        return False
    solutions = job.card["obstacles"][index]["solutions"]
    if any(s["type"] == "secret" and world.key(s["text"]) == world.key(secret) for s in solutions):
        return False
    solutions.append({"type": "secret", "text": secret})
    job.found.append(f"s{index}.{len(solutions) - 1}")
    job.doors += 1
    _save(store, job)
    return True


def drop(store, player_id, now):
    job = current(store, player_id, now)
    if not job:
        raise Refused("no_job")
    if job.state == "chase":
        raise Refused("in_chase")
    if offices.raid(store, job.id):
        raise Refused("in_raid")
    store.run("UPDATE jobs SET state='dropped' WHERE id=?", job.id)


# ---- what the player has

def remember(store, job, thing_id, alias=None, line=None, place=None) -> str | None:
    """Keep what the player calls a thing, and the story to tell when they buy it. What is not
    given stays as it was; returns the name in use."""
    offer = job.offers.setdefault(str(thing_id), {})
    if alias:
        offer["alias"] = alias
    if line is not None:
        offer["line"] = line
    if place is not None:
        offer["place"] = place  # the obstacle that the player wants it for
    _save(store, job)
    return offer.get("alias")


def forget(store, player_id, thing_id, now):
    """Take a new thing out of the city again: nobody got it."""
    job = current(store, player_id, now)
    if job and job.offers.pop(str(thing_id), None):
        _save(store, job)
    store.run("DELETE FROM things WHERE id=?", thing_id)


def _alias(job, thing_id) -> dict:
    alias = job.offers.get(str(thing_id), {}).get("alias")
    return {"alias": alias} if alias else {}


def named(job, thing) -> dict:
    """A thing under the name that the player gave it in this job."""
    return dict(thing) | {"name": called(dict(thing) | _alias(job, thing["id"]))}


def called(thing) -> str:
    return thing.get("alias") or thing["name"]


def have(store, job) -> dict:
    """Everything that can solve something, by its reference."""
    things = {}
    for row in body.tools(store, job.player_id):
        things[f"t{row['id']}"] = {"type": "tool", "name": row["name"], **_alias(job, row["id"])}
    for row in body.skills(store, job.player_id):
        if row["level"]:
            things[f"t{row['id']}"] = {"type": "skill", "name": row["name"], "level": row["level"]}
    for thing_id in job.helpers:
        things[f"t{thing_id}"] = {"type": "helper", "name": world.thing(store, thing_id)["name"],
                                  **_alias(job, thing_id)}
    for ref in job.found:
        obstacle, solution = map(int, ref[1:].split("."))
        things[ref] = {"type": "secret",
                       "name": job.card["obstacles"][obstacle]["solutions"][solution]["text"]}
    return things


def _refs(job, index):
    """(reference, solution) for each way the scene lists for this obstacle."""
    for place, solution in enumerate(job.card["obstacles"][index]["solutions"]):
        secret = solution["type"] == "secret"
        yield (f"s{index}.{place}" if secret else f"t{solution['id']}"), solution


def is_listed(job, index, ref) -> bool:
    return index < len(job.card["obstacles"]) and ref in dict(_refs(job, index))


def _strong_enough(thing, level) -> bool:
    return thing["type"] != "skill" or thing["level"] >= level


def listed(store, job) -> dict:
    """The claims of a player who does not write a plan; tools come last, because they wear."""
    things, claims = have(store, job), {}
    order = ("secret", "skill", "helper", "tool")
    for index in range(len(job.card["obstacles"])):
        fitting = [(order.index(solution["type"]), ref) for ref, solution in _refs(job, index)
                   if ref in things and _strong_enough(things[ref], solution.get("level", 1))]
        if fitting:
            claims[index] = min(fitting)[1]
    return claims


# ---- preparing

def _try(store, job, percent, now, rng, dice) -> Step:
    """Pay for a step and roll for it. `dice` are the dice that Telegram rolled, if any."""
    body.spend_energy(store, job.player_id, STEP_COST, now)
    job.ends_at = now + JOB_SECONDS
    dice, need = dice or roll(rng), needed(percent)
    step = Step(won(dice, need), dice, need, jailed=dice == DISASTER)
    if step.jailed:
        _jail(store, job, "jail", now)
    job.steps += 1
    return step


def _jail(store, job, how, now):
    store.run("UPDATE players SET jail_until=? WHERE id=?", now + JAIL_SECONDS, job.player_id)
    officer.meet(store, job.player_id, how, job.card["title"], now)


def _secret(job, index):
    """A secret of this obstacle that the player does not know: (what, place, text)."""
    for ref, solution in _refs(job, index):
        if solution["type"] == "secret" and ref not in job.found:
            return "secret", ref, solution["text"]
    return None


def _hint(store, job, index, owned):
    """A thing that would solve this obstacle and that the player has not heard of."""
    for place, (ref, solution) in enumerate(_refs(job, index)):
        hint = f"{index}.{place}"
        if solution["type"] != "secret" and hint not in job.hints and ref not in owned:
            return "hint", hint, (world.thing(store, solution["id"])["name"],
                                  job.card["obstacles"][index]["name"])
    return None


def _learn(job, finding):
    """Add a finding to what the player knows."""
    what, place, _ = finding
    {"obstacle": job.seen, "secret": job.found, "hint": job.hints}[what].append(place)
    job.seen.sort()


def _as_lead(job, finding) -> Lead:
    what, place, text = finding
    if what == "hint":
        return Lead(what, *text)
    index = place if what == "obstacle" else int(place[1:].split(".")[0])
    return Lead(what, text, job.card["obstacles"][index]["name"])


def _door(store, job, marks) -> Lead | None:
    """What a lost plan gives away: about the first obstacle that broke it and still has something
    to tell. When none has, a secret of a solved one, because the tools of this plan are gone."""
    owned = have(store, job)
    broken = [i for i, mark in enumerate(marks) if mark.state != "solved"]
    solved = [i for i, mark in enumerate(marks) if mark.state == "solved"]
    finding = None
    for index in broken:
        finding = _secret(job, index)
        if not finding and not world.trained(job.card["obstacles"][index]):  # the card shows those
            finding = _hint(store, job, index, owned)
        if finding:
            break
    if not finding:
        finding = next(filter(None, (_secret(job, index) for index in reversed(solved))), None)
    if not finding:
        return None
    _learn(job, finding)
    return _as_lead(job, finding)


def overhear(store, player_id, now, sent=False) -> Lead:
    """What a scout would find next, without a scout; also for a player in jail. When the player `sent` somebody
    to find it, it is a step in the job, and not only talk."""
    job = current(store, player_id, now)
    if not job:
        raise Refused("no_job")
    if job.state == "chase":
        raise Refused("in_chase")
    finding = _to_find(store, job)
    if not finding:
        raise Refused("nothing_left")
    _learn(job, finding)
    job.steps += sent
    job.ends_at = now + JOB_SECONDS
    _save(store, job)
    return _as_lead(job, finding)


def _to_find(store, job, obstacle=None):
    """What a scout would find next: (what, its place in the job, the text). An obstacle that the
    player can already solve comes last."""
    obstacles = job.card["obstacles"]
    places = [obstacle] if obstacle in job.seen else job.seen
    for index in [] if obstacle in job.seen else range(len(obstacles)):
        if index not in job.seen:
            return "obstacle", index, obstacles[index]["name"]
    owned, solved = have(store, job), listed(store, job)
    for group in ([i for i in places if i not in solved], [i for i in places if i in solved]):
        for finding in (*(_secret(job, index) for index in group),
                        *(_hint(store, job, index, owned) for index in group)):
            if finding:
                return finding
    return _to_find(store, job) if obstacle in job.seen else None


def scout_odds(store, player_id, now, obstacle=None) -> Odds:
    """What a scout needs; refused, like the scout, when there is nothing left to find."""
    job = _open(store, player_id, now)
    if not _to_find(store, job, obstacle):
        raise Refused("nothing_left")
    about = job.card["obstacles"][obstacle]["name"] if obstacle in job.seen else ""
    return Odds(needed(SCOUT_CHANCE), move="scout", about=about)


def scout(store, player_id, now, rng, obstacle=None, dice=None) -> Step:
    job = _open(store, player_id, now)
    finding = _to_find(store, job, obstacle)
    if not finding:
        raise Refused("nothing_left")
    with store.tx():
        step = _try(store, job, SCOUT_CHANCE, now, rng, dice)
        if step.ok:
            step.what, _, step.text = finding
            _learn(job, finding)
        _save(store, job)
    return step


def _wanted(store, job, thing_id, types):
    thing = world.thing(store, thing_id)
    if not thing or thing["type"] not in types:
        raise Refused("unknown_thing")
    if f"t{thing_id}" in have(store, job):
        raise Refused("have_it")
    return thing


def buy(store, player_id, thing_id, now):
    """Buy a tool or hire a helper; returns the thing, under the player's name for it, with the
    `line` that the model told about it, once."""
    job = _open(store, player_id, now)
    thing = _wanted(store, job, thing_id, ("tool", "helper"))
    with store.tx():
        body.spend_energy(store, player_id, STEP_COST, now)
        body.spend_coins(store, player_id, world.COSTS[thing["cost"]])
        job.ends_at = now + JOB_SECONDS
        if thing["type"] == "tool":
            body.give_tool(store, player_id, thing_id)
        else:
            job.helpers.append(thing_id)
        job.steps += 1
        offer = job.offers.get(str(thing_id), {})
        bought = named(job, thing) | {"line": offer.pop("line", "")}
        _save(store, job)
    return bought


def grab_odds(store, player_id, thing_id, now) -> Odds:
    """What grabbing needs; refused, like the grab, when a known tool cannot be taken.
    `thing_id` is None for a thing that the city does not know yet."""
    job, about = _open(store, player_id, now), ""
    if thing_id is not None:
        about = named(job, _wanted(store, job, thing_id, ("tool",)))["name"]
    return Odds(needed(GRAB_CHANCE), move="get", about=about)


def grab(store, player_id, thing_id, now, rng, dice=None) -> Step:
    """Get a tool without paying."""
    job = _open(store, player_id, now)
    _wanted(store, job, thing_id, ("tool",))
    with store.tx():
        step = _try(store, job, GRAB_CHANCE, now, rng, dice)
        if step.ok:
            body.give_tool(store, player_id, thing_id)
        _save(store, job)
    return step


def shelf(store, job) -> list:
    """Tools and helpers for the known obstacles, between some that are of no use here. The same
    scene always shows a player the same ones: opening it again is free, and what changed each
    time would be the useless ones."""
    def place(thing_id):
        return random.Random(f"{job.player_id}:{job.scene_id}:{thing_id}").random()

    useful, all_used = set(), set()
    for index, obstacle in enumerate(job.card["obstacles"]):
        ids = {s["id"] for s in obstacle["solutions"] if s["type"] in ("tool", "helper")}
        all_used |= ids
        if index in job.seen:
            useful |= ids
    others = [row["id"] for row in store.all(
        "SELECT id FROM things WHERE type IN ('tool', 'helper') ORDER BY id") if row["id"] not in all_used]
    decoys = sorted(others, key=place)[:DECOYS]
    # another order than the one that picked the decoys, or they would all stand in front
    return [world.thing(store, thing_id) for thing_id in sorted(
        useful | set(decoys), key=lambda i: random.Random(f"{place(i)}").random())]


# ---- the big moment

def chance(halves, obstacles) -> int:
    """Percent, for this many solved half-obstacles, rounded down to five."""
    return (BASE_CHANCE + PREPARED * halves // (2 * obstacles)) // 5 * 5


def _marks(store, job, claims, idea) -> tuple:
    """How each obstacle goes, and the references that really helped."""
    things, names = have(store, job), [o["name"] for o in job.card["obstacles"]]
    marks = [Mark(name, "open") for name in names]
    used = set()

    def settle(index, ref, level):
        if _strong_enough(things[ref], level):
            marks[index] = Mark(names[index], "solved", called(things[ref]))
            used.add(ref)
        else:
            marks[index] = Mark(names[index], "weak", called(things[ref]))

    claims = {i: ref for i, ref in claims.items() if ref in things and 0 <= i < len(names)}
    loose = []
    for index, ref in claims.items():
        solution = dict(_refs(job, index)).get(ref)
        if solution:
            settle(index, ref, solution.get("level", 1))
        else:
            loose.append((index, ref))
    for index, ref in loose:  # not in the scene, but the referee finds that it would work, once
        obstacle = job.card["obstacles"][index]
        if ref in used or ref in {f"t{thing_id}" for thing_id in obstacle.get("closed", ())}:
            continue
        if not world.trained(obstacle):
            settle(index, ref, UNLISTED_SKILL)
        elif things[ref]["type"] == "skill":  # only another skill, as good as the listed ones
            settle(index, ref, min(s["level"] for s in obstacle["solutions"]))
    if (idea is not None and 0 <= idea < len(names) and marks[idea].state != "solved"
            and not world.trained(job.card["obstacles"][idea])):
        marks[idea] = Mark(names[idea], "idea")
    return marks, used


def _ways(store, job, claims, marks) -> list:
    """How the solved obstacles were solved, for the neighborhood to remember."""
    ways, obstacles = [], job.card["obstacles"]
    for index, ref in claims.items():
        if index >= len(marks) or marks[index].state != "solved":
            continue
        if ref[0] == "s":  # a secret belongs to the obstacle where it was found
            index, place = map(int, ref[1:].split("."))
            solution = dict(obstacles[index]["solutions"][place])
            who = job.card.get("who") or {}
            if who.get("was"):  # the neighborhood knows its secrets under the name of the character
                solution["text"] = solution["text"].replace(who["name"], who["was"])
        else:
            thing = world.thing(store, int(ref[1:]))
            solution = {"type": thing["type"], "id": thing["id"]}
        ways.append(places.way(index, obstacles[index], solution))
    return [used for used in ways if used]


def best_idea(store, job, claims, ideas):
    """The first clever thought that helps: only one counts, and a solved obstacle needs none."""
    for idea in ideas:
        marks = _marks(store, job, claims, idea)[0]
        if idea < len(marks) and marks[idea].state == "idea":
            return idea
    return None


def _weigh(store, job, claims, idea, guard=0):
    """The marks, the references that helped, the solved halves and the odds of a plan. `guard` is
    what the holder of the office takes off."""
    marks, used = _marks(store, job, claims, idea)
    halves = sum({"solved": 2, "idea": 1}.get(mark.state, 0) for mark in marks)
    return marks, used, halves, Odds(needed(max(BASE_CHANCE, chance(halves, len(marks)) - guard)), marks)


def plan_odds(store, player_id, claims, idea, now, guard=None) -> Odds:
    """How a plan stands before the dice: shown to the player while they roll. `guard` is None for
    a plan that did not wait for an answer."""
    return _weigh(store, _open(store, player_id, now, guard is not None), claims, idea, guard or 0)[3]


def hold(store, player_id, held, plan, now) -> Job:
    """Pay for the plan, and keep it until the holder of the office has answered."""
    job = _open(store, player_id, now)
    with store.tx():
        body.spend_energy(store, player_id, GO_COST, now)
        job.ends_at = now + JOB_SECONDS
        _save(store, job)
        offices.begin_raid(store, job, held, plan, now)
    return job


def release(store, raid):
    """A held plan cannot be carried out: give its energy back, once."""
    with store.tx():
        if not offices.raid(store, raid["job_id"]):
            return
        store.run("UPDATE players SET energy=MIN(?, energy+?) WHERE id=?", ENERGY_MAX, GO_COST, raid["player_id"])
        offices.end_raid(store, raid["job_id"])


def go(store, player_id, claims, idea, endings, layer, now, rng, dice=None, near="",
       written=False, guard=None) -> Result:
    """Carry out the plan. `claims` says which reference is used for which obstacle, and `idea`
    is an obstacle that a clever thought alone may half solve. `dice` are the dice that
    Telegram rolled; without them the game rolls. `near` is the story of a full plan that
    misses by one: it is not lost, the police notice and the chase decides. A plan that the player
    wrote (`written`) pays more when it wins. With a `guard` the plan was held, and is paid."""
    job = _open(store, player_id, now, guard is not None)
    obstacles = job.card["obstacles"]
    marks, used, halves, odds = _weigh(store, job, claims, idea, guard or 0)
    job.early = None  # its button was for this moment
    job.steps += 1
    with store.tx():
        if guard is None:
            body.spend_energy(store, player_id, GO_COST, now)
        else:
            offices.end_raid(store, job.id)
        rolled = dice or roll(rng)
        result = Result(odds.chance, odds.need, rolled, won(rolled, odds.need), endings[0], layer, marks)
        if (not result.success and rolled != DISASTER and sum(rolled) == odds.need - 1
                and all(mark.state == "solved" for mark in marks)):
            result.success, result.near, result.story = True, True, near
        things = {int(ref[1:]) for ref in used if ref[0] == "t"}
        ride = (any(row["vehicle"] for row in body.tools(store, player_id))
                or any(o["getaway"] and mark.state == "solved" for o, mark in zip(obstacles, marks)))
        body.use_tools(store, player_id, things, lost=not result.success)
        job.seen = list(range(len(obstacles)))
        if not result.success:
            result.story = endings[1]
            job.helpers = [h for h in job.helpers if h not in things]
            for thing_id in things:  # the next locksmith is somebody else
                job.offers.pop(str(thing_id), None)
            if rolled == DISASTER or rng.randrange(100) < JAIL_CHANCE:
                result.penalty = "jail"
                _jail(store, job, "jail", now)
            result.door = _door(store, job, marks)
            job.story = result.story
            _save(store, job)
            _record(store, job, result, now)
            return result
        result.reward = world.reward(job.card)
        if result.reward and rolled == LEGEND and halves >= len(obstacles):
            result.reward *= 2
            result.doubled = True
        if written:
            result.bonus = result.reward * WRITTEN_BONUS // 100
            result.reward += result.bonus
        if not result.near and all(mark.state == "solved" for mark in marks):
            _pay(store, job, result, now, _ways(store, job, claims, marks))
        else:
            result.chase = True
            job.state, job.ends_at = "chase", now + CHASE_SECONDS
            job.chase = {"reward": result.reward, "bonus": result.bonus, "ride": ride, "story": result.story,
                         "ways": _ways(store, job, claims, marks)}
            _save(store, job)
    return result


def _record(store, job, result, now):
    result.action_id = store.run(
        "INSERT INTO actions(player_id, kind, success, delta, story, layer, created_at)"
        " VALUES(?,?,?,?,?,?,?)", job.player_id, job.card["kind"], result.success, result.delta,
        result.story, result.layer, now).lastrowid


def _pay(store, job, result, now, ways):
    """The end of a won job. The neighborhood closes the `ways` that were used."""
    player = store.player(job.player_id)
    result.links = chain_step(store, player["neighborhood_id"], now)
    result.delta = result.reward + result.reward * chain_bonus(result.links) // 100
    if result.caught:
        result.delta //= 2
    store.run("UPDATE players SET coins=coins+?, thefts=thefts+? WHERE id=?",
              result.delta, int(job.card["kind"] == "theft"), job.player_id)
    friend = job.card.get("frees")
    if friend:
        free = store.run("UPDATE players SET jail_until=0 WHERE id=? AND jail_until>?", friend["id"], now).rowcount
        result.freed = friend | {"free": bool(free)}
    job.state, job.ends_at = "done", now
    _save(store, job, won=True)
    _record(store, job, result, now)
    hood = job.hood or player["neighborhood_id"]
    result.ousted = offices.robbed(store, job.scene_id, hood, job.player_id, ways, now)
    result.change = places.harden(store, job.scene_id, hood, ways, now)
    if job.card["kind"] == "theft" and not friend and not result.caught:
        result.case = whodunit.open_case(store, job.player_id, result.action_id, hood, job.card["title"],
                                         result.delta, ways, now)


# ---- the chase

def _chased(store, job_id):
    row = store.one("SELECT * FROM jobs WHERE id=? AND state='chase'", job_id)
    if not row:
        raise Refused("no_job")
    return _job(row)


def flight_odds(store, job_id, idea, now) -> Odds:
    """What getting away needs: breath, a ride and a good idea help, and an angry officer does not."""
    job = _chased(store, job_id)
    breath = body.level(store, job.player_id, world.find_thing(store, "skill", "نفس")["id"])
    return Odds(needed(min(RUN_MAX, RUN_CHANCE + RUN_BREATH * breath + RUN_RIDE * job.chase["ride"]
                           + RUN_IDEA * bool(idea)) - officer.WARY * officer.about(store, job.player_id, now)["heat"]))


def flee(store, job_id, idea, endings, layer, now, rng, dice=None) -> Result:
    """Get away with the loot, or lose half of it and go to jail."""
    job, odds = _chased(store, job_id), flight_odds(store, job_id, idea, now)
    with store.tx():
        rolled = dice or roll(rng)
        result = Result(odds.chance, odds.need, rolled, True, "", layer, reward=job.chase["reward"],
                        caught=not won(rolled, odds.need), bonus=job.chase.get("bonus", 0))
        result.before = job.chase["story"]  # the player has read it
        result.story = f"{result.before}\n{endings[result.caught]}"
        if result.caught:
            result.penalty = "jail"
            _jail(store, job, "caught", now)
        else:
            officer.meet(store, job.player_id, "away", job.card["title"], now)
        _pay(store, job, result, now, job.chase.get("ways", []))
    return result


def overdue(store, now) -> list:
    """Chases whose time is over."""
    return store.all("SELECT id, player_id FROM jobs WHERE state='chase' AND ends_at<=? ORDER BY ends_at, id", now)
