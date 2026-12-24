"""Free-text plans, bounties, bail and escape."""

from dataclasses import dataclass, replace

from hergomesh.game import officer
from hergomesh.game.city import chain_step
from hergomesh.game.errors import Refused, check_free
from hergomesh.game.rules import (BAIL_COST, BOUNTY_FEE, BOUNTY_MIN, DISASTER, ENERGY_MAX,
                                  ESCAPE_NEED, ESCAPE_PENALTY, FIRST_WIN_MAX, HOSPITAL_SECONDS, JAIL_CHANCE, JAIL_SECONDS,
                                  CITY_PAY, LEGEND, ODDS, PLAN_COST, ROB_DIFFICULTY, TARGET_SHARE, Odds, chain_bonus, clean_text,
                                  needed, roll, won)
from hergomesh.referee import ready_made

DAY = 86400
ATTACKS = 3  # that one player suffers in a day


@dataclass
class Outcome:
    status: str  # done, rejected by the referee, or interrupted (jailed or banned meanwhile)
    success: bool = False
    story: str = ""
    delta: int = 0
    action_id: int | None = None
    target_id: int | None = None
    penalty: str | None = None  # jail or hospital
    layer: int = 0
    links: int = 0
    bounty: int = 0
    difficulty: int = 0
    roll: tuple = ()  # two dice
    need: int = 0
    beginner: bool = False  # the roll lost, and the player won because it was their first plan


def find_target(store, player, text, target_id, now):
    """The chosen player or the one named after '#', if any, and whether they may be targeted."""
    if target_id is not None:
        target = store.player(target_id)
    elif "#" in text:
        target = store.nick_prefix(text.split("#", 1)[1].lstrip())
    else:
        return None
    if not target or target["banned"]:
        raise Refused("unknown_target")
    if target["id"] == player["id"]:
        raise Refused("self_target")
    if target["protected_until"] > now:
        raise Refused("target_protected")
    if store.one("SELECT 1 FROM actions WHERE player_id=? AND target_id=? AND created_at>?",
                 player["id"], target["id"], now - DAY) or store.one(
            "SELECT 1 FROM fights WHERE attacker_id=? AND target_id=? AND state IN ('wait', 'ready', 'rolling')",
            player["id"], target["id"]):
        raise Refused("target_repeat")
    if store.one("SELECT COUNT(*) FROM actions WHERE target_id=? AND created_at>?", target["id"], now - DAY)[0] >= ATTACKS:
        raise Refused("target_full")
    return target


def _close_open(store, player_id, refund):
    store.run("DELETE FROM open_plans WHERE player_id=?", player_id)
    if refund:
        store.run("UPDATE players SET energy=MIN(?, energy+?) WHERE id=?",
                  ENERGY_MAX, PLAN_COST, player_id)


def refund_open(store) -> list:
    """After a restart: give back the energy of plans that never got an answer.

    Returns the Telegram id and the waiting message of each one.
    """
    rows = store.all("SELECT player_id, tg_id, message_id FROM open_plans"
                     " JOIN players ON players.id=player_id")
    with store.tx():
        for row in rows:
            _close_open(store, row["player_id"], refund=True)
    return [(row["tg_id"], row["message_id"]) for row in rows]


