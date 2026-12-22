"""Free text in an operation: a goal, a step, the final plan or an escape.

The model reads the text, and then the same rules apply as for a button. Energy is taken
together with the result, so a crash, a restart or a missing model costs the player nothing.
"""

from contextlib import contextmanager
from dataclasses import dataclass

from hergomesh import judge
from hergomesh.game import body, operations, world
from hergomesh.game.errors import Refused, check_free
from hergomesh.game.rules import clean_text

DAY = 86400
PLAN_LIMIT = 500  # characters
NEW_SCENES = 3  # for one player in a day
FREE_CHATS = 5
TEXT_SECONDS = 60  # the free service takes from 10 to 50 seconds for the same text
GOAL_SECONDS = 70  # a whole new scene is a long answer


@dataclass
class Reply:
    status: str  # started, stepped, early, long_plan, done, chat, rejected or no_model
    text: str = ""
    job: object = None
    new: bool = False  # this scene is new in the city
    move: str = ""
    thing: object = None
    step: object = None
    training: object = None
    result: object = None


@contextmanager
def busy(store, player_id):
    """One thing at a time for each player."""
    if player_id in store.busy:
        raise Refused("busy")
    store.busy.add(player_id)
    try:
        yield
    finally:
        store.busy.discard(player_id)


def _clean(text, limit=300):
    text = clean_text(text, limit)
    if not text:
        raise Refused("empty")
    return text


def _need_energy(store, player_id, cost, now):
    if store.energy(player_id, now) < cost:
        raise Refused("no_energy")


def _rejected(store, player_id, cost, now) -> Reply:
    check_free(store.player(player_id), now)
    store.energy(player_id, now)
    store.run("UPDATE players SET energy=MAX(0, energy-?) WHERE id=?", cost, player_id)
    return Reply("rejected")


