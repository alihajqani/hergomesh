"""The group heist: join, secretly choose loyal or betray, then share the loot."""

from dataclasses import dataclass, field

from hergomesh.game.city import chain_step
from hergomesh.game.errors import Refused, check_free
from hergomesh.game.rules import (CHOICE_SECONDS, EVENT_COST, ENERGY_MAX, HEIST_MIN, JAIL_CHANCE,
                                  BY_HAND, JAIL_SECONDS, JOIN_SECONDS, LINEUP, ROLES, VOTE_SECONDS,
                                  Odds, chain_bonus, heist_chance, heist_loot, needed, roll, won)


UNSEEN_WAIT = 60


@dataclass
class HeistOutcome:
    success: bool
    members: list
    loot: int
    traitors: list = field(default_factory=list)
    shares: dict = field(default_factory=dict)  # player id -> coins
    jailed: list = field(default_factory=list)
    trial_id: int | None = None
    links: int = 0
    roll: tuple = ()  # two dice
    need: int = 0


def wait(store, neighborhood_id, now, by_hand=False):
    """Seconds until a heist may open: 0 is now. "off" or "open" when time is not the reason."""
    hood = store.neighborhood(neighborhood_id)
    if not hood or hood["chat_id"] is None or not hood["events_on"]:
        return "off"
    if store.one("SELECT 1 FROM events WHERE kind='heist' AND neighborhood_id=? AND state!='done'",
                 neighborhood_id):
        return "open"
    gap = hood["event_gap"] / BY_HAND if by_hand else hood["event_gap"]
    return max(0, hood["last_event_at"] + gap - now)


def open_heist(store, neighborhood_id, now, by_hand=False):
    """A new heist, or None when the neighborhood should not get one now."""
    if wait(store, neighborhood_id, now, by_hand) != 0:
        return None
    with store.tx():
        store.run("UPDATE neighborhoods SET last_event_at=? WHERE id=?", now, neighborhood_id)
        return store.new_event("heist", neighborhood_id, "join", now + JOIN_SECONDS, now)


def unseen(store, event_id, now):
    """The heist did not reach its group: drop it, and let the group try again in a minute."""
    with store.tx():
        store.run("UPDATE neighborhoods SET last_event_at=?-event_gap+?"
                  " WHERE id=(SELECT neighborhood_id FROM events WHERE id=?)",
                  now, UNSEEN_WAIT, event_id)
        store.run("DELETE FROM events WHERE id=?", event_id)


def _open(store, event_id, state, now):
    """The heist, if it is still in this step and before its deadline."""
    event = store.event(event_id)
    if event and event["kind"] == "heist" and event["state"] == state and now < event["ends_at"]:
        return event
    return None


def join(store, event_id, player_id, role, now) -> str:
    if role not in ROLES or not _open(store, event_id, "join", now):
        return "closed"
    check_free(store.player(player_id), now)
    if store.one("SELECT 1 FROM event_members WHERE event_id=? AND player_id=?",
                 event_id, player_id):
        store.run("UPDATE event_members SET role=? WHERE event_id=? AND player_id=?",
                  role, event_id, player_id)
        return "role"
    if store.energy(player_id, now) < EVENT_COST:
        raise Refused("no_energy")
    with store.tx():
        store.run("UPDATE players SET energy=energy-? WHERE id=?", EVENT_COST, player_id)
        store.run("INSERT INTO event_members(event_id, player_id, role) VALUES(?,?,?)",
                  event_id, player_id, role)
    return "joined"


def close_join(store, event_id, now) -> bool:
    """Move on to the secret choice. With too few members, cancel and give the energy back."""
    event = store.event(event_id)
    if not event or event["state"] != "join":
        return False
    members = store.members(event_id)
    with store.tx():
        if len(members) >= HEIST_MIN:
            store.set_event(event_id, "choice", now + CHOICE_SECONDS)
            return True
        for member in members:
            store.run("UPDATE players SET energy=MIN(?, energy+?) WHERE id=?",
                      ENERGY_MAX, EVENT_COST, member["player_id"])
        store.set_event(event_id, "done")
    return False


def choose(store, event_id, player_id, choice, now) -> str:
    if choice not in ("loyal", "betray") or not _open(store, event_id, "choice", now):
        return "closed"
    changed = store.run("UPDATE event_members SET choice=? WHERE event_id=? AND player_id=?",
                        choice, event_id, player_id).rowcount
    return "ok" if changed else "not_member"


def heist_odds(store, event_id) -> Odds:
    """A bigger team, and one with every role, needs a lower total."""
    members = store.members(event_id)
    all_roles = set(ROLES) <= {member["role"] for member in members}
    return Odds(needed(heist_chance(len(members), all_roles)))


def resolve_heist(store, event_id, now, rng, dice=None):
    """Decide the heist once; None if it is not waiting for a result.
    `dice` are the dice that Telegram rolled in the group; without them the game rolls."""
    event = store.event(event_id)
    if not event or event["state"] != "choice":
        return None
    members = store.members(event_id)
    ids = [member["player_id"] for member in members]
    need, rolled = heist_odds(store, event_id).need, dice or roll(rng)
    result = HeistOutcome(success=won(rolled, need), roll=rolled, need=need,
                          members=ids, loot=heist_loot(len(ids)),
                          traitors=[m["player_id"] for m in members if m["choice"] == "betray"])
    with store.tx():
        if result.success:
            result.links = chain_step(store, event["neighborhood_id"], now)
            result.loot += result.loot * chain_bonus(result.links) // 100
            _share(store, result, members)
        else:
            result.jailed = [p for p in ids if rng.randrange(100) < JAIL_CHANCE]
        for player_id, coins in result.shares.items():
            store.run("UPDATE players SET coins=coins+?, thefts=thefts+1 WHERE id=?",
                      coins, player_id)
        for player_id in result.jailed:
            store.run("UPDATE players SET jail_until=? WHERE id=?", now + JAIL_SECONDS, player_id)
        store.set_event(event_id, "done")
        if not result.success:
            pass  # there was nothing to sell, so a betrayal is neither counted nor judged
        elif len(result.traitors) != 1:
            for player_id in result.traitors:
                store.run("UPDATE players SET betrayals=betrayals+1 WHERE id=?", player_id)
        else:  # the court pays the loot out, because coins and titles would name the traitor
            result.trial_id = store.new_event(
                "trial", event["neighborhood_id"], "vote", now + VOTE_SECONDS, now,
                {"type": "betrayal", "voters": ids, "traitor": result.traitors[0],
                 "suspects": _lineup(ids, result.traitors[0], rng), "loot": result.loot})
    return result


def _lineup(ids, traitor, rng):
    """The traitor and a few others, in joining order so that the place gives nothing away."""
    others = [p for p in ids if p != traitor]
    chosen = {traitor}
    while others and len(chosen) < LINEUP:
        chosen.add(others.pop(rng.randrange(len(others))))
    return [p for p in ids if p in chosen]


def _share(store, result, members):
    loyal = [m["player_id"] for m in members if m["choice"] != "betray"]
    if len(result.traitors) == 1:
        return  # the loot waits for the verdict
    if result.traitors:  # several traitors: the police know
        result.jailed = list(result.traitors)
    if loyal:
        result.shares = {player_id: result.loot // len(loyal) for player_id in loyal}