async def submit_plan(store, referee, player_id, text, clock, rng, message_id=None,
                      difficulty=None, target_id=None, throw=None) -> Outcome:
    """Judge a plan and play it. A plan that the game wrote itself comes with its difficulty,
    and the referee only tells its story. `throw` is given the odds and rolls the dice in
    Telegram; without it the game rolls."""
    now = clock()
    if player_id in store.busy:
        raise Refused("busy")
    player = store.player(player_id)
    check_free(player, now)
    text = clean_text(text)
    if not text:
        raise Refused("empty")
    target = find_target(store, player, text, target_id, now)
    if store.energy(player_id, now) < PLAN_COST:
        raise Refused("no_energy")

    with store.tx():
        store.run("UPDATE players SET energy=energy-? WHERE id=?", PLAN_COST, player_id)
        store.run("INSERT OR REPLACE INTO open_plans(player_id, message_id) VALUES(?,?)",
                  player_id, message_id)
        if target:
            store.run("UPDATE players SET protected_until=0 WHERE id=?", player_id)
    store.busy.add(player_id)
    try:
        verdict = await referee.judge(text, player["nickname"],
                                      target["nickname"] if target else None)
        if difficulty:
            if not verdict.allowed:
                verdict = ready_made(player["nickname"])
            verdict = replace(verdict, difficulty=difficulty)
        dice = None
        if throw and verdict.allowed and _free(store.player(player_id), clock()):
            dice = await throw(Odds(needed(ODDS[verdict.difficulty][0]), level=verdict.difficulty))
        with store.tx():
            _close_open(store, player_id, refund=False)
            return _apply(store, player_id, target["id"] if target else None,
                          verdict, clock(), rng, dice)
    except Exception:  # when the bot stops instead, refund_open does this at the next start
        with store.tx():
            _close_open(store, player_id, refund=True)
        raise
    finally:
        store.busy.discard(player_id)


def _free(player, now) -> bool:
    try:
        check_free(player, now)
    except Refused:
        return False
    return True


def _apply(store, player_id, target_id, verdict, now, rng, dice=None):
    """Decide the result of a judged plan and change the numbers."""
    player = store.player(player_id)
    try:
        check_free(player, now)
    except Refused:
        store.run("UPDATE players SET energy=MIN(?, energy+?) WHERE id=?",
                  ENERGY_MAX, PLAN_COST, player_id)
        return Outcome("interrupted")
    if not verdict.allowed:
        return Outcome("rejected", layer=verdict.layer)

    chance, reward = ODDS[verdict.difficulty]
    if not target_id:
        reward = CITY_PAY[verdict.difficulty]
    need, rolled = needed(chance), dice or roll(rng)
    outcome = Outcome("done", success=won(rolled, need), layer=verdict.layer, target_id=target_id,
                      difficulty=verdict.difficulty, roll=rolled, need=need)
    if rolled == LEGEND and not target_id:
        reward *= 2
    if not outcome.success and not target_id and _is_first_plan(store, player_id):
        outcome.success = outcome.beginner = True
        reward = min(reward, FIRST_WIN_MAX)
    if outcome.success:
        outcome.story = verdict.success_text
        pay(store, outcome, player, target_id, reward, verdict.kind, now)
    else:
        outcome.story = verdict.fail_text
        punish(store, outcome, player_id, verdict.kind, now, rng)

    cursor = store.run(
        "INSERT INTO actions(player_id, target_id, kind, success, delta, story, layer, created_at)"
        " VALUES(?,?,?,?,?,?,?,?)",
        player_id, target_id, verdict.kind, outcome.success, outcome.delta, outcome.story,
        verdict.layer, now)
    outcome.action_id = cursor.lastrowid
    return outcome


def _is_first_plan(store, player_id) -> bool:
    """The first job for the city. Robbing a player has no beginner's luck, and does not use it up."""
    return not store.one("SELECT 1 FROM actions WHERE player_id=? AND kind!='heist' AND target_id IS NULL", player_id)


def pay(store, outcome, player, target_id, reward, kind, now):
    outcome.links = chain_step(store, player["neighborhood_id"], now)
    if target_id:
        # Coins move from the target; a bonus never raises this share.
        outcome.delta = min(reward, int(store.player(target_id)["coins"] * TARGET_SHARE))
        store.run("UPDATE players SET coins=coins-? WHERE id=?", outcome.delta, target_id)
        outcome.bounty = store.one(
            "SELECT COALESCE(SUM(amount), 0) FROM bounties WHERE target_id=? AND claimed_by IS NULL",
            target_id)[0]
        store.run("UPDATE bounties SET claimed_by=? WHERE target_id=? AND claimed_by IS NULL",
                  player["id"], target_id)
    else:
        outcome.delta = reward + reward * chain_bonus(outcome.links) // 100
    store.run("UPDATE players SET coins=coins+?, thefts=thefts+? WHERE id=?",
              outcome.delta + outcome.bounty, int(kind == "theft"), player["id"])