def _chat(store, player_id, text, now) -> Reply:
    """Small talk is free a few times a day, because every answer uses the model."""
    day = int(now // DAY)
    store.run("INSERT INTO chats(player_id, day, count) VALUES(?,?,1) ON CONFLICT(player_id)"
              " DO UPDATE SET count=CASE WHEN day=excluded.day THEN count+1 ELSE 1 END, day=excluded.day",
              player_id, day)
    if store.one("SELECT count FROM chats WHERE player_id=?", player_id)["count"] > FREE_CHATS:
        store.energy(player_id, now)
        store.run("UPDATE players SET energy=MAX(0, energy-1) WHERE id=?", player_id)
    return Reply("chat", text)


async def goal(store, referee, player_id, text, clock, rng) -> Reply:
    """Open the scene that the player has in mind, or add it to the city."""
    now, text = clock(), _clean(text)
    player = store.player(player_id)
    check_free(player, now)
    if operations.current(store, player_id, now):
        raise Refused("job_open")
    _need_energy(store, player_id, operations.STEP_COST, now)
    scenes = world.matching(store, text)
    facts = {
        "player": player["nickname"], "goal": text,
        "city": [{"id": row["id"], "title": row["title"]} for row in scenes],
        "examples": [world.as_draft(store, world.card(store, row["id"])) for row in scenes[:2]],
        "things": world.names(store, text)}
    with busy(store, player_id):
        answer = await referee.ask(judge.GOAL_PROMPT, facts,
                                   judge.parse_goal(store, {row["id"] for row in scenes}),
                                   max_tokens=1600, timeout=GOAL_SECONDS, task="خوندن هدف")
    now = clock()
    if not answer:
        return Reply("no_model")
    data = answer[0]
    if not data["allowed"]:
        return _rejected(store, player_id, operations.STEP_COST, now)
    if "reply" in data:
        return _chat(store, player_id, data["reply"], now)
    if "card" in data:  # the model may have missed that this scene exists
        same = store.one("SELECT id FROM scenes WHERE key=? AND hidden=0", world.key(data["card"]["title"]))
        if same:
            data = {"scene": same["id"]}
    if "scene" in data:
        return Reply("started", job=operations.start(store, player_id, data["scene"], now))
    if store.one("SELECT COUNT(*) FROM scenes WHERE player_id=? AND created_at>?",
                 player_id, now - DAY)[0] >= NEW_SCENES:
        raise Refused("scene_limit")
    with store.tx():
        scene_id = world.add_scene(store, data["card"], player_id, now)
        return Reply("started", job=operations.start(store, player_id, scene_id, now), new=True)


def _offer(store, job, wanted) -> Reply:
    """A thing to buy by text is only shown with its price; the player buys it with a button."""
    known = world.find_thing(store, wanted["type"], wanted["name"])
    if known and f"t{known['id']}" in operations.have(store, job):
        raise Refused("have_it")
    if store.player(job.player_id)["coins"] < world.COSTS[known["cost"] if known else wanted["cost"]]:
        raise Refused("no_coins")  # and a new thing that no one can buy stays out of the city
    thing_id = known["id"] if known else world.add_thing(store, *wanted.values())
    return Reply("offer", move="buy", thing=world.thing(store, thing_id))


def _working(store, player_id, now):
    """The open job of a player who may go on with it."""
    check_free(store.player(player_id), now)
    job = operations.current(store, player_id, now)
    if not job:
        raise Refused("no_job")
    if job.state == "chase":
        raise Refused("in_chase")
    return job


def _has(store, job) -> list:
    return [{"ref": ref, **thing} for ref, thing in operations.have(store, job).items()]


async def throw_dice(store, player_id, throw, odds):
    """The dice that Telegram rolled, or None: then the game rolls. The player waits meanwhile."""
    if not throw:
        return None
    with busy(store, player_id):
        return await throw(odds)


async def step(store, referee, player_id, text, clock, rng, throw=None) -> Reply:
    """Prepare: scout, buy, get or train. `throw` is given the odds of a step that needs luck
    and rolls the dice in Telegram."""
    now, text = clock(), _clean(text, PLAN_LIMIT + 1)  # a whole plan may come as a step
    job = _working(store, player_id, now)
    _need_energy(store, player_id, operations.STEP_COST, now)
    facts = {
        "player": store.player(player_id)["nickname"], "step": text[:PLAN_LIMIT],
        "scene": {"title": job.card["title"], "line": job.card["line"]},
        "obstacles": [{"n": i + 1, "name": job.card["obstacles"][i]["name"]} for i in job.seen],
        "have": [thing["name"] for thing in _has(store, job)], "things": world.names(store, text),
        "market": [thing["name"] for thing in operations.shelf(store, job)]}
    with busy(store, player_id):
        answer = await referee.ask(judge.STEP_PROMPT, facts, judge.parse_step(job.seen), timeout=TEXT_SECONDS,
                                   task="خوندن قدم")
    now = clock()
    if not answer:
        return Reply("no_model")
    data = answer[0]
    if not data["allowed"]:
        return _rejected(store, player_id, operations.STEP_COST, now)
    if data["plan"]:
        if len(text) > PLAN_LIMIT:
            return Reply("long_plan")
        if _working(store, player_id, now).id != job.id:  # dropped and replaced by a button meanwhile
            raise Refused("old_plan")
        return Reply("early", job=operations.keep_plan(store, player_id, text, now))
    if data["move"] == "none":
        return _chat(store, player_id, data["reply"], now)
    if data["move"] == "buy":
        return _offer(store, job, data["thing"])
    reply = Reply("stepped", data["success_text"], move=data["move"])
    dice = None
    if reply.move == "scout":
        dice = await throw_dice(store, player_id, throw, operations.scout_odds(store, player_id, now, data["obstacle"]))
    elif reply.move == "get":
        known = data["thing"] and world.find_thing(store, data["thing"]["type"], data["thing"]["name"])
        odds = operations.grab_odds(store, player_id, known["id"] if known else None, now)
        dice = await throw_dice(store, player_id, throw, odds)
    now = clock()
    with store.tx():  # a new thing stays in the city only if the step went through
        if data["thing"]:
            thing_id = world.add_thing(store, *data["thing"].values())
            reply.thing = world.thing(store, thing_id)
        if reply.move == "scout":
            reply.step = operations.scout(store, player_id, now, rng, data["obstacle"], dice)
        elif reply.move == "get":
            reply.step = operations.grab(store, player_id, thing_id, now, rng, dice)
        elif reply.move == "buy":
            operations.buy(store, player_id, thing_id, now)
        else:
            reply.training = body.train(store, player_id, thing_id, now)
            operations.touch(store, player_id, now)
    if reply.step and not reply.step.ok:
        reply.text = data["fail_text"]
    return reply


async def _go(store, player_id, claims, idea, endings, layer, clock, rng, throw, written):
    """Show the odds, roll and carry out the plan."""
    odds = operations.plan_odds(store, player_id, claims, idea, clock())
    dice = await throw_dice(store, player_id, throw, odds)
    near = judge.near_ending(store.player(player_id)["nickname"])
    return operations.go(store, player_id, claims, idea, endings, layer, clock(), rng, dice, near, written)


async def by_hand(store, player_id, clock, rng, throw=None, written=False):
    """Go without the model: every listed solution that the player has is used. `written` says
    that the player did write a plan, which the model did not read."""
    job = _working(store, player_id, clock())
    return await _go(store, player_id, operations.listed(store, job), None,
                     judge.ready_endings(store.player(player_id)["nickname"]), 3, clock, rng, throw, written)


def _claims(store, job, uses) -> dict:
    """One thing for each obstacle; what the scene lists goes before what the model only found fit."""
    claims = {}
    for index, ref in uses:
        if index not in claims or operations.is_listed(job, index, ref):
            claims[index] = ref
    return claims


async def final(store, referee, player_id, text, clock, rng, throw=None) -> Reply:
    """The big moment, as the player wrote it."""
    now, text = clock(), _clean(text, PLAN_LIMIT)
    job = _working(store, player_id, now)
    _need_energy(store, player_id, operations.GO_COST, now)
    facts = {
        "player": store.player(player_id)["nickname"], "plan": text,
        "scene": {"title": job.card["title"], "line": job.card["line"], "who": job.card.get("who")},
        "obstacles": [{"n": i + 1, "name": o["name"]} for i, o in enumerate(job.card["obstacles"])],
        "have": _has(store, job)}
    with busy(store, player_id):
        answer = await referee.ask(judge.FINAL_PROMPT, facts, judge.parse_final(text), timeout=TEXT_SECONDS,
                                   task="داوری نقشه‌ی آخر")
    now = clock()
    if not answer:
        # Do not silently judge a written plan with the button-only fallback. The player
        # must get another chance to have this exact kind of plan read by the referee.
        return Reply("no_model")
    data, layer = answer
    if not data["allowed"]:
        return _rejected(store, player_id, operations.GO_COST, now)
    job = _working(store, player_id, now)
    claims = _claims(store, job, data["uses"])
    return Reply("done", result=await _go(
        store, player_id, claims, operations.best_idea(store, job, claims, data["ideas"]),
        (data["success_text"], data["fail_text"]), layer, clock, rng, throw, written=True))


async def _flee(store, job, idea, endings, layer, clock, rng, throw):
    dice = await throw_dice(store, job.player_id, throw, operations.flight_odds(store, job.id, idea))
    return operations.flee(store, job.id, idea, endings, layer, clock(), rng, dice)


async def run(store, job, clock, rng, throw=None):
    """Flee without a word."""
    return await _flee(store, job, False, judge.ready_chase(store.player(job.player_id)["nickname"]),
                       3, clock, rng, throw)


async def escape(store, referee, player_id, text, clock, rng, throw=None) -> Reply:
    """Get away from the police, as the player wrote it."""
    text = _clean(text)
    job = operations.current(store, player_id, clock())
    if not job or job.state != "chase":
        raise Refused("no_job")
    facts = {"player": store.player(player_id)["nickname"], "story": job.chase["story"], "escape": text}
    with busy(store, player_id):
        answer = await referee.ask(judge.CHASE_PROMPT, facts, judge.parse_chase, timeout=TEXT_SECONDS,
                                   task="داوری فرار")
    if not answer:
        return Reply("done", result=await run(store, job, clock, rng, throw))
    data, layer = answer
    if not data["allowed"]:
        return Reply("rejected")
    return Reply("done", result=await _flee(
        store, job, data["idea"], (data["success_text"], data["fail_text"]), layer, clock, rng, throw))