def punish(store, outcome, player_id, kind, now, rng):
    if kind == "attack":
        outcome.penalty = "hospital"
        store.run("UPDATE players SET hospital_until=? WHERE id=?",
                  now + HOSPITAL_SECONDS, player_id)
    elif outcome.roll == DISASTER or rng.randrange(100) < JAIL_CHANCE:
        outcome.penalty = "jail"
        store.run("UPDATE players SET jail_until=? WHERE id=?", now + JAIL_SECONDS, player_id)
        officer.meet(store, player_id, "jail", "", now)


def _known(store, nickname):
    target = store.player_by_nick(nickname)
    if not target or target["banned"]:
        raise Refused("unknown_target")
    return target


def place_bounty(store, placer_id, nickname, amount, now) -> int:
    """Put coins on a player's head; returns what the winner will get."""
    target = _known(store, nickname)
    if target["id"] == placer_id:
        raise Refused("self_target")
    if amount < BOUNTY_MIN:
        raise Refused("too_small")
    if store.player(placer_id)["coins"] < amount:
        raise Refused("no_coins")
    value = amount - int(amount * BOUNTY_FEE)
    with store.tx():
        store.run("UPDATE players SET coins=coins-? WHERE id=?", amount, placer_id)
        store.run("INSERT INTO bounties(placer_id, target_id, amount, created_at) VALUES(?,?,?,?)",
                  placer_id, target["id"], value, now)
    return value


def bail(store, payer_id, nickname, now):
    """Pay to free another player from jail; the coins leave the game."""
    target = _known(store, nickname)
    if target["id"] == payer_id:
        raise Refused("self_target")
    if target["jail_until"] <= now:
        raise Refused("not_jailed")
    if store.player(payer_id)["coins"] < BAIL_COST:
        raise Refused("no_coins")
    with store.tx():
        store.run("UPDATE players SET coins=coins-? WHERE id=?", BAIL_COST, payer_id)
        store.run("UPDATE players SET jail_until=0 WHERE id=?", target["id"])


def may_escape(store, player_id, now) -> bool:
    """One try for each time in jail. A new sentence ends at another moment, so it counts anew."""
    until = store.player(player_id)["jail_until"]
    return until > now and not store.one(
        "SELECT 1 FROM escapes WHERE player_id=? AND jail_until=?", player_id, until)


def check_escape(store, player_id, now):
    """Refuse an escape that cannot be tried, before any die is rolled."""
    player = store.player(player_id)
    if player["banned"]:
        raise Refused("banned")
    if player["jail_until"] <= now:
        raise Refused("free")
    if not may_escape(store, player_id, now):
        raise Refused("escape_used")
    return player


def escape(store, player_id, now, rng, dice=None) -> tuple:
    """Roll for freedom: the dice, the total to beat, and whether the player is out."""
    player = check_escape(store, player_id, now)
    rolled = dice or roll(rng)
    free = won(rolled, ESCAPE_NEED)
    until = 0 if free else player["jail_until"] + ESCAPE_PENALTY
    with store.tx():
        store.run("UPDATE players SET jail_until=? WHERE id=?", until, player_id)
        if free:
            officer.meet(store, player_id, "out", "", now)
        else:
            store.run("INSERT OR REPLACE INTO escapes(player_id, jail_until) VALUES(?,?)",
                      player_id, until)
            store.run("UPDATE cells SET jail_until=? WHERE player_id=? AND jail_until=?",
                      until, player_id, player["jail_until"])  # still the same stay
    return rolled, ESCAPE_NEED, free
